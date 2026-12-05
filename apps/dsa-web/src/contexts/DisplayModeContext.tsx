import type React from 'react';
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

export type DisplayModePreference = 'auto' | '1366' | '1080p' | '4k';
export type ResolvedDisplayMode = '1366' | '1080p' | '4k';

const STORAGE_KEY = 'dsa.displayMode';

export function detectDisplayModeForWidth(width: number): ResolvedDisplayMode {
  if (width <= 1440) {
    return '1366';
  }
  if (width >= 2201) {
    return '4k';
  }
  return '1080p';
}

export function formatDisplayModeLabel(mode: ResolvedDisplayMode): string {
  if (mode === '1366') return '1366';
  if (mode === '4k') return '4K';
  return '1080P';
}

function readStoredPreference(): DisplayModePreference {
  if (typeof window === 'undefined') {
    return 'auto';
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === '1366' || raw === '1080p' || raw === '4k' || raw === 'auto') {
      return raw;
    }
  } catch {
    // Ignore storage quota/privacy mode failures.
  }
  return 'auto';
}

type DisplayModeContextValue = {
  preference: DisplayModePreference;
  effectiveMode: ResolvedDisplayMode;
  viewportWidth: number;
  setPreference: (next: DisplayModePreference) => void;
};

const DisplayModeContext = createContext<DisplayModeContextValue | null>(null);

export const DisplayModeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [preference, setPreferenceState] = useState<DisplayModePreference>(readStoredPreference);
  const [viewportWidth, setViewportWidth] = useState<number>(() =>
    typeof window !== 'undefined' ? window.innerWidth : 1920,
  );

  const effectiveMode: ResolvedDisplayMode = useMemo(
    () => (preference === 'auto' ? detectDisplayModeForWidth(viewportWidth) : preference),
    [preference, viewportWidth],
  );

  const setPreference = useCallback((next: DisplayModePreference) => {
    setPreferenceState(next);
    if (typeof window !== 'undefined') {
      try {
        window.localStorage.setItem(STORAGE_KEY, next);
      } catch {
        // Ignore storage write errors.
      }
    }
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') {
      return undefined;
    }
    const handleResize = () => {
      setViewportWidth(window.innerWidth);
    };
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
    };
  }, []);

  useEffect(() => {
    if (typeof document === 'undefined') {
      return;
    }
    const root = document.documentElement;
    root.dataset.displayMode = effectiveMode;
    root.dataset.displayPref = preference;
  }, [effectiveMode, preference]);

  const value = useMemo<DisplayModeContextValue>(
    () => ({
      preference,
      effectiveMode,
      viewportWidth,
      setPreference,
    }),
    [preference, effectiveMode, viewportWidth, setPreference],
  );

  return <DisplayModeContext.Provider value={value}>{children}</DisplayModeContext.Provider>;
};

export function useDisplayMode(): DisplayModeContextValue {
  const ctx = useContext(DisplayModeContext);
  if (!ctx) {
    throw new Error('useDisplayMode must be used within a DisplayModeProvider');
  }
  return ctx;
}
