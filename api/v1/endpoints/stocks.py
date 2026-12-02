# -*- coding: utf-8 -*-
"""
===================================
股票数据接口
===================================

职责：
1. POST /api/v1/stocks/extract-from-image 从图片提取股票代码
2. POST /api/v1/stocks/parse-import 解析 CSV/Excel/剪贴板
3. GET /api/v1/stocks/{code}/quote 实时行情接口
4. GET /api/v1/stocks/{code}/history 历史行情接口
"""

import logging
from typing import Optional
import re

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, Depends

from api.deps import get_system_config_service
from api.v1.errors import api_error

from api.v1.schemas.stocks import (
    BatchWatchlistAddRequest,
    BatchWatchlistAddResponse,
    ExtractFromImageResponse,
    ExtractItem,
    KLineData,
    RadarAccuracyShowdownResponse,
    RadarCompareResponse,
    RadarImportAckResponse,
    SmartImportResponse,
    StockHistoryResponse,
    StockProfileResponse,
    StockQuote,
    WatchlistBoardResponse,
    WatchlistGroupAssignRequest,
    WatchlistGroupCreateRequest,
    WatchlistGroupsResponse,
    WatchlistGroupUpdateRequest,
)
from api.v1.schemas.history import WatchlistRequest, WatchlistResponse
from api.v1.schemas.common import ErrorResponse
from data_provider.us_index_mapping import normalize_us_hyphen_symbol
from src.services.market_symbol_utils import is_suffix_market_symbol
from src.services.image_stock_extractor import (
    ALLOWED_MIME,
    MAX_SIZE_BYTES,
    extract_stock_codes_from_image,
)
from src.services.import_parser import (
    MAX_FILE_BYTES,
    parse_import_from_bytes,
    parse_import_from_text,
)
from src.services.stock_service import StockService
from src.services.stock_profile_service import InvalidStockProfileCode, StockProfileService
from src.services.run_diagnostics import sanitize_diagnostic_text
from src.services.stock_list_parser import ParseStatus, parse_analysis_target
from src.services.system_config_service import ConfigConflictError, SystemConfigService
from src.services.watchlist_service import canonicalize_watchlist_code, edit_watchlist, watchlist_match_key

logger = logging.getLogger(__name__)

router = APIRouter()

# 须在 /{stock_code} 路由之前定义
ALLOWED_MIME_STR = ", ".join(ALLOWED_MIME)


# Stock code validation patterns (aligned with frontend validateStockCode)
_STOCK_CODE_RE = re.compile(
    r"^(?:\d{6}"                              # A-share 6-digit
    r"|(?:SH|SZ|BJ)\d{6}"                     # exchange-prefixed A-share
    r"|\d{6}\.(?:SH|SZ|SS|BJ)"                # exchange-suffixed A-share
    r"|\d{1,5}\.HK"                           # HK suffix format
    r"|HK\d{1,5}"                             # HK prefix format
    r"|\d{5}"                                 # bare 5-digit HK code
    r"|\d{4,5}\.T"                            # Japan Yahoo suffix format
    r"|\d{6}\.(?:KS|KQ)"                     # Korea Yahoo suffix format
    r"|(?:\d{4,6}|\d{4,5}[A-Z]\d?)\.(?:TW|TWO)"  # Taiwan Yahoo suffix format (stocks, ETFs, preferred)
    r"|[A-Z]{1,5}(?:\.(?:US|[A-Z]))?"         # US ticker
    r")$",
    re.IGNORECASE,
)


def _validate_stock_code(code: str, *, allow_watchlist_aliases: bool = False) -> str:
    """Validate a stock code, accepting supported aliases in the watchlist."""

    stripped = code.strip()
    if not stripped:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_stock_code", "message": "股票代號不能為空"},
        )
    from src.services.stock_code_utils import resolve_default_market_stock_code

    default_market_code = resolve_default_market_stock_code(stripped)
    if default_market_code and _STOCK_CODE_RE.fullmatch(default_market_code):
        return default_market_code
    if _STOCK_CODE_RE.fullmatch(stripped):
        return stripped
    if is_suffix_market_symbol(stripped, "au"):
        return stripped.upper()
    us_symbol = normalize_us_hyphen_symbol(stripped)
    if us_symbol:
        return us_symbol
    if allow_watchlist_aliases:
        if parse_analysis_target(stripped).asset_type == ParseStatus.INDEX:
            return stripped
        try:
            normalized = canonicalize_watchlist_code(stripped)
        except ValueError:  # e.g. malformed .AX symbols; report as 400, not 500
            normalized = ""
        if _STOCK_CODE_RE.fullmatch(normalized):
            return normalized
    raise HTTPException(
        status_code=400,
        detail={
            "error": "invalid_stock_code",
            "message": f"'{stripped}' 不是合法的股票代號格式",
        },
    )


