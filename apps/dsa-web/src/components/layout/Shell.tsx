import type React from 'react';
import { useEffect, useState } from 'react';
import { Menu, Search } from 'lucide-react';
import { Outlet } from 'react-router-dom';
import { Drawer } from '../common/Drawer';
import { SidebarNav } from './SidebarNav';
import { CommandPalette } from './CommandPalette';
import { DesktopUpdateIndicator } from './DesktopUpdateIndicator';
import { DisplayModeToggle } from './DisplayModeToggle';
import { cn } from '../../utils/cn';
import { ThemeToggle } from '../theme/ThemeToggle';
import { UiLanguageToggle } from '../i18n/UiLanguageToggle';
import { useUiLanguage } from '../../contexts/UiLanguageContext';

type ShellProps = {
  children?: React.ReactNode;
};

export const Shell: React.FC<ShellProps> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const collapsed = false;
  const { t } = useUiLanguage();

  useEffect(() => {
    if (!mobileOpen) {
      return undefined;
    }

    const handleResize = () => {
      if (window.innerWidth >= 1024) {
        setMobileOpen(false);
      }
    };

    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
    };
  }, [mobileOpen]);

  return (
    <div>
      <div
        className="min-h-screen bg-background text-foreground"
        aria-hidden={paletteOpen ? true : undefined}
        inert={paletteOpen || undefined}
      >
      <div className="mx-auto flex min-h-screen w-full max-w-[var(--shell-max-w)] px-2.5 py-2.5 sm:px-4 sm:py-3.5 lg:px-5">
        <aside
          className={cn(
            'sticky top-3 z-40 hidden shrink-0 flex-col overflow-visible rounded-[1.5rem] border border-[var(--shell-sidebar-border)] bg-card/72 p-2.5 shadow-soft-card backdrop-blur-sm transition-[width] duration-200 lg:flex',
            'max-h-[calc(100vh-1.5rem)] self-start sm:top-4 sm:max-h-[calc(100vh-2rem)]',
            collapsed ? 'w-[64px]' : 'w-[var(--shell-sidebar-w)]'
          )}
          aria-label={t('layout.desktopSidebar')}
        >
          <SidebarNav collapsed={collapsed} variant="rail" onNavigate={() => setMobileOpen(false)} />
        </aside>

        <main className="min-h-0 min-w-0 flex-1 lg:pl-3 touch-pan-y">
          <div className="sticky top-2 z-30 mb-2 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border/60 bg-background/85 px-2.5 py-1.5 shadow-soft-card backdrop-blur-md">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-border/70 bg-card/85 text-secondary-text shadow-soft-card transition-colors hover:bg-hover hover:text-foreground lg:hidden"
              aria-label={t('layout.openNav')}
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="ml-auto flex flex-wrap items-center gap-2">
              <DisplayModeToggle />
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                aria-label={t('palette.open')}
                className="hidden sm:inline-flex items-center gap-1.5 rounded-xl border border-border/70 bg-card/85 px-2.5 py-1.5 text-xs font-medium text-secondary-text shadow-soft-card transition-colors hover:bg-hover hover:text-foreground"
              >
                <Search className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t('palette.triggerLabel')}</span>
                <kbd className="rounded border border-border/70 bg-background/70 px-1 py-0.5 font-mono text-[10px] text-muted-text">
                  ⌘K
                </kbd>
              </button>
              <DesktopUpdateIndicator />
              <div className="flex items-center gap-2 lg:hidden">
                <UiLanguageToggle />
                <ThemeToggle />
              </div>
            </div>
          </div>
          {children ?? <Outlet />}
        </main>
      </div>

      <Drawer
        isOpen={mobileOpen}
        onClose={() => setMobileOpen(false)}
        title={t('layout.navMenu')}
        width="max-w-xs"
        zIndex={90}
        side="left"
      >
        <SidebarNav onNavigate={() => setMobileOpen(false)} />
      </Drawer>

      </div>

      <CommandPalette
        isOpen={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onToggle={() => setPaletteOpen((prev) => !prev)}
      />
    </div>
  );
};
