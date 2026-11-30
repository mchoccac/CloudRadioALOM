'use client';

import { useSettings } from '@/lib/SettingsContext';
import { useMemo } from 'react';

interface Props {
  vuLevel: number; // in dB, e.g., -120 to 0
  vuLeft?: number;
  vuRight?: number;
  clipDetected?: boolean;
  momentaryLufs?: number;
}

export function VuMeterDisplay({ vuLevel, vuLeft, vuRight, clipDetected, momentaryLufs }: Props) {
  const { vuMeterStyle } = useSettings();

  // Normalize VU level from -60dB to 0dB -> 0 to 1
  const norm = (db: number) => (db <= -60 ? 0 : Math.min(1, Math.max(0, (db + 60) / 60)));
  const vuNormalized = norm(vuLevel);
  const leftNorm = norm(vuLeft ?? vuLevel);
  const rightNorm = norm(vuRight ?? vuLevel);

  // 1. DIGITAL LED BAR (Stereo L/R + Clip LED + LUFS)
  if (vuMeterStyle === 'digital_led') {
    const renderChannel = (nVal: number, label: string) => (
      <div className="flex items-center gap-1">
        <span className="text-[8px] font-mono text-studio-text-dim w-2">{label}</span>
        <div className="flex items-center gap-[1.5px] h-2.5 w-20">
          {Array.from({ length: 14 }).map((_, i) => {
            const active = nVal > i / 14;
            let color = 'bg-emerald-500';
            if (i > 11) color = 'bg-rose-500';
            else if (i > 8) color = 'bg-amber-400';
            return (
              <div
                key={i}
                className={`flex-1 h-full rounded-[1px] transition-opacity duration-75 ${color}`}
                style={{ opacity: active ? 1 : 0.16 }}
              />
            );
          })}
        </div>
      </div>
    );

    return (
      <div data-testid="stereo-vu-meter" className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <div className="flex flex-col gap-0.5">
            {renderChannel(leftNorm, 'L')}
            {renderChannel(rightNorm, 'R')}
          </div>
          <div
            title={clipDetected ? 'CLIP' : 'OK'}
            className={`w-2 h-2 rounded-full ${clipDetected ? 'bg-rose-500 shadow-[0_0_6px_#f43f5e]' : 'bg-studio-surface-2'}`}
          />
        </div>
        <div className="flex items-center justify-between text-[9px] font-mono text-studio-text-dim leading-none">
          <span>{vuLevel > -110 ? `${vuLevel.toFixed(1)} dB` : '-∞ dB'}</span>
          {typeof momentaryLufs === 'number' && momentaryLufs > -69 && (
            <span className="text-studio-accent">{momentaryLufs.toFixed(1)} LUFS</span>
          )}
        </div>
      </div>
    );
  }

  // 2. VFD SEGMENTS (Vintage Fluorescent Cyan)
  if (vuMeterStyle === 'vfd_segments') {
    return (
      <div className="flex flex-col-reverse justify-between gap-[1px] h-10 w-8 p-1 bg-black/50 border border-slate-800 rounded-md">
        {Array.from({ length: 12 }).map((_, i) => {
          const threshold = i / 12;
          const active = vuNormalized > threshold;
          return (
            <div
              key={i}
              className={`w-full h-[2px] transition-all duration-75 ${
                active 
                  ? 'bg-[#0ff] shadow-[0_0_5px_#0ff]' 
                  : 'bg-[#0ff]/10'
              }`}
            />
          );
        })}
      </div>
    );
  }

  // 3. CLASSIC ANALOG (Retro Needle)
  if (vuMeterStyle === 'classic_analog') {
    // Needle angle from -45 to +45 deg
    const angle = -45 + (vuNormalized * 90);
    return (
      <div className="relative w-12 h-10 bg-[#fdf5e6] border-2 border-stone-800 rounded-md overflow-hidden shadow-inner flex flex-col items-center justify-end pb-1">
        {/* Scale Arcs */}
        <div className="absolute top-2 w-14 h-14 rounded-full border border-t-stone-800 border-x-transparent border-b-transparent opacity-20" />
        <div className="absolute top-3 w-10 h-10 rounded-full border-2 border-t-red-500 border-x-transparent border-b-transparent opacity-60" />
        
        {/* Pivot */}
        <div className="w-2 h-2 bg-stone-900 rounded-full z-10" />
        
        {/* Needle */}
        <div 
          className="absolute bottom-1 w-[1.5px] h-7 bg-red-600 origin-bottom transition-transform duration-100"
          style={{ transform: `rotate(${angle}deg)` }}
        />
        
        {/* Shadow */}
        <div className="absolute inset-0 shadow-[inset_0_4px_8px_rgba(0,0,0,0.2)] pointer-events-none" />
      </div>
    );
  }

  // 4. PLASMA ORB (Glowing Sphere)
  if (vuMeterStyle === 'plasma_orb') {
    const scale = 0.8 + (vuNormalized * 0.4);
    const glow = vuNormalized * 20;
    
    // Color transitions from blue -> purple -> pink based on intensity
    const getOrbColor = (val: number) => {
      if (val < 0.5) return `rgba(14, 165, 233, ${0.5 + val})`; // Cyan
      if (val < 0.8) return `rgba(168, 85, 247, ${val})`; // Purple
      return `rgba(236, 72, 153, ${val})`; // Pink
    };
    const color = getOrbColor(vuNormalized);

    return (
      <div className="w-10 h-10 flex items-center justify-center bg-black/30 rounded-full border border-slate-800/50 relative overflow-hidden">
        {/* Base dark orb */}
        <div className="absolute w-8 h-8 rounded-full bg-slate-900 shadow-inner" />
        {/* Reactive plasma core */}
        <div 
          className="w-4 h-4 rounded-full transition-all duration-100 ease-out"
          style={{
            backgroundColor: color,
            transform: `scale(${scale})`,
            boxShadow: `0 0 ${glow}px ${glow/2}px ${color}`,
            opacity: 0.5 + (vuNormalized * 0.5)
          }}
        />
      </div>
    );
  }

  // 5. RADIAL SPECTRUM (Arc bars)
  if (vuMeterStyle === 'radial_spectrum') {
    const segments = 12;
    return (
      <div className="relative w-12 h-10 overflow-hidden flex items-end justify-center pb-1">
        {/* Semicircle bounding box */}
        <div className="relative w-10 h-5">
          {Array.from({ length: segments }).map((_, i) => {
            const threshold = i / segments;
            const active = vuNormalized > threshold;
            const angle = -90 + (i * (180 / (segments - 1))); // -90 to +90
            
            let color = 'bg-emerald-400';
            let shadow = 'rgba(52,211,153,0.5)';
            if (i > 8) { color = 'bg-rose-500'; shadow = 'rgba(244,63,94,0.5)'; }
            else if (i > 5) { color = 'bg-amber-400'; shadow = 'rgba(251,191,36,0.5)'; }

            return (
              <div
                key={i}
                className="absolute bottom-0 left-1/2 w-[2px] origin-bottom transition-all duration-75"
                style={{
                  height: '20px',
                  transform: `translateX(-50%) rotate(${angle}deg)`,
                }}
              >
                {/* The actual colored dash positioned at the top of the invisible radius */}
                <div 
                  className={`w-full transition-colors duration-75 rounded-full ${
                    active ? color : 'bg-slate-700'
                  }`}
                  style={{
                    height: '6px',
                    boxShadow: active ? `0 0 4px ${shadow}` : 'none'
                  }}
                />
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  return null;
}
