'use client';

import React, { createContext, useContext } from 'react';
import { useSettings } from './SettingsContext';
import { en, type TranslationDict } from './i18n/en';
import { es } from './i18n/es';

export function formatI18n(template: string, vars?: Record<string, string | number>): string {
  if (!vars) return template;
  return Object.entries(vars).reduce(
    (acc, [k, v]) => acc.replace(new RegExp(`\\{${k}\\}`, 'g'), String(v)),
    template
  );
}

interface I18nContextType {
  language: 'es' | 'en';
  setLanguage: (lang: 'es' | 'en') => void;
  dict: TranslationDict;
  t: (template: string, vars?: Record<string, string | number>) => string;
}

const I18nContext = createContext<I18nContextType | undefined>(undefined);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const { language, setLanguage } = useSettings();
  const dict = language === 'es' ? es : en;
  return (
    <I18nContext.Provider value={{ language, setLanguage, dict, t: formatI18n }}>
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    return { language: 'en' as const, setLanguage: () => {}, dict: en, t: formatI18n };
  }
  return ctx;
}