@router.post(
    "/extract-from-image",
    response_model=ExtractFromImageResponse,
    responses={
        200: {"description": "提取的股票代號"},
        400: {"description": "圖片無效", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="從圖片提取股票代號",
    description="上傳螢幕截圖/圖片，通過 Vision LLM 提取股票代號。支援 JPEG、PNG、WebP、GIF，最大 5MB。",
)
def extract_from_image(
    file: Optional[UploadFile] = File(None, description="圖片檔案（表單欄位名 file）"),
    include_raw: bool = Query(False, description="是否在結果中包含原始 LLM 回應"),
) -> ExtractFromImageResponse:
    """
    从上传的图片中提取股票代码（使用 Vision LLM）。

    表单字段请使用 file 上传图片。优先级：Gemini / Anthropic / OpenAI（首个可用）。
    """
    if not file or not file.filename:
        raise HTTPException(
            status_code=400,
            detail={"error": "bad_request", "message": "未提供檔案，請使用表單欄位 file 上傳圖片"},
        )

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_MIME:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "unsupported_type",
                "message": f"不支援的類型: {content_type}。允許: {ALLOWED_MIME_STR}",
            },
        )

    try:
        # 先读取限定大小，再检查是否还有剩余（语义清晰：超出则拒绝）
        data = file.file.read(MAX_SIZE_BYTES)
        if file.file.read(1):
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "file_too_large",
                    "message": f"圖片超過 {MAX_SIZE_BYTES // (1024 * 1024)}MB 限制",
                },
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Failed to read uploaded file: {e}")
        raise HTTPException(
            status_code=400,
            detail={"error": "read_failed", "message": "讀取上傳檔案失敗"},
        )

    try:
        items, raw_text = extract_stock_codes_from_image(data, content_type)
        extract_items = [
            ExtractItem(code=code, name=name, confidence=conf) for code, name, conf in items
        ]
        codes = [i.code for i in extract_items]
        return ExtractFromImageResponse(
            codes=codes,
            items=extract_items,
            raw_text=raw_text if include_raw else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": "extract_failed", "message": str(e)})
    except Exception as e:
        logger.error(f"Image extraction failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": "圖片提取失敗"},
        )


@router.post(
    "/parse-import",
    response_model=ExtractFromImageResponse,
    responses={
        200: {"description": "解析結果"},
        400: {"description": "未提供資料或解析失敗", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="解析 CSV/Excel/剪貼簿",
    description="上傳 CSV/Excel 檔案或貼上文字，自動解析股票代號。檔案上限 2MB，文字上限 100KB。",
)
async def parse_import(request: Request) -> ExtractFromImageResponse:
    """
    解析 CSV/Excel 文件或剪贴板文本。

    - multipart/form-data + file: 上传文件
    - application/json + {"text": "..."}: 粘贴文本
    - 优先使用 file，若同时提供则忽略 text
    """
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception as e:
            logger.warning("[parse_import] JSON parse failed: %s", e)
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_json", "message": f"JSON 解析失敗: {e}"},
            )
        text = body.get("text") if isinstance(body, dict) else None
        if not text or not isinstance(text, str):
            raise HTTPException(
                status_code=400,
                detail={"error": "bad_request", "message": "未提供 text，請使用 {\"text\": \"...\"}"},
            )
        try:
            items = parse_import_from_text(text)
        except ValueError as e:
            text_bytes = len(text.encode("utf-8"))
            logger.warning(
                "[parse_import] parse_import_from_text failed: text_bytes=%d, error=%s",
                text_bytes,
                e,
            )
            raise HTTPException(status_code=400, detail={"error": "parse_failed", "message": str(e)})
    elif "multipart" in content_type:
        form = await request.form()
        file = form.get("file")
        if not file or not hasattr(file, "read"):
            raise HTTPException(
                status_code=400,
                detail={"error": "bad_request", "message": "未提供檔案，請使用表單欄位 file"},
            )
        file_size = getattr(file, "size", None)
        if isinstance(file_size, int) and file_size > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "file_too_large",
                    "message": f"檔案超過 {MAX_FILE_BYTES // (1024 * 1024)}MB 限制",
                },
            )
        try:
            data = file.file.read(MAX_FILE_BYTES)
            if file.file.read(1):
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": "file_too_large",
                        "message": f"檔案超過 {MAX_FILE_BYTES // (1024 * 1024)}MB 限制",
                    },
                )
        except HTTPException:
            raise
        except Exception as e:
            filename = getattr(file, "filename", None) or ""
            size = getattr(file, "size", None)
            logger.warning(
                "[parse_import] file read failed: filename=%r, size=%s, error=%s",
                filename,
                size,
                e,
            )
            raise HTTPException(
                status_code=400,
                detail={"error": "read_failed", "message": "讀取檔案失敗"},
            )
        filename = getattr(file, "filename", None) or ""
        try:
            items = parse_import_from_bytes(data, filename=filename)
        except ValueError as e:
            ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
            logger.warning(
                "[parse_import] parse_import_from_bytes failed: filename=%r, ext=%r, bytes=%d, error=%s",
                filename,
                ext,
                len(data),
                e,
            )
            raise HTTPException(status_code=400, detail={"error": "parse_failed", "message": str(e)})
    else:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "bad_request",
                "message": "請使用 multipart/form-data 上傳檔案，或 application/json 提交 {\"text\": \"...\"}",
            },
        )

    extract_items = [
        ExtractItem(code=code, name=name, confidence=conf)
        for code, name, conf in items
    ]
    codes = list(dict.fromkeys(i.code for i in extract_items if i.code))
    return ExtractFromImageResponse(codes=codes, items=extract_items, raw_text=None)


