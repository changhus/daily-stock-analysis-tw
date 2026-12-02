# -*- coding: utf-8 -*-
"""Portfolio CSV import service with extensible parser registry."""

from __future__ import annotations

import hashlib
import io
import logging
import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from data_provider.base import canonical_stock_code
from src.repositories.portfolio_repo import PortfolioRepository
from src.services.portfolio_service import (
    PortfolioBusyError,
    PortfolioConflictError,
    PortfolioOversellError,
    PortfolioService,
)

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class CsvParserSpec:
    """CSV parser specification for one broker."""

    broker: str
    aliases: Tuple[str, ...]
    display_name: str
    column_hints: Dict[str, Tuple[str, ...]]


DEFAULT_PARSER_SPECS: Tuple[CsvParserSpec, ...] = (
    CsvParserSpec(
        broker="yuanta",
        aliases=("yuanta_tw", "元大", "元大證券"),
        display_name="元大證券",
        column_hints={
            "trade_date": ("成交日期", "交易日期", "委託日期", "日期"),
            "symbol": ("股票代號", "證券代號", "商品代號", "代號"),
            "side": ("買賣別", "買賣方向", "交易別", "買賣"),
            "quantity": ("成交股數", "股數", "成交數量", "數量"),
            "price": ("成交單價", "成交價", "成交均價", "單價", "價格"),
            "trade_uid": ("委託書號", "成交序號", "交易序號", "流水號"),
        },
    ),
    CsvParserSpec(
        broker="fubon",
        aliases=("fubon_tw", "富邦", "富邦證券"),
        display_name="富邦證券",
        column_hints={
            "trade_date": ("成交日期", "交易日期", "日期"),
            "symbol": ("股票代號", "證券代號", "代號"),
            "side": ("買賣別", "交易別", "買賣方向"),
            "quantity": ("成交股數", "股數", "數量"),
            "price": ("成交價", "成交單價", "成交均價", "價格"),
            "trade_uid": ("委託書號", "成交編號", "序號"),
        },
    ),
    CsvParserSpec(
        broker="cathay",
        aliases=("cathay_tw", "國泰", "國泰證券"),
        display_name="國泰證券",
        column_hints={
            "trade_date": ("交易日期", "成交日期", "日期"),
            "symbol": ("股票代號", "代號", "證券代號"),
            "side": ("買賣別", "交易類別", "買賣方向"),
            "quantity": ("成交股數", "股數", "數量"),
            "price": ("成交價", "成交單價", "價格"),
            "trade_uid": ("委託書號", "成交序號", "單號"),
        },
    ),
    CsvParserSpec(
        broker="kgi",
        aliases=("kgi_tw", "凱基", "凱基證券"),
        display_name="凱基證券",
        column_hints={
            "trade_date": ("成交日期", "交易日期", "日期"),
            "symbol": ("股票代號", "證券代號", "代號"),
            "side": ("買賣別", "買賣方向", "類別"),
            "quantity": ("成交股數", "成交數量", "股數"),
            "price": ("成交價", "成交單價", "均價"),
            "trade_uid": ("委託書號", "成交編號", "序號"),
        },
    ),
    CsvParserSpec(
        broker="sinopac",
        aliases=("sinopac_tw", "永豐", "永豐金證券"),
        display_name="永豐金證券",
        column_hints={
            "trade_date": ("成交日期", "交易日期", "日期"),
            "symbol": ("股票代號", "代號", "證券代號"),
            "side": ("買賣別", "買賣方向", "交易別"),
            "quantity": ("成交股數", "股數", "數量"),
            "price": ("成交價", "成交單價", "價格"),
            "trade_uid": ("委託書號", "成交序號", "編號"),
        },
    ),
    CsvParserSpec(
        broker="huatai",
        aliases=(),
        display_name="華泰",
        column_hints={
            "trade_date": ("成交日期", "成交时间", "成交時間", "发生日期", "發生日期", "日期"),
            "symbol": ("证券代码", "證券代號", "股票代码", "股票代號", "代码", "代號"),
            "side": ("买卖标志", "買賣標誌", "买卖方向", "買賣方向", "操作"),
            "quantity": ("成交数量", "成交數量", "数量", "數量", "成交股数", "成交股數"),
            "price": ("成交均价", "成交均價", "成交价格", "成交價格", "价格", "價格", "成交价", "成交價", "均价", "均價"),
            "trade_uid": ("成交编号", "成交編號", "成交序号", "成交序號", "流水号", "流水號"),
        },
    ),
    CsvParserSpec(
        broker="citic",
        aliases=("zhongxin",),
        display_name="中信",
        column_hints={
            "trade_date": ("发生日期", "發生日期", "成交日期", "日期"),
            "symbol": ("证券代码", "證券代號", "股票代码", "股票代號", "代码", "代號"),
            "side": ("买卖方向", "買賣方向", "买卖标志", "買賣標誌", "业务名称", "業務名稱"),
            "quantity": ("成交数量", "成交數量", "数量", "數量", "成交股数", "成交股數"),
            "price": ("成交价格", "成交價格", "成交均价", "成交均價", "价格", "價格", "成交价", "成交價"),
            "trade_uid": ("合同编号", "合同編號", "成交编号", "成交編號", "委托编号", "委託編號"),
        },
    ),
    CsvParserSpec(
        broker="cmb",
        aliases=("zhaoshang", "cmbchina"),
        display_name="招商",
        column_hints={
            "trade_date": ("日期", "成交日期", "发生日期", "發生日期"),
            "symbol": ("证券代码", "證券代號", "股票代码", "股票代號", "代码", "代號"),
            "side": ("交易方向", "买卖方向", "買賣方向", "买卖标志", "買賣標誌"),
            "quantity": ("成交股数", "成交股數", "成交数量", "成交數量", "数量", "數量"),
            "price": ("成交价", "成交價", "成交价格", "成交價格", "成交均价", "成交均價", "均价", "均價"),
            "trade_uid": ("流水号", "流水號", "成交编号", "成交編號", "成交序号", "成交序號"),
        },
    ),
)


