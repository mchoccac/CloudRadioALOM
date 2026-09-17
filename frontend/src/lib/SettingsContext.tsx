'use client';

import React, { createContext, useContext, useState, useEffect } from 'react';

export type WaveformStyle = 'premium_solid' | 'mirrored_bars' | 'neon_stems' | 'fluid_gradient' | 'isometric_3d' | 'bars' | 'solid' | 'line';
export type VuMeterStyle = 'classic_analog' | 'digital_led' | 'plasma_orb' | 'radial_spectrum' | 'vfd_segments';

interface SettingsContextType {
  waveformStyle: WaveformStyle;
  setWaveformStyle: (style: WaveformStyle) => void;
  vuMeterStyle: VuMeterStyle;
  setVuMeterStyle: (style: VuMeterStyle) => void;
}

const SettingsContext = createContext<SettingsContextType | undefined>(undefined);

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [waveformStyle, setWaveformStyle] = useState<WaveformStyle>('neon_stems');
  const [vuMeterStyle, setVuMeterStyle] = useState<VuMeterStyle>('digital_led');
  const [isLoaded, setIsLoaded] = useState(false);

  // Load settings from backend API on mount
  useEffect(() => {
    fetch('http://localhost:8000/api/settings/ui')
      .then(res => res.json())
      .then(data => {
        if (data.waveform_style && ['premium_solid', 'mirrored_bars', 'neon_stems', 'fluid_gradient', 'isometric_3d', 'bars', 'solid', 'line'].includes(data.waveform_style)) {
          setWaveformStyle(data.waveform_style as WaveformStyle);
        }
        if (data.vu_meter_style && ['classic_analog', 'digital_led', 'plasma_orb', 'radial_spectrum', 'vfd_segments'].includes(data.vu_meter_style)) {
          setVuMeterStyle(data.vu_meter_style as VuMeterStyle);
        }
        setIsLoaded(true);
      })
      .catch((err) => {
        console.error('Failed to load settings:', err);
        setIsLoaded(true);
      });
  }, []);

  // Save settings to backend API when they change
  useEffect(() => {
    if (isLoaded) {
      fetch('http://localhost:8000/api/settings/ui', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          waveform_style: waveformStyle,
          vu_meter_style: vuMeterStyle
        }),
      }).catch(err => console.error('Failed to save UI styles:', err));
    }
  }, [waveformStyle, vuMeterStyle, isLoaded]);

  return (
    <SettingsContext.Provider value={{ waveformStyle, setWaveformStyle, vuMeterStyle, setVuMeterStyle }}>
      {children}
    </SettingsContext.Provider>
  );
}

export function useSettings() {
  const context = useContext(SettingsContext);
  if (context === undefined) {
    throw new Error('useSettings must be used within a SettingsProvider');
  }
  return context;
}
