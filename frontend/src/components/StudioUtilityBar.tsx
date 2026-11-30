'use client';

import { useSettings } from '../lib/SettingsContext';
import { useI18n } from '../lib/I18nContext';

interface Props {
  onOpenTour: () => void;
  panelsCollapsed: boolean;
  onTogglePanels: () => void;
}

export function StudioUtilityBar({ onOpenTour, panelsCollapsed, onTogglePanels }: Props) {
  const { theme, setTheme } = useSettings();
  const { language, setLanguage, dict } = useI18n();

  return (
    <div className="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-studio-surface/90 border border-studio-border">
      <button
        type="button"
        data-testid="theme-toggle-btn"
        onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
        className="px-2 py-1 text-[11px] rounded hover:bg-studio-surface-2 text-studio-text transition-colors"
        title={dict.toggleThemeTitle}
      >
        {theme === 'dark' ? `🌙 ${dict.darkMode}` : `☀️ ${dict.lightMode}`}
      </button>

      <button
        type="button"
        data-testid="lang-toggle-btn"
        onClick={() => setLanguage(language === 'en' ? 'es' : 'en')}
        className="px-2 py-1 text-[11px] font-mono rounded hover:bg-studio-surface-2 text-studio-text transition-colors"
        title={dict.switchLangTitle}
      >
        {language.toUpperCase()}
      </button>

      <button
        type="button"
        data-testid="tour-launch-btn"
        onClick={onOpenTour}
        className="px-2 py-1 text-[11px] rounded hover:bg-studio-surface-2 text-studio-accent transition-colors"
        title={dict.takeTour}
      >
        ? {dict.takeTour}
      </button>

      <button
        type="button"
        data-testid="toggle-panels-btn"
        onClick={onTogglePanels}
        className="px-2 py-1 text-[11px] rounded hover:bg-studio-surface-2 text-studio-text-dim hover:text-studio-text transition-colors"
        title={panelsCollapsed ? dict.expandPanels : dict.collapsePanels}
      >
        {panelsCollapsed ? '◧' : '◨'}
      </button>
    </div>
  );
}