class PortfolioImportService:
    """Parse broker CSV and commit normalized trade records with dedup."""
    _shared_parser_registry: Dict[str, CsvParserSpec] = {}
    _shared_broker_alias_map: Dict[str, str] = {}
    _shared_registry_initialized: bool = False

    def __init__(
        self,
        *,
        portfolio_service: Optional[PortfolioService] = None,
        repo: Optional[PortfolioRepository] = None,
    ):
        self.portfolio_service = portfolio_service or PortfolioService()
        self.repo = repo or PortfolioRepository()
        self._parser_registry = self.__class__._shared_parser_registry
        self._broker_alias_map = self.__class__._shared_broker_alias_map
        if not self.__class__._shared_registry_initialized:
            self._init_default_parsers()
            self.__class__._shared_registry_initialized = True

    def _init_default_parsers(self) -> None:
        for spec in DEFAULT_PARSER_SPECS:
            self.register_parser(spec)

    def register_parser(self, spec: CsvParserSpec) -> None:
        """Register or replace one broker parser spec."""
        broker = (spec.broker or "").strip().lower()
        if not broker:
            raise ValueError("broker is required")
        new_aliases = tuple(sorted({alias.strip().lower() for alias in spec.aliases if alias}))
        for alias in new_aliases:
            if alias == broker:
                raise ValueError(f"alias '{alias}' cannot be the same as broker id")
            existing_target = self._broker_alias_map.get(alias)
            if existing_target and existing_target != broker:
                raise ValueError(
                    f"alias '{alias}' already registered by broker '{existing_target}'"
                )
        for alias, target in list(self._broker_alias_map.items()):
            if target == broker and alias not in new_aliases:
                self._broker_alias_map.pop(alias, None)
        self._parser_registry[broker] = CsvParserSpec(
            broker=broker,
            aliases=new_aliases,
            display_name=spec.display_name or broker,
            column_hints=dict(spec.column_hints or {}),
        )
        for alias in self._parser_registry[broker].aliases:
            self._broker_alias_map[alias] = broker

    def list_supported_brokers(self) -> List[Dict[str, Any]]:
        """List canonical broker ids and aliases for frontend selector."""
        items: List[Dict[str, Any]] = []
        for broker in self._parser_registry.keys():
            aliases = sorted(alias for alias, target in self._broker_alias_map.items() if target == broker)
            items.append(
                {
                    "broker": broker,
                    "aliases": aliases,
                    "display_name": self._parser_registry[broker].display_name,
                }
            )
        return items

    def parse_trade_csv(
        self,
        *,
        broker: str,
        content: bytes,
    ) -> Dict[str, Any]:
        broker_norm = self._normalize_broker(broker)
        parser_spec = self._parser_registry[broker_norm]
        df = self._read_csv(content)

        records: List[Dict[str, Any]] = []
        skipped = 0
        errors: List[str] = []

        for idx, row in df.iterrows():
            try:
                normalized = self._normalize_trade_row(row=row, parser_spec=parser_spec)
            except ValueError as exc:
                # Reject the upload before commit can persist any earlier rows.
                raise ValueError(f"CSV row {int(idx) + 2}: {exc}") from exc
            if normalized is None:
                skipped += 1
                continue
            try:
                # Keep a stable line-level marker so repeated imports of the same
                # file remain idempotent, while identical split fills on separate
                # CSV lines do not collapse into one dedup key.
                normalized["_source_line_number"] = int(idx) + 2
                normalized["dedup_hash"] = self._build_dedup_hash(normalized)
                records.append(normalized)
            except Exception as exc:  # pragma: no cover - defensive path
                skipped += 1
                errors.append(f"row={idx + 1}: {exc}")

        return {
            "broker": broker_norm,
            "record_count": len(records),
            "skipped_count": skipped,
            "error_count": len(errors),
            "records": records,
            "errors": errors[:20],
        }

    def commit_trade_records(
        self,
        *,
        account_id: int,
        broker: str,
        records: List[Dict[str, Any]],
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        broker_norm = self._normalize_broker(broker)

        inserted_count = 0
        duplicate_count = 0
        failed_count = 0
        errors: List[str] = []
        seen_trade_uids: set[str] = set()
        seen_dedup_hashes: set[str] = set()

        for i, record in enumerate(records):
            try:
                for field in ("quantity", "price", "fee", "tax"):
                    value = float(record.get(field, 0.0) or 0.0)
                    if not math.isfinite(value):
                        raise ValueError(f"{field} must be finite")
                trade_uid = (record.get("trade_uid") or "").strip() or None
                dedup_hash = (record.get("dedup_hash") or "").strip()
                if not dedup_hash:
                    dedup_hash = self._build_dedup_hash(record)

                if trade_uid and self.repo.has_trade_uid(account_id, trade_uid):
                    duplicate_count += 1
                    continue
                dedup_hash_to_use: Optional[str] = dedup_hash or None
                if dedup_hash_to_use and self.repo.has_trade_dedup_hash(account_id, dedup_hash_to_use):
                    duplicate_count += 1
                    continue

                if dry_run:
                    if trade_uid and trade_uid in seen_trade_uids:
                        duplicate_count += 1
                        continue
                    if dedup_hash_to_use and dedup_hash_to_use in seen_dedup_hashes:
                        duplicate_count += 1
                        continue
                    inserted_count += 1
                    if trade_uid:
                        seen_trade_uids.add(trade_uid)
                    if dedup_hash_to_use:
                        seen_dedup_hashes.add(dedup_hash_to_use)
                    continue

                trade_date_value = record.get("trade_date")
                if isinstance(trade_date_value, date):
                    trade_date_obj = trade_date_value
                else:
                    trade_date_obj = date.fromisoformat(str(trade_date_value))

                self.portfolio_service.record_trade(
                    account_id=account_id,
                    symbol=str(record["symbol"]),
                    trade_date=trade_date_obj,
                    side=str(record["side"]),
                    quantity=float(record["quantity"]),
                    price=float(record["price"]),
                    fee=float(record.get("fee", 0.0) or 0.0),
                    tax=float(record.get("tax", 0.0) or 0.0),
                    market=record.get("market"),
                    currency=record.get("currency"),
                    trade_uid=trade_uid,
                    dedup_hash=dedup_hash_to_use,
                    note=(record.get("note") or "").strip() or f"csv_import:{broker_norm}",
                )
                inserted_count += 1
            except PortfolioConflictError:
                duplicate_count += 1
            except PortfolioOversellError as exc:
                failed_count += 1
                errors.append(f"idx={i}: {exc}")
            except PortfolioBusyError as exc:
                failed_count += 1
                errors.append(f"idx={i}: portfolio_busy: {exc}")
            except Exception as exc:
                failed_count += 1
                errors.append(f"idx={i}: {exc}")

        return {
            "account_id": account_id,
            "record_count": len(records),
            "inserted_count": inserted_count,
            "duplicate_count": duplicate_count,
            "failed_count": failed_count,
            "dry_run": bool(dry_run),
            "errors": errors[:20],
        }

    def _normalize_broker(self, value: str) -> str:
        broker = (value or "").strip().lower()
        broker = self._broker_alias_map.get(broker, broker)
        if broker not in self._parser_registry:
            supported = ", ".join(sorted(self._parser_registry.keys()))
            raise ValueError(f"broker must be one of: {supported}")
        return broker

    @staticmethod
    def _read_csv(content: bytes) -> pd.DataFrame:
        for encoding in ("utf-8-sig", "gbk", "gb18030", "cp950"):
            try:
                return pd.read_csv(
                    io.BytesIO(content),
                    encoding=encoding,
                    dtype=str,
                    keep_default_na=False,
                )
            except UnicodeDecodeError:
                continue
        return pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)

    def _normalize_trade_row(
        self,
        *,
        row: Any,
        parser_spec: CsvParserSpec,
    ) -> Optional[Dict[str, Any]]:
        broker_hints = parser_spec.column_hints

        trade_date_raw = self._pick(
            row,
            *(broker_hints.get("trade_date") or ()),
            "成交日期",
            "交易日期",
            "發生日期",
            "发生日期",
            "日期",
            "成交時間",
            "成交时间",
        )
        trade_date_obj = self._parse_date(trade_date_raw)
        if trade_date_obj is None:
            return None

        symbol_raw = self._pick(
            row,
            *(broker_hints.get("symbol") or ()),
            "股票代號",
            "證券代號",
            "证券代码",
            "股票代码",
            "代號",
            "代码",
        )
        symbol = canonical_stock_code(str(symbol_raw or "").strip())
        if not symbol:
            return None

        side_raw = self._pick(
            row,
            *(broker_hints.get("side") or ()),
            "買賣別",
            "買賣方向",
            "買賣標誌",
            "买卖标志",
            "买卖方向",
            "交易方向",
            "業務名稱",
            "业务名称",
            "操作",
        )
        side = self._normalize_side(side_raw)
        if side is None:
            return None

        quantity = self._parse_float(
            self._pick(
                row,
                *(broker_hints.get("quantity") or ()),
                "成交股數",
                "成交數量",
                "成交数量",
                "股數",
                "數量",
                "数量",
                "成交股数",
                skip_nan=False,
            ),
            field="quantity",
        )
        price = self._parse_float(
            self._pick(
                row,
                *(broker_hints.get("price") or ()),
                "成交單價",
                "成交價",
                "成交均價",
                "成交均价",
                "成交價格",
                "成交价格",
                "價格",
                "价格",
                "成交价",
                "均價",
                "均价",
                skip_nan=False,
            ),
            field="price",
        )
        if quantity is None or quantity <= 0 or price is None or price <= 0:
            return None

        fee = 0.0
        for col in ("手續費", "手续费", "佣金", "交易費", "交易费", "規費", "规费", "過戶費", "过户费"):
            value = self._parse_float(self._pick(row, col, skip_nan=False), field=col)
            if value is not None:
                fee += value

        tax = 0.0
        for col in ("交易稅", "交易税", "證交稅", "证交税", "證券交易稅", "印花稅", "印花税", "稅費", "税费", "其他稅費", "其他税费"):
            value = self._parse_float(self._pick(row, col, skip_nan=False), field=col)
            if value is not None:
                tax += value

        for field, value in (("fee", fee), ("tax", tax)):
            if not math.isfinite(value):
                raise ValueError(f"{field} must be finite")

        trade_uid = self._pick(
            row,
            *(broker_hints.get("trade_uid") or ()),
            "委託書號",
            "成交編號",
            "成交编号",
            "成交序號",
            "成交序号",
            "合同編號",
            "合同编号",
            "委託編號",
            "委托编号",
            "流水號",
            "流水号",
        )
        currency = self._pick(row, "幣別", "幣種", "币种", "貨幣", "货币")

        return {
            "trade_date": trade_date_obj,
            "symbol": symbol,
            "side": side,
            "quantity": float(quantity),
            "price": float(price),
            "fee": float(fee),
            "tax": float(tax),
            "trade_uid": (str(trade_uid).strip() if trade_uid is not None else None) or None,
            "currency": (str(currency).strip().upper() if currency is not None else None) or None,
        }

    @staticmethod
    def _pick(row: Any, *candidates: str, skip_nan: bool = True) -> Any:
        for name in candidates:
            if name in row.index:
                value = row.get(name)
                if value is not None and str(value).strip() != "" and (not skip_nan or str(value).strip().lower() != "nan"):
                    return value
        return None

    @staticmethod
    def _parse_float(value: Any, *, field: str) -> Optional[float]:
        if value is None:
            return None
        text = str(value).strip().replace(",", "")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
        if not math.isfinite(number):
            raise ValueError(f"{field} must be finite")
        return number

    @staticmethod
    def _parse_date(value: Any) -> Optional[date]:
        if value is None:
            return None
        text = str(value).strip()
        if not text or text.lower() == "nan":
            return None
        parsed = pd.to_datetime(text, errors="coerce")
        if pd.isna(parsed):
            return None
        return parsed.date()

    @staticmethod
    def _normalize_side(value: Any) -> Optional[str]:
        text = str(value or "").strip().lower()
        if not text:
            return None
        compact = text.replace(" ", "")
        buy_exact = {
            "buy",
            "b",
            "买",
            "买入",
            "买进",
            "证券买入",
            "普通买入",
            "買",
            "買入",
            "買進",
            "現買",
            "現股買進",
            "融資買進",
            "證券買入",
            "普通買入",
        }
        sell_exact = {
            "sell",
            "s",
            "卖",
            "卖出",
            "证券卖出",
            "普通卖出",
            "賣",
            "賣出",
            "現賣",
            "現股賣出",
            "融券賣出",
            "證券賣出",
            "普通賣出",
        }
        if compact in buy_exact:
            return "buy"
        if compact in sell_exact:
            return "sell"
        if (
            "买入" in compact
            or "买进" in compact
            or "買入" in compact
            or "買進" in compact
            or compact.startswith("买")
            or compact.startswith("買")
        ):
            return "buy"
        if (
            "卖出" in compact
            or "賣出" in compact
            or compact.startswith("卖")
            or compact.startswith("賣")
        ):
            return "sell"
        return None

    @staticmethod
    def _build_dedup_hash(record: Dict[str, Any]) -> str:
        payload = "|".join(
            [
                str(record.get("trade_date") or ""),
                str(record.get("symbol") or ""),
                str(record.get("side") or ""),
                f"{float(record.get('quantity', 0.0)):.8f}",
                f"{float(record.get('price', 0.0)):.8f}",
                f"{float(record.get('fee', 0.0)):.8f}",
                f"{float(record.get('tax', 0.0)):.8f}",
                str(record.get("currency") or ""),
                str(record.get("_source_line_number") or record.get("source_line_number") or ""),
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
