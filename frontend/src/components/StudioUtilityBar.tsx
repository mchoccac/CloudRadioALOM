'use client';

import { useSettings } from '../lib/SettingsContext';
import { useI18n } from '../lib/I18nContext';
import { Moon, Sun, HelpCircle, PanelLeftClose, PanelLeftOpen } from 'lucide-react';

interface Props {
  onOpenTour: () => void;
  panelsCollapsed: boolean;
  onTogglePanels: () => void;
}

export function StudioUtilityBar({ onOpenTour, panelsCollapsed, onTogglePanels }: Props) {
  const { theme, setTheme } = useSettings();
  const { language, setLanguage, dict } = useI18n();

  return (
    <div className="flex items-center gap-0.5 px-1.5 py-0.5 rounded-md bg-studio-surface-2/70 border border-studio-border">
      <button
        type="button"
        data-testid="theme-toggle-btn"
        onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
        className="p-1.5 rounded hover:bg-studio-surface text-studio-text-dim hover:text-studio-text transition-colors"
        title={dict.toggleThemeTitle}
      >
        {theme === 'dark' ? <Moon className="w-3.5 h-3.5" strokeWidth={1.75} /> : <Sun className="w-3.5 h-3.5" strokeWidth={1.75} />}
      </button>

      <button
        type="button"
        data-testid="lang-toggle-btn"
        onClick={() => setLanguage(language === 'en' ? 'es' : 'en')}
        className="px-1.5 py-1 text-[11px] font-mono font-medium rounded hover:bg-studio-surface text-studio-text-dim hover:text-studio-text transition-colors"
        title={dict.switchLangTitle}
      >
        {language.toUpperCase()}
      </button>

      <button
        type="button"
        data-testid="tour-launch-btn"
        onClick={onOpenTour}
        className="p-1.5 rounded hover:bg-studio-surface text-studio-text-dim hover:text-studio-accent transition-colors"
        title={dict.takeTour}
      >
        <HelpCircle className="w-3.5 h-3.5" strokeWidth={1.75} />
      </button>

      <button
        type="button"
        data-testid="toggle-panels-btn"
        onClick={onTogglePanels}
        className="p-1.5 rounded hover:bg-studio-surface text-studio-text-dim hover:text-studio-text transition-colors"
        title={panelsCollapsed ? dict.expandPanels : dict.collapsePanels}
      >
        {panelsCollapsed ? <PanelLeftOpen className="w-3.5 h-3.5" strokeWidth={1.75} /> : <PanelLeftClose className="w-3.5 h-3.5" strokeWidth={1.75} />}
      </button>
    </div>
  );
}
