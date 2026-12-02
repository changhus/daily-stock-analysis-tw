import type React from 'react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  CheckCircle2,
  FileSpreadsheet,
  Image as ImageIcon,
  Loader2,
  Sparkles,
  Upload,
  Wand2,
  X,
} from 'lucide-react';
import { analysisApi } from '../../api/analysis';
import { getParsedApiError } from '../../api/error';
import { stocksApi, type SmartImportItem, type SmartImportResponse } from '../../api/stocks';
import { Button, InlineAlert } from '../common';

interface SmartWatchlistImportModalProps {
  open: boolean;
  onClose: () => void;
  onImported?: (addedCodes: string[], startedAnalysis: boolean) => void | Promise<void>;
}

const MATCH_SOURCE_LABEL: Record<SmartImportItem['matchedBy'], { label: string; cls: string }> = {
  exact_code: {
    label: '代號精準命中',
    cls: 'border-sky-500/35 bg-sky-500/12 text-sky-600 dark:text-sky-300',
  },
  name_match: {
    label: '股名智慧辨識',
    cls: 'border-emerald-500/35 bg-emerald-500/12 text-emerald-600 dark:text-emerald-300',
  },
  ai_semantic: {
    label: 'AI 語意推斷',
    cls: 'border-violet-500/35 bg-violet-500/12 text-violet-600 dark:text-violet-300',
  },
  image_vision: {
    label: '截圖視覺辨識',
    cls: 'border-amber-500/35 bg-amber-500/12 text-amber-700 dark:text-amber-300',
  },
};

