'use client';

import React, { createContext, useContext, useState, useEffect } from 'react';

export type WaveformStyle = 'premium_solid' | 'mirrored_bars' | 'neon_stems' | 'fluid_gradient' | 'isometric_3d' | 'bars' | 'solid' | 'line';
export type VuMeterStyle = 'classic_analog' | 'digital_led' | 'plasma_orb' | 'radial_spectrum' | 'vfd_segments';
export type StudioTheme = 'dark' | 'light';
export type StudioLanguage = 'es' | 'en';

interface SettingsContextType {
  waveformEnabled: boolean;
  setWaveformEnabled: (enabled: boolean) => void;
  waveformStyle: WaveformStyle;
  setWaveformStyle: (style: WaveformStyle) => void;
  vuMeterStyle: VuMeterStyle;
  setVuMeterStyle: (style: VuMeterStyle) => void;
  theme: StudioTheme;
  setTheme: (theme: StudioTheme) => void;
  language: StudioLanguage;
  setLanguage: (lang: StudioLanguage) => void;
  tourCompleted: boolean;
  setTourCompleted: (done: boolean) => void;
  mainAudioDeviceId: string;
  setMainAudioDeviceId: (deviceId: string) => void;
  pflAudioDeviceId: string;
  setPflAudioDeviceId: (deviceId: string) => void;
}

const SettingsContext = createContext<SettingsContextType | undefined>(undefined);

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [waveformEnabled, setWaveformEnabled] = useState<boolean>(true);
  const [waveformStyle, setWaveformStyle] = useState<WaveformStyle>('neon_stems');
  const [vuMeterStyle, setVuMeterStyle] = useState<VuMeterStyle>('digital_led');
  const [theme, setThemeState] = useState<StudioTheme>('dark');
  const [language, setLanguageState] = useState<StudioLanguage>('en');
  const [tourCompleted, setTourCompleted] = useState<boolean>(true);
  const [mainAudioDeviceId, setMainAudioDeviceIdState] = useState<string>('default');
  const [pflAudioDeviceId, setPflAudioDeviceIdState] = useState<string>('default');
  const [isLoaded, setIsLoaded] = useState(false);

  const applyThemeClass = (t: StudioTheme) => {
    if (typeof document !== 'undefined') {
      document.documentElement.classList.remove('dark', 'light');
      document.documentElement.classList.add(t);
    }
  };

  const applyLanguageAttr = (lang: StudioLanguage) => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = lang;
    }
  };

  const setTheme = (t: StudioTheme) => {
    setThemeState(t);
    applyThemeClass(t);
    try { localStorage.setItem('alom_theme', t); } catch {}
  };

  const setLanguage = (lang: StudioLanguage) => {
    setLanguageState(lang);
    applyLanguageAttr(lang);
    try { localStorage.setItem('alom_language', lang); } catch {}
  };

  const setMainAudioDeviceId = (deviceId: string) => {
    const val = deviceId || 'default';
    setMainAudioDeviceIdState(val);
    try {
      localStorage.setItem('alom_main_audio_device', val);
      window.dispatchEvent(new CustomEvent('alom-main-sink-changed', { detail: val }));
    } catch {}
  };

  const setPflAudioDeviceId = (deviceId: string) => {
    const val = deviceId || 'default';
    setPflAudioDeviceIdState(val);
    try { localStorage.setItem('alom_pfl_audio_device', val); } catch {}
  };

  useEffect(() => {
    try {
      const savedTheme = localStorage.getItem('alom_theme');
      if (savedTheme === 'light' || savedTheme === 'dark') {
        setThemeState(savedTheme);
        applyThemeClass(savedTheme);
      }
      const savedLang = localStorage.getItem('alom_language');
      if (savedLang === 'es' || savedLang === 'en') {
        setLanguageState(savedLang);
        applyLanguageAttr(savedLang);
      }
      const savedMainDev = localStorage.getItem('alom_main_audio_device');
      if (savedMainDev) setMainAudioDeviceIdState(savedMainDev);
      const savedPflDev = localStorage.getItem('alom_pfl_audio_device');
      if (savedPflDev) setPflAudioDeviceIdState(savedPflDev);
    } catch {}

    fetch(`${API_BASE}/api/settings/ui`)
      .then(res => res.json())
      .then(data => {
        if (typeof data.waveform_enabled === 'boolean') {
          setWaveformEnabled(data.waveform_enabled);
        }
        if (data.waveform_style && ['premium_solid', 'mirrored_bars', 'neon_stems', 'fluid_gradient', 'isometric_3d', 'bars', 'solid', 'line'].includes(data.waveform_style)) {
          setWaveformStyle(data.waveform_style as WaveformStyle);
        }
        if (data.vu_meter_style && ['classic_analog', 'digital_led', 'plasma_orb', 'radial_spectrum', 'vfd_segments'].includes(data.vu_meter_style)) {
          setVuMeterStyle(data.vu_meter_style as VuMeterStyle);
        }
        if (data.theme === 'light' || data.theme === 'dark') {
          setThemeState(data.theme);
          applyThemeClass(data.theme);
        }
        if (data.language === 'es' || data.language === 'en') {
          setLanguageState(data.language);
          applyLanguageAttr(data.language);
        }
        if (typeof data.tour_completed === 'boolean') {
          setTourCompleted(data.tour_completed);
        }
        setIsLoaded(true);
      })
      .catch(() => {
        setIsLoaded(true);
      });
  }, []);

  useEffect(() => {
    if (isLoaded) {
      fetch(`${API_BASE}/api/settings/ui`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          waveform_enabled: waveformEnabled,
          waveform_style: waveformStyle,
          vu_meter_style: vuMeterStyle,
          theme,
          language,
          tour_completed: tourCompleted,
        }),
      }).catch(() => {});
    }
  }, [waveformEnabled, waveformStyle, vuMeterStyle, theme, language, tourCompleted, isLoaded]);

  return (
    <SettingsContext.Provider
      value={{
        waveformEnabled,
        setWaveformEnabled,
        waveformStyle,
        setWaveformStyle,
        vuMeterStyle,
        setVuMeterStyle,
        theme,
        setTheme,
        language,
        setLanguage,
        tourCompleted,
        setTourCompleted,
        mainAudioDeviceId,
        setMainAudioDeviceId,
        pflAudioDeviceId,
        setPflAudioDeviceId,
      }}
    >
      {children}
    </SettingsContext.Provider>
  );
}

export function useSettings() {
  const context = useContext(SettingsContext);
  if (!context) {
    throw new Error('useSettings must be used within a SettingsProvider');
  }
  return context;
}