@router.post(
    "/smart-import",
    response_model=SmartImportResponse,
    responses={
        200: {"description": "智慧辨識出的台股清單"},
        400: {"description": "輸入資料無效", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="AI 聰明匯入台股（散亂文字／截圖／檔案）",
    description="支援貼上任意散亂代號、股名、暱稱，或上傳截圖圖片、CSV/Excel/TXT 檔案，自動精準比對 2,797 檔官方台股索引。",
)
async def smart_import_stocks(
    request: Request,
    service: SystemConfigService = Depends(get_system_config_service),
) -> SmartImportResponse:
    from src.services.smart_import_service import resolve_vision_items_to_tw, smart_extract_tw_stocks

    try:
        watchlist_codes, _ = service.get_watchlist_snapshot()
    except Exception:
        watchlist_codes = []

    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_json", "message": f"JSON 解析失敗: {exc}"},
            ) from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail={"error": "bad_request", "message": "請求格式錯誤"})
        text = str(body.get("text") or "").strip()
        use_ai = bool(body.get("use_ai", True))
        if not text:
            raise HTTPException(status_code=400, detail={"error": "bad_request", "message": "請輸入或貼上文字"})
        if len(text) > 50000:
            text = text[:50000]
        payload = smart_extract_tw_stocks(text=text, use_ai=use_ai, watchlist_codes=watchlist_codes)
        return SmartImportResponse(**payload)

    if "multipart" in content_type:
        form = await request.form()
        file = form.get("file")
        use_ai_raw = str(form.get("use_ai") or "true").strip().lower()
        use_ai = use_ai_raw not in {"0", "false", "no", "off"}
        extra_text = str(form.get("text") or "").strip()

        if file is not None and hasattr(file, "file"):
            mime = (getattr(file, "content_type", None) or "").split(";")[0].strip().lower()
            filename = str(getattr(file, "filename", "") or "")
            if mime in ALLOWED_MIME or filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
                data = file.file.read(MAX_SIZE_BYTES)
                if file.file.read(1):
                    raise HTTPException(
                        status_code=400,
                        detail={"error": "file_too_large", "message": "圖片超過 5MB 限制"},
                    )
                try:
                    effective_mime = mime if mime in ALLOWED_MIME else "image/png"
                    items, raw_text = extract_stock_codes_from_image(data, effective_mime)
                    payload = resolve_vision_items_to_tw(
                        items,
                        raw_text,
                        watchlist_codes=watchlist_codes,
                    )
                    return SmartImportResponse(**payload)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail={"error": "extract_failed", "message": str(exc)}) from exc
                except Exception as exc:
                    logger.error("[SmartImport] Vision extraction failed: %s", exc, exc_info=True)
                    raise HTTPException(
                        status_code=500,
                        detail={"error": "internal_error", "message": "圖片辨識失敗，請確認視覺模型可用或改用文字貼上"},
                    ) from exc

            # CSV / Excel / TXT document
            data = file.file.read(MAX_FILE_BYTES)
            if file.file.read(1):
                raise HTTPException(
                    status_code=400,
                    detail={"error": "file_too_large", "message": "檔案超過 2MB 限制"},
                )
            extracted_parts: list[str] = []
            try:
                parsed_rows = parse_import_from_bytes(data, filename=filename)
                for c, n, _ in parsed_rows:
                    if c:
                        extracted_parts.append(str(c))
                    if n:
                        extracted_parts.append(str(n))
            except Exception:
                pass
            if not filename.lower().endswith((".xlsx", ".xls")):
                for enc in ("utf-8-sig", "utf-8", "cp950", "big5"):
                    try:
                        extracted_parts.append(data.decode(enc))
                        break
                    except UnicodeDecodeError:
                        continue
            if extra_text:
                extracted_parts.append(extra_text)
            combined_text = "\n".join(extracted_parts).strip()
            if not combined_text:
                raise HTTPException(status_code=400, detail={"error": "parse_failed", "message": "無法從檔案讀取有效文字"})
            payload = smart_extract_tw_stocks(
                text=combined_text[:50000],
                use_ai=use_ai,
                watchlist_codes=watchlist_codes,
            )
            return SmartImportResponse(**payload)

        if extra_text:
            payload = smart_extract_tw_stocks(
                text=extra_text[:50000],
                use_ai=use_ai,
                watchlist_codes=watchlist_codes,
            )
            return SmartImportResponse(**payload)

    raise HTTPException(
        status_code=400,
        detail={"error": "bad_request", "message": "請傳入文字 JSON 或上傳截圖／檔案"},
    )