export const SmartWatchlistImportModal: React.FC<SmartWatchlistImportModalProps> = ({
  open,
  onClose,
  onImported,
}) => {
  const [rawText, setRawText] = useState('');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [useAi, setUseAi] = useState(true);
  const [autoAnalyze, setAutoAnalyze] = useState(true);
  const [parsing, setParsing] = useState(false);
  const [importing, setImporting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<SmartImportResponse | null>(null);
  const [checkedCodes, setCheckedCodes] = useState<Set<string>>(new Set());
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !importing) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [open, importing, onClose]);

  const runSmartParse = useCallback(
    async (overrideFile?: File | null) => {
      const fileToUse = overrideFile !== undefined ? overrideFile : selectedFile;
      if (!fileToUse && !rawText.trim()) {
        setErrorMsg('請先貼上任意散亂的股票代號／名稱文字，或上傳截圖／CSV 檔案');
        return;
      }
      setParsing(true);
      setErrorMsg(null);
      try {
        const resp = await stocksApi.smartImport({
          text: rawText.trim() || undefined,
          file: fileToUse || undefined,
          useAi,
        });
        setResult(resp);
        const initialChecked = new Set<string>();
        for (const item of resp.items) {
          if (!item.alreadyInWatchlist) {
            initialChecked.add(item.stockCode);
          }
        }
        setCheckedCodes(initialChecked);
      } catch (err) {
        const parsed = getParsedApiError(err);
        setErrorMsg(parsed.message || 'AI 聰明解析失敗，請重試');
      } finally {
        setParsing(false);
      }
    },
    [rawText, selectedFile, useAi],
  );

  const handlePaste = useCallback(
    (e: React.ClipboardEvent<HTMLDivElement>) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      for (let i = 0; i < items.length; i += 1) {
        const entry = items[i];
        if (entry.type.startsWith('image/')) {
          const imgFile = entry.getAsFile();
          if (imgFile) {
            e.preventDefault();
            setSelectedFile(imgFile);
            setErrorMsg(null);
            void runSmartParse(imgFile);
            return;
          }
        }
      }
    },
    [runSmartParse],
  );

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    if (!file) return;
    setSelectedFile(file);
    setErrorMsg(null);
    void runSmartParse(file);
  };

  const toggleCode = (code: string) => {
    setCheckedCodes((prev) => {
      const next = new Set(prev);
      if (next.has(code)) {
        next.delete(code);
      } else {
        next.add(code);
      }
      return next;
    });
  };

  const newItems = useMemo(
    () => (result?.items ?? []).filter((item) => !item.alreadyInWatchlist),
    [result],
  );

  const toggleAllNew = () => {
    if (newItems.length === 0) return;
    const allSelected = newItems.every((item) => checkedCodes.has(item.stockCode));
    setCheckedCodes((prev) => {
      const next = new Set(prev);
      if (allSelected) {
        for (const item of newItems) next.delete(item.stockCode);
      } else {
        for (const item of newItems) next.add(item.stockCode);
      }
      return next;
    });
  };

  const handleConfirmImport = async () => {
    const targetCodes = Array.from(checkedCodes);
    if (targetCodes.length === 0 || importing) return;
    setImporting(true);
    setErrorMsg(null);
    try {
      const batchResp = await stocksApi.batchAddWatchlist(targetCodes);
      const added = batchResp.addedCodes.length > 0 ? batchResp.addedCodes : targetCodes;
      let startedAnalysis = false;
      if (autoAnalyze && added.length > 0) {
        try {
          for (let i = 0; i < added.length; i += 50) {
            await analysisApi.analyzeAsync({
              stockCodes: added.slice(i, i + 50),
              reportType: 'detailed',
              forceRefresh: false,
              selectionSource: 'import',
            });
          }
          startedAnalysis = true;
        } catch {
          // Non-fatal: watchlist addition succeeded even if background trigger failed.
        }
      }
      await onImported?.(added, startedAnalysis);
      setRawText('');
      setSelectedFile(null);
      setResult(null);
      setCheckedCodes(new Set());
      onClose();
    } catch (err) {
      const parsed = getParsedApiError(err);
      setErrorMsg(parsed.message || '批次加入自選失敗');
    } finally {
      setImporting(false);
    }
  };

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="AI 聰明匯入台股自選"
      onClick={(e) => {
        if (e.target === e.currentTarget && !importing) onClose();
      }}
      onPaste={handlePaste}
    >
      <div className="glass-card flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-subtle bg-card shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-subtle px-5 py-4">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-primary/15 text-primary">
              <Sparkles className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-lg font-bold text-foreground">AI 聰明匯入自選股</h2>
              <p className="text-xs text-secondary-text">
                直接丟入散亂代號、股名、LINE／PTT 貼文、截圖（支援 Ctrl+V 貼圖）或 CSV/Excel，自動精準比對 2,797 檔官方台股
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={importing}
            className="rounded-xl p-1.5 text-secondary-text transition-colors hover:bg-hover hover:text-foreground"
            aria-label="關閉視窗"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {/* Messy Text Input */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label htmlFor="smart-import-textarea" className="text-sm font-semibold text-foreground">
                貼上任意散亂文字或直接按 Ctrl+V 貼上截圖
              </label>
              <div className="flex items-center gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,.gif,.csv,.txt,.xlsx,.xls"
                  onChange={handleFileChange}
                  className="hidden"
                />
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="h-8 gap-1.5 text-xs"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Upload className="h-3.5 w-3.5" />
                  上傳截圖 / CSV / Excel
                </Button>
              </div>
            </div>

            <textarea
              id="smart-import-textarea"
              rows={5}
              value={rawText}
              onChange={(e) => setRawText(e.target.value)}
              placeholder={
                '範例：直接把群組訊息或筆記整段貼進來即可！\n例如：「今天強勢股：護國神山、2308 台達電、00631L正2、環球晶 6488、發哥、主動凱基00407A、還有宜鼎跟群聯、緯創3231」'
              }
              className="w-full rounded-xl border border-subtle bg-base/70 p-3 text-sm leading-relaxed text-foreground placeholder:text-muted-text focus:border-primary/60 focus:outline-none focus:ring-2 focus:ring-primary/20"
            />

            {selectedFile ? (
              <div className="flex items-center justify-between rounded-xl border border-primary/30 bg-primary/8 px-3 py-2 text-xs">
                <span className="inline-flex items-center gap-2 font-medium text-foreground">
                  {selectedFile.type.startsWith('image/') ? (
                    <ImageIcon className="h-4 w-4 text-primary" />
                  ) : (
                    <FileSpreadsheet className="h-4 w-4 text-primary" />
                  )}
                  已選擇檔案：{selectedFile.name}（{(selectedFile.size / 1024).toFixed(1)} KB）
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedFile(null)}
                  className="text-secondary-text hover:text-foreground"
                >
                  移除
                </button>
              </div>
            ) : null}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-secondary-text">
                <input
                  type="checkbox"
                  checked={useAi}
                  onChange={(e) => setUseAi(e.target.checked)}
                  className="h-4 w-4 rounded border-subtle accent-primary"
                />
                <span>啟用 AI 語意加強（自動修正錯字、市場暱稱如「護國神山／發哥」與英文股名）</span>
              </label>

              <Button
                type="button"
                variant="home-action-ai"
                size="sm"
                className="h-9 gap-1.5 px-4 text-sm font-semibold"
                disabled={parsing || (!rawText.trim() && !selectedFile)}
                isLoading={parsing}
                loadingText="AI 辨識中..."
                onClick={() => void runSmartParse()}
              >
                <Wand2 className="h-4 w-4" />
                立即智慧辨識
              </Button>
            </div>
          </div>

          {errorMsg ? <InlineAlert variant="danger" message={errorMsg} /> : null}

          {/* Recognition Results Checklist */}
          {result ? (
            <div className="space-y-3 rounded-2xl border border-subtle bg-base/45 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                  <span className="text-sm font-bold text-foreground">{result.message}</span>
                  {result.aiUsed ? (
                    <span className="rounded-full border border-violet-500/35 bg-violet-500/12 px-2 py-0.5 text-[11px] font-medium text-violet-600 dark:text-violet-300">
                      AI 語意已校對
                    </span>
                  ) : null}
                </div>
                {newItems.length > 0 ? (
                  <button
                    type="button"
                    onClick={toggleAllNew}
                    className="text-xs font-semibold text-primary hover:underline"
                  >
                    {newItems.every((i) => checkedCodes.has(i.stockCode)) ? '取消全選新股' : `全選所有新股 (${newItems.length})`}
                  </button>
                ) : null}
              </div>

              {result.items.length === 0 ? (
                <p className="py-4 text-center text-sm text-muted-text">
                  找不到符合的台灣上市、上櫃或興櫃股票，請檢查文字內容或勾選 AI 語意加強再試一次。
                </p>
              ) : (
                <div className="grid max-h-64 grid-cols-1 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
                  {result.items.map((item) => {
                    const checked = checkedCodes.has(item.stockCode);
                    const badge = MATCH_SOURCE_LABEL[item.matchedBy] ?? MATCH_SOURCE_LABEL.exact_code;
                    return (
                      <button
                        key={item.stockCode}
                        type="button"
                        onClick={() => toggleCode(item.stockCode)}
                        className={`flex items-center justify-between gap-2 rounded-xl border p-2.5 text-left transition-all ${
                          checked
                            ? 'border-primary/50 bg-primary/10'
                            : 'border-subtle bg-card/70 opacity-75 hover:opacity-100'
                        }`}
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          <span
                            className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${
                              checked
                                ? 'border-primary bg-primary text-primary-foreground'
                                : 'border-subtle bg-base'
                            }`}
                          >
                            {checked ? <Check className="h-3.5 w-3.5" /> : null}
                          </span>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className="truncate text-sm font-bold text-foreground">{item.stockName}</span>
                              <span className="rounded bg-base px-1.5 py-0.5 text-[10px] text-muted-text">
                                {item.marketBadge}
                              </span>
                            </div>
                            <div className="mt-0.5 font-mono text-xs text-secondary-text">
                              {item.stockCode}
                              {item.matchedText && item.matchedText !== item.stockName && item.matchedText !== item.baseCode
                                ? ` · 原文「${item.matchedText}」`
                                : ''}
                            </div>
                          </div>
                        </div>

                        <div className="flex shrink-0 flex-col items-end gap-1">
                          <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${badge.cls}`}>
                            {badge.label}
                          </span>
                          {item.alreadyInWatchlist ? (
                            <span className="text-[10px] font-medium text-muted-text">已在自選</span>
                          ) : null}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          ) : null}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-subtle bg-base/40 px-5 py-3.5">
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-foreground">
            <input
              type="checkbox"
              checked={autoAnalyze}
              onChange={(e) => setAutoAnalyze(e.target.checked)}
              className="h-4 w-4 rounded border-subtle accent-primary"
            />
            <span>加入自選後，自動在背景啟動並行 AI 分析</span>
          </label>

          <div className="flex items-center gap-2">
            <Button type="button" variant="secondary" size="sm" onClick={onClose} disabled={importing}>
              取消
            </Button>
            <Button
              type="button"
              variant="home-action-ai"
              size="sm"
              className="h-9 gap-1.5 px-4 text-sm font-semibold"
              disabled={importing || checkedCodes.size === 0}
              isLoading={importing}
              loadingText="批次寫入中..."
              onClick={() => void handleConfirmImport()}
            >
              {importing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
              一鍵加入自選（{checkedCodes.size} 檔）
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default SmartWatchlistImportModal;
