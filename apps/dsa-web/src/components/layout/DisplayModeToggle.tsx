import type React from 'react';
import { Monitor } from 'lucide-react';
import {
  formatDisplayModeLabel,
  useDisplayMode,
  type DisplayModePreference,
} from '../../contexts/DisplayModeContext';
import { cn } from '../../utils/cn';

const MODE_OPTIONS: Array<{ value: DisplayModePreference; label: string }> = [
  { value: 'auto', label: '自動' },
  { value: '1366', label: '1366' },
  { value: '1080p', label: '1080P' },
  { value: '4k', label: '4K' },
];

type DisplayModeToggleProps = {
  className?: string;
  compact?: boolean;
};

export const DisplayModeToggle: React.FC<DisplayModeToggleProps> = ({ className, compact = false }) => {
  const { preference, effectiveMode, viewportWidth, setPreference } = useDisplayMode();
  const effectiveLabel = formatDisplayModeLabel(effectiveMode);

  return (
    <div
      role="group"
      aria-label="顯示解析度自適應模式"
      title={`目前視窗寬度 ${viewportWidth}px（套用 ${effectiveLabel} 版面）`}
      className={cn(
        'inline-flex items-center gap-0.5 rounded-xl border border-border/70 bg-card/85 p-0.5 text-xs shadow-soft-card backdrop-blur-md',
        className,
      )}
    >
      {!compact ? (
        <span className="hidden items-center gap-1 pl-2 pr-1 text-[11px] font-medium text-muted-text md:inline-flex">
          <Monitor className="h-3.5 w-3.5 text-cyan" aria-hidden="true" />
        </span>
      ) : null}
      {MODE_OPTIONS.map((opt) => {
        const isActive = preference === opt.value;
        const text = opt.value === 'auto' && isActive ? `自動·${effectiveLabel}` : opt.label;
        return (
          <button
            key={opt.value}
            type="button"
            onClick={() => setPreference(opt.value)}
            aria-pressed={isActive}
            className={cn(
              'rounded-lg px-2 py-1 text-[11px] font-semibold transition-colors whitespace-nowrap',
              isActive
                ? 'bg-primary text-primary-foreground shadow-sm'
                : 'text-secondary-text hover:bg-hover hover:text-foreground',
            )}
          >
            {text}
          </button>
        );
      })}
    </div>
  );
};