@router.post(
    "/watchlist/batch-add",
    response_model=BatchWatchlistAddResponse,
    responses={
        200: {"description": "已批次加入自選"},
        400: {"description": "參數錯誤", "model": ErrorResponse},
        409: {"description": "配置版本衝突", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="批次加入自選佇列",
    description="一次將多檔台股代號原子寫入 STOCK_LIST，自動略過已存在的股票。",
)
def batch_add_to_watchlist(
    request: BatchWatchlistAddRequest,
    service: SystemConfigService = Depends(get_system_config_service),
) -> BatchWatchlistAddResponse:
    try:
        validated: list[str] = []
        skipped: list[str] = []
        seen_keys: set[str] = set()
        for raw_code in request.stock_codes:
            try:
                norm = _validate_stock_code(raw_code, allow_watchlist_aliases=True)
            except HTTPException:
                skipped.append(raw_code)
                continue
            key = watchlist_match_key(norm)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            validated.append(norm)

        added: list[str] = []

        def append_batch(codes: list[str]) -> None:
            existing_keys = {watchlist_match_key(existing) for existing in codes}
            for item_code in validated:
                key = watchlist_match_key(item_code)
                if key in existing_keys:
                    skipped.append(item_code)
                else:
                    codes.append(item_code)
                    existing_keys.add(key)
                    added.append(item_code)

        codes, _ = edit_watchlist(service, append_batch)
        return BatchWatchlistAddResponse(
            stock_codes=codes,
            added_codes=added,
            skipped_codes=skipped,
            message=f"已批次加入 {len(added)} 檔自選股" + (f"（略過 {len(skipped)} 檔已存在或無效）" if skipped else ""),
        )
    except ConfigConflictError as exc:
        raise api_error(409, "config_conflict", str(exc)) from exc
    except Exception as exc:
        logger.error("Failed to batch add watchlist codes: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"批次加入自選失敗: {exc}"},
        )


@router.get(
    "/radar-compare",
    response_model=RadarCompareResponse,
    responses={
        200: {"description": "雙引擎比對與超精選 35 檔結果"},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="雙引擎比對（tw_stock_radar × DSA 超精選 35 檔）",
    description="交叉比對匯入的 tw_stock_radar 精選 100 檔／產業 Top 35 與 DSA 深度分析結果，支援動態權重與官方處置排雷。",
)
def get_radar_comparison(
    snapshot_id: Optional[str] = Query(None, description="指定歷史快照 ID，省略則取最新"),
    radar_weight: float = Query(0.5, ge=0.0, le=1.0, description="tw_stock_radar 權重（0.0-1.0，其餘為 DSA 權重）"),
    industry: str = Query("all", description="官方產業篩選（all 或產業名稱）"),
    force_refresh: bool = Query(False, description="是否強制刷新證交所即時報價"),
    service: SystemConfigService = Depends(get_system_config_service),
) -> RadarCompareResponse:
    try:
        from src.services.radar_compare_service import build_dual_engine_comparison

        try:
            wl_codes, _ = service.get_watchlist_snapshot()
        except Exception:
            wl_codes = []
        payload = build_dual_engine_comparison(
            snapshot_id=snapshot_id,
            radar_weight=radar_weight,
            industry_filter=industry,
            watchlist_codes=wl_codes,
            force_refresh_quotes=force_refresh,
        )
        return RadarCompareResponse(**payload)
    except Exception as exc:
        logger.error("Failed to build dual-engine radar comparison: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"載入雙引擎比對失敗: {exc}"},
        ) from exc


@router.post(
    "/radar-compare/import",
    response_model=RadarImportAckResponse,
    responses={
        200: {"description": "成功匯入 tw_stock_radar 快照"},
        400: {"description": "檔案格式錯誤", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="手動上傳匯入 tw_stock_radar 比對檔（JSON / CSV）",
    description="支援上傳 tw_stock_radar 匯出的 radar_dsa_bridge.v1 JSON、audit_*.json 或 CSV，獨立儲存且不汙染個人自選。",
)
async def import_radar_snapshot(request: Request) -> RadarImportAckResponse:
    import json as _json
    from src.services.radar_compare_service import (
        normalize_radar_import_csv,
        normalize_radar_import_json,
        save_radar_snapshot,
    )

    content_type = (request.headers.get("content-type") or "").lower()
    try:
        if "application/json" in content_type:
            raw_obj = await request.json()
            payload = normalize_radar_import_json(raw_obj, source_name="upload:json")
            meta = save_radar_snapshot(payload, source_label="upload:json")
            meta["message"] = f"已匯入 {meta['pick_count']} 檔 Radar 精選（交易日 {meta['trade_date']}，未動到您的個人自選）"
            return RadarImportAckResponse(**meta)

        if "multipart" in content_type:
            form = await request.form()
            file = form.get("file")
            if file is None or not hasattr(file, "file"):
                raise HTTPException(status_code=400, detail={"error": "bad_request", "message": "請選擇要上傳的 JSON 或 CSV 檔案"})
            filename = str(getattr(file, "filename", "") or "radar_upload")
            raw_bytes = file.file.read(5 * 1024 * 1024)
            if file.file.read(1):
                raise HTTPException(status_code=400, detail={"error": "file_too_large", "message": "檔案超過 5MB 限制"})

            decoded = ""
            for enc in ("utf-8-sig", "utf-8", "cp950", "big5"):
                try:
                    decoded = raw_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if not decoded.strip():
                raise HTTPException(status_code=400, detail={"error": "parse_failed", "message": "檔案內容為空或無法解碼"})

            if filename.lower().endswith(".csv") and not decoded.lstrip().startswith("{"):
                payload = normalize_radar_import_csv(decoded, source_name=f"upload:{filename}")
            else:
                payload = normalize_radar_import_json(_json.loads(decoded), source_name=f"upload:{filename}")

            meta = save_radar_snapshot(payload, source_label=f"upload:{filename}")
            meta["message"] = f"已匯入 {filename}（{meta['pick_count']} 檔，交易日 {meta['trade_date']}）"
            return RadarImportAckResponse(**meta)

        raise HTTPException(status_code=400, detail={"error": "bad_request", "message": "請上傳 JSON/CSV 檔案或提交 JSON 內容"})
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": "invalid_payload", "message": str(exc)}) from exc
    except Exception as exc:
        logger.error("Failed to import radar snapshot: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"匯入 Radar 快照失敗: {exc}"},
        ) from exc


@router.post(
    "/radar-compare/sync-local",
    response_model=RadarImportAckResponse,
    responses={
        200: {"description": "成功同步本機最新 tw_stock_radar 快照"},
        404: {"description": "找不到本機 Radar 輸出檔", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="一鍵直讀本機最新 tw_stock_radar 快照",
    description="自動偵測本機 tw_stock_radar outputs 資料夾中最新的 radar_screener_latest.json 或 audit_*.json 並同步至比對池。",
)
def sync_local_radar_snapshot() -> RadarImportAckResponse:
    from src.services.radar_compare_service import sync_latest_local_radar

    try:
        meta = sync_latest_local_radar()
        meta["message"] = (
            f"已同步本機最新 Radar 快照（{meta['pick_count']} 檔 · 交易日 {meta['trade_date']}）"
        )
        return RadarImportAckResponse(**meta)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": str(exc)}) from exc
    except Exception as exc:
        logger.error("Failed to sync local radar snapshot: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"同步本機 Radar 快照失敗: {exc}"},
        ) from exc


@router.get(
    "/radar-compare/accuracy",
    response_model=RadarAccuracyShowdownResponse,
    responses={
        200: {"description": "三方勝率實證對決（T+5/T+10/T+20）"},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="三方準確度實證對決（Radar vs DSA vs 雙引擎共識）",
    description="以歷史保存的比對快照對照實際收盤價，計算 T+5 / T+10 / T+20 交易日之三方真實勝率與平均報酬。",
)
def get_radar_accuracy_showdown(
    radar_weight: float = Query(0.5, ge=0.0, le=1.0, description="雙引擎共識 Radar 權重"),
    top_n: int = Query(35, ge=5, le=100, description="三方對決名單上限（35 或 100）"),
) -> RadarAccuracyShowdownResponse:
    from src.services.radar_compare_service import evaluate_three_way_accuracy

    try:
        data = evaluate_three_way_accuracy(radar_weight=radar_weight, top_n=top_n)
        return RadarAccuracyShowdownResponse(**data)
    except Exception as exc:
        logger.error("Failed to evaluate three-way radar accuracy: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"計算三方勝率對決失敗: {exc}"},
        ) from exc


@router.get(
    "/watchlist",
    response_model=WatchlistResponse,
    responses={
        200: {"description": "當前自選佇列"},
        409: {"description": "配置版本衝突", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="獲取自選佇列",
    description="返回當前 STOCK_LIST 配置中的所有股票代號。",
)
def get_watchlist(
    service: SystemConfigService = Depends(get_system_config_service),
) -> WatchlistResponse:
    try:
        codes, _ = service.get_watchlist_snapshot()
        return WatchlistResponse(stock_codes=codes, message=f"當前自選 {len(codes)} 檔股票")
    except ConfigConflictError as exc:
        raise api_error(409, "config_conflict", str(exc)) from exc
    except Exception as e:
        logger.error(f"Failed to get watchlist: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"獲取自選佇列失敗: {str(e)}"},
        )


@router.get(
    "/watchlist/groups",
    response_model=WatchlistGroupsResponse,
    summary="取得自選股多分類與個股歸屬",
    description="回傳所有自選股分類（核心持股、短線波段、存股高息、觀察雷達及自訂分類）與各股所屬分類映射。",
)
def get_watchlist_groups() -> WatchlistGroupsResponse:
    from src.services.watchlist_groups_service import list_watchlist_groups

    try:
        return WatchlistGroupsResponse(**list_watchlist_groups())
    except Exception as exc:
        logger.error("Failed to list watchlist groups: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"載入自選分類失敗: {exc}"},
        ) from exc


@router.post(
    "/watchlist/groups",
    response_model=WatchlistGroupsResponse,
    summary="新增自選股分類",
)
def create_watchlist_group_endpoint(request: WatchlistGroupCreateRequest) -> WatchlistGroupsResponse:
    from src.services.watchlist_groups_service import create_watchlist_group

    try:
        return WatchlistGroupsResponse(**create_watchlist_group(request.name, color=request.color))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": "bad_request", "message": str(exc)}) from exc
    except Exception as exc:
        logger.error("Failed to create watchlist group: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"新增自選分類失敗: {exc}"},
        ) from exc


@router.patch(
    "/watchlist/groups/{group_id}",
    response_model=WatchlistGroupsResponse,
    summary="重新命名或更新自選股分類",
)
def update_watchlist_group_endpoint(
    group_id: int,
    request: WatchlistGroupUpdateRequest,
) -> WatchlistGroupsResponse:
    from src.services.watchlist_groups_service import update_watchlist_group

    try:
        return WatchlistGroupsResponse(
            **update_watchlist_group(group_id, name=request.name, color=request.color)
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": "bad_request", "message": str(exc)}) from exc
    except Exception as exc:
        logger.error("Failed to update watchlist group: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"更新自選分類失敗: {exc}"},
        ) from exc


@router.delete(
    "/watchlist/groups/{group_id}",
    response_model=WatchlistGroupsResponse,
    summary="刪除自選股分類（不移除自選股本身）",
)
def delete_watchlist_group_endpoint(group_id: int) -> WatchlistGroupsResponse:
    from src.services.watchlist_groups_service import delete_watchlist_group

    try:
        return WatchlistGroupsResponse(**delete_watchlist_group(group_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": str(exc)}) from exc
    except Exception as exc:
        logger.error("Failed to delete watchlist group: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"刪除自選分類失敗: {exc}"},
        ) from exc


@router.post(
    "/watchlist/groups/assign",
    response_model=WatchlistGroupsResponse,
    summary="設定或切換個股的自選股分類歸屬",
)
def assign_watchlist_group_endpoint(request: WatchlistGroupAssignRequest) -> WatchlistGroupsResponse:
    from src.services.watchlist_groups_service import assign_stock_to_groups

    try:
        return WatchlistGroupsResponse(
            **assign_stock_to_groups(
                stock_code=request.stock_code,
                group_ids=request.group_ids,
                toggle_group_id=request.toggle_group_id,
            )
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error": "bad_request", "message": str(exc)}) from exc
    except Exception as exc:
        logger.error("Failed to assign watchlist group: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"更新個股分類失敗: {exc}"},
        ) from exc


@router.get(
    "/watchlist/board",
    response_model=WatchlistBoardResponse,
    responses={
        200: {"description": "自選戰情室聚合看板資料"},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="獲取自選戰情室聚合看板",
    description="一次並行聚合 TWSE MIS 即時批次報價、官方本益比/殖利率、三大法人買賣超、MOPS 重大訊息、最新 AI 評分與迷你走勢。",
)
def get_watchlist_board(
    force_refresh: bool = Query(False, description="是否忽略快取強制向證交所重新拉取即時報價"),
    service: SystemConfigService = Depends(get_system_config_service),
) -> WatchlistBoardResponse:
    try:
        from src.services.watchlist_board_service import build_watchlist_board

        codes, _ = service.get_watchlist_snapshot()
        payload = build_watchlist_board(codes, force_refresh=force_refresh)
        return WatchlistBoardResponse(**payload)
    except Exception as e:
        logger.error("Failed to build watchlist cockpit board: %s", e, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"載入自選戰情室失敗: {str(e)}"},
        )


@router.post(
    "/watchlist/add",
    response_model=WatchlistResponse,
    responses={
        200: {"description": "已加入自選"},
        400: {"description": "參數錯誤", "model": ErrorResponse},
        409: {"description": "配置版本衝突", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="加入自選佇列",
    description="將指定股票代號加入 STOCK_LIST。",
)
def add_to_watchlist(
    request: WatchlistRequest,
    service: SystemConfigService = Depends(get_system_config_service),
) -> WatchlistResponse:
    try:
        code = _validate_stock_code(request.stock_code, allow_watchlist_aliases=True)
        requested_key = watchlist_match_key(code)

        def append_code(codes: list[str]) -> None:
            if not any(watchlist_match_key(existing) == requested_key for existing in codes):
                codes.append(code)

        codes, _ = edit_watchlist(service, append_code)
        return WatchlistResponse(stock_codes=codes, message=f"已加入 {code}")
    except HTTPException:
        raise
    except ConfigConflictError as exc:
        raise api_error(409, "config_conflict", str(exc)) from exc
    except Exception as e:
        logger.error(f"Failed to add to watchlist: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"加入自選失敗: {str(e)}"},
        )


@router.post(
    "/watchlist/remove",
    response_model=WatchlistResponse,
    responses={
        200: {"description": "已從自選刪除"},
        400: {"description": "參數錯誤", "model": ErrorResponse},
        409: {"description": "配置版本衝突", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="從自選佇列刪除",
    description="從 STOCK_LIST 中移除指定股票代號。",
)
def remove_from_watchlist(
    request: WatchlistRequest,
    service: SystemConfigService = Depends(get_system_config_service),
) -> WatchlistResponse:
    try:
        code = _validate_stock_code(request.stock_code, allow_watchlist_aliases=True)
        requested_key = watchlist_match_key(code)

        def remove_code(codes: list[str]) -> None:
            for index, existing in enumerate(codes):
                if watchlist_match_key(existing) == requested_key:
                    codes.pop(index)
                    break

        codes, _ = edit_watchlist(service, remove_code)
        return WatchlistResponse(stock_codes=codes, message=f"已移除 {code}")
    except HTTPException:
        raise
    except ConfigConflictError as exc:
        raise api_error(409, "config_conflict", str(exc)) from exc
    except Exception as e:
        logger.error(f"Failed to remove from watchlist: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": f"從自選刪除失敗: {str(e)}"},
        )


@router.get(
    "/{stock_code}/profile",
    response_model=StockProfileResponse,
    responses={
        400: {"description": "股票代號無效", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="獲取個股研究聚合檔案",
    description="按獨立品質狀態聚合行情、歷史、研究產物、資訊、持股關係和監控規則。",
)
def get_stock_profile(
    stock_code: str,
    history_days: int = Query(60, ge=1, le=365, description="日線歷史天數"),
) -> StockProfileResponse:
    """Return partial profile data without failing on one optional block."""
    stock_code = _validate_stock_code(stock_code)
    try:
        return StockProfileResponse(
            **StockProfileService().get_profile(stock_code, history_days=history_days)
        )
    except InvalidStockProfileCode:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_stock_code", "message": "股票代號與交易所不匹配"},
        )
    except Exception as exc:
        sanitized = sanitize_diagnostic_text(str(exc), max_length=300) or "internal profile error"
        logger.error("Failed to get stock profile: %s", sanitized)
        raise HTTPException(
            status_code=500,
            detail={"error": "internal_error", "message": "獲取個股研究聚合檔案失敗"},
        )


@router.get(
    "/{stock_code}/quote",
    response_model=StockQuote,
    responses={
        200: {"description": "行情資料"},
        404: {"description": "股票不存在", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="獲取股票即時行情",
    description="獲取指定股票的最新行情資料"
)
def get_stock_quote(stock_code: str) -> StockQuote:
    """
    获取股票实时行情
    
    获取指定股票的最新行情数据
    
    Args:
        stock_code: 股票代码（如 600519、00700、AAPL）
        
    Returns:
        StockQuote: 实时行情数据
        
    Raises:
        HTTPException: 404 - 股票不存在
    """
    try:
        from src.services.stock_code_utils import resolve_default_market_stock_code

        stock_code = resolve_default_market_stock_code(stock_code) or stock_code
        service = StockService()
        
        # 使用 def 而非 async def，FastAPI 自动在线程池中执行
        result = service.get_realtime_quote(stock_code)
        
        if result is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "not_found",
                    "message": f"未找到股票 {stock_code} 的行情資料"
                }
            )
        
        resolved_code = result.get("stock_code", stock_code)
        quote_name = result.get("stock_name")
        if str(resolved_code).upper().endswith((".TW", ".TWO")) and (
            not quote_name or all(ord(ch) < 128 for ch in str(quote_name))
        ):
            from src.data.stock_index_loader import get_index_stock_name

            indexed_tw_name = get_index_stock_name(str(resolved_code))
            if indexed_tw_name:
                quote_name = indexed_tw_name

        return StockQuote(
            stock_code=resolved_code,
            stock_name=quote_name,
            current_price=result.get("current_price", 0.0),
            change=result.get("change"),
            change_percent=result.get("change_percent"),
            open=result.get("open"),
            high=result.get("high"),
            low=result.get("low"),
            prev_close=result.get("prev_close"),
            volume=result.get("volume"),
            amount=result.get("amount"),
            update_time=result.get("update_time")
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get realtime quote: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "internal_error",
                "message": f"獲取即時行情失敗: {str(e)}"
            }
        )


@router.get(
    "/{stock_code}/history",
    response_model=StockHistoryResponse,
    responses={
        200: {"description": "歷史行情資料"},
        422: {"description": "不支援的週期參數", "model": ErrorResponse},
        500: {"description": "伺服器錯誤", "model": ErrorResponse},
    },
    summary="獲取股票歷史行情",
    description="獲取指定股票的歷史 K 線資料"
)
def get_stock_history(
    stock_code: str,
    period: str = Query("daily", description="K 線週期", pattern="^(daily|weekly|monthly)$"),
    days: int = Query(30, ge=1, le=365, description="獲取天數")
) -> StockHistoryResponse:
    """
    获取股票历史行情
    
    获取指定股票的历史 K 线数据
    
    Args:
        stock_code: 股票代码
        period: K 线周期 (daily/weekly/monthly)
        days: 获取天数
        
    Returns:
        StockHistoryResponse: 历史行情数据
    """
    try:
        from src.services.stock_code_utils import resolve_default_market_stock_code

        stock_code = resolve_default_market_stock_code(stock_code) or stock_code
        service = StockService()
        
        # 使用 def 而非 async def，FastAPI 自动在线程池中执行
        result = service.get_history_data(
            stock_code=stock_code,
            period=period,
            days=days
        )
        
        # 转换为响应模型
        data = [
            KLineData(
                date=item.get("date"),
                open=item.get("open"),
                high=item.get("high"),
                low=item.get("low"),
                close=item.get("close"),
                volume=item.get("volume"),
                amount=item.get("amount"),
                change_percent=item.get("change_percent")
            )
            for item in result.get("data", [])
        ]
        
        return StockHistoryResponse(
            stock_code=stock_code,
            stock_name=result.get("stock_name"),
            period=period,
            data=data,
            price_adjustment=result.get("price_adjustment"),
            ohlc_synthesized=result.get("ohlc_synthesized"),
        )
    
    except ValueError as e:
        # period 参数不支持的错误（如 weekly/monthly）
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unsupported_period",
                "message": str(e)
            }
        )
    except Exception as e:
        logger.error(f"Failed to get historical data: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "internal_error",
                "message": f"獲取歷史行情失敗: {str(e)}"
            }
        )
