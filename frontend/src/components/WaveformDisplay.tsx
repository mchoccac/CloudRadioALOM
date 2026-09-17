'use client';

import { useMemo } from 'react';
import { useSettings } from '@/lib/SettingsContext';

interface Props {
  peaks: number[];
  progressPct: number; // 0 to 100
}

export function WaveformDisplay({ peaks, progressPct }: Props) {
  const { waveformStyle } = useSettings();

  if (!peaks || peaks.length === 0) {
    return null;
  }

  // Pre-calculate paths for SVG modes to ensure high performance
  const svgPaths = useMemo(() => {
    if (waveformStyle === 'mirrored_bars' || waveformStyle === 'isometric_3d') return null;

    const width = 1000;
    const height = 100;
    const step = width / (peaks.length - 1);
    
    const d = peaks.reduce((acc, val, i) => {
      const x = i * step;
      const y = height - Math.max(4, val * 100);
      return i === 0 ? `M ${x},${y}` : `${acc} L ${x},${y}`;
    }, '');

    const solidD = `${d} L ${width},${height} L 0,${height} Z`;

    return { lineD: d, solidD: solidD, width, height, step };
  }, [peaks, waveformStyle]);


  // ─── 1. MIRRORED BARS ─────────────────────────────────────────
  if (waveformStyle === 'mirrored_bars') {
    return (
      <div className="absolute inset-0 flex items-center justify-between px-0.5 gap-[2px] pointer-events-none opacity-80 mix-blend-screen transition-opacity duration-500">
        {peaks.map((val, i) => {
          const pct = (i / peaks.length) * 100;
          const isPlayed = pct <= progressPct;
          const h = Math.max(4, val * 100);

          return (
            <div key={i} className="flex flex-col items-center justify-center w-full h-full gap-[1px]">
              {/* Top bar */}
              <div
                className={`w-full rounded-t-sm transition-all duration-300 ${
                  isPlayed 
                    ? 'bg-gradient-to-t from-cyan-400 to-cyan-200 drop-shadow-[0_0_5px_rgba(6,182,212,0.8)]' 
                    : 'bg-studio-text-dim/40'
                }`}
                style={{ height: `${h / 2}%` }}
              />
              {/* Bottom mirrored bar */}
              <div
                className={`w-full rounded-b-sm transition-all duration-300 ${
                  isPlayed 
                    ? 'bg-gradient-to-b from-cyan-400/80 to-cyan-200/20 drop-shadow-[0_0_5px_rgba(6,182,212,0.5)]' 
                    : 'bg-studio-text-dim/20'
                }`}
                style={{ height: `${h / 2}%` }}
              />
            </div>
          );
        })}
      </div>
    );
  }

  // ─── 2. 3D ISOMETRIC BARS ──────────────────────────────────────
  if (waveformStyle === 'isometric_3d') {
    return (
      <div className="absolute inset-0 flex items-end justify-between px-0.5 gap-[4px] pointer-events-none opacity-90 transition-opacity duration-500 pb-2">
        {peaks.map((val, i) => {
          const pct = (i / peaks.length) * 100;
          const isPlayed = pct <= progressPct;
          const h = Math.max(4, val * 90); // slightly scale down to fit 3d top

          return (
            <div
              key={i}
              className="relative w-full transition-all duration-300"
              style={{ height: `${h}%` }}
            >
              {/* Front Face */}
              <div className={`absolute inset-0 z-10 transition-colors duration-300 ${
                isPlayed ? 'bg-cyan-500' : 'bg-slate-600'
              }`} />
              
              {/* Right Side Face (3D effect) */}
              <div 
                className={`absolute top-0 right-[-3px] w-[3px] h-full z-0 origin-left skew-y-[-45deg] transition-colors duration-300 ${
                  isPlayed ? 'bg-cyan-700' : 'bg-slate-800'
                }`} 
              />
              
              {/* Top Face (3D effect) */}
              <div 
                className={`absolute top-[-3px] left-0 w-full h-[3px] z-20 origin-bottom skew-x-[-45deg] transition-colors duration-300 ${
                  isPlayed ? 'bg-cyan-300' : 'bg-slate-400'
                }`} 
              />
              
              {/* Glow for played */}
              {isPlayed && (
                <div className="absolute inset-0 bg-cyan-400/30 blur-sm z-30 pointer-events-none" />
              )}
            </div>
          );
        })}
      </div>
    );
  }

  // ─── SVG MODES (PREMIUM SOLID, NEON STEMS, FLUID GRADIENT) ───
  if (!svgPaths) return null;
  const { lineD, solidD, width, height, step } = svgPaths;

  return (
    <div className="absolute inset-0 pointer-events-none opacity-90 mix-blend-screen overflow-hidden transition-opacity duration-500">
      <svg 
        viewBox={`0 0 ${width} ${height}`} 
        preserveAspectRatio="none" 
        className="w-full h-full absolute inset-0"
      >
        <defs>
          {/* Gradients */}
          <linearGradient id="premiumSolidPlayed" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.95" />
            <stop offset="50%" stopColor="#0891b2" stopOpacity="0.7" />
            <stop offset="100%" stopColor="#0891b2" stopOpacity="0.1" />
          </linearGradient>
          <linearGradient id="premiumSolidUnplayed" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#94a3b8" stopOpacity="0.5" />
            <stop offset="100%" stopColor="#475569" stopOpacity="0.1" />
          </linearGradient>
          
          <linearGradient id="fluidGradient" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#0ea5e9">
              <animate attributeName="stop-color" values="#0ea5e9;#8b5cf6;#ec4899;#0ea5e9" dur="4s" repeatCount="indefinite" />
            </stop>
            <stop offset="50%" stopColor="#8b5cf6">
              <animate attributeName="stop-color" values="#8b5cf6;#ec4899;#0ea5e9;#8b5cf6" dur="4s" repeatCount="indefinite" />
            </stop>
            <stop offset="100%" stopColor="#ec4899">
              <animate attributeName="stop-color" values="#ec4899;#0ea5e9;#8b5cf6;#ec4899" dur="4s" repeatCount="indefinite" />
            </stop>
          </linearGradient>

          {/* Clip Paths */}
          <clipPath id="clipPlayed">
            <rect x="0" y="0" width={`${progressPct}%`} height="100%" />
          </clipPath>
          <clipPath id="clipUnplayed">
            <rect x={`${progressPct}%`} y="0" width={`${100 - progressPct}%`} height="100%" />
          </clipPath>
        </defs>

        {/* ─── 3. PREMIUM SOLID ─── */}
        {waveformStyle === 'premium_solid' && (
          <>
            <path
              d={solidD}
              fill="url(#premiumSolidUnplayed)"
              clipPath="url(#clipUnplayed)"
              className="transition-all duration-300"
            />
            <path
              d={solidD}
              fill="url(#premiumSolidPlayed)"
              clipPath="url(#clipPlayed)"
              className="transition-all duration-300 drop-shadow-[0_0_12px_rgba(34,211,238,0.4)]"
            />
            {/* Top border line for extra crispness */}
            <path
              d={lineD}
              fill="none"
              stroke="#67e8f9"
              strokeWidth="2"
              clipPath="url(#clipPlayed)"
              className="transition-all duration-300 opacity-80"
            />
          </>
        )}

        {/* ─── 4. FLUID GRADIENT ─── */}
        {waveformStyle === 'fluid_gradient' && (
          <>
            <path
              d={solidD}
              fill="#334155"
              clipPath="url(#clipUnplayed)"
              className="transition-all duration-300 opacity-40"
            />
            <path
              d={solidD}
              fill="url(#fluidGradient)"
              clipPath="url(#clipPlayed)"
              className="transition-all duration-300 drop-shadow-[0_0_15px_rgba(139,92,246,0.6)]"
            />
          </>
        )}

        {/* ─── 5. NEON STEMS ─── */}
        {waveformStyle === 'neon_stems' && (
          <>
            {/* We draw the stems using vertical lines in the path */}
            {peaks.map((val, i) => {
              const x = i * step;
              const y = height - Math.max(4, val * 100);
              const isPlayed = (i / peaks.length) * 100 <= progressPct;
              
              if (!isPlayed) {
                return (
                  <g key={`unplayed-${i}`}>
                    <line x1={x} y1={height} x2={x} y2={y} stroke="#475569" strokeWidth="2" opacity="0.4" />
                    <circle cx={x} cy={y} r="2" fill="#64748b" opacity="0.6" />
                  </g>
                );
              }
              return (
                <g key={`played-${i}`} className="drop-shadow-[0_0_6px_rgba(6,182,212,1)]">
                  <line x1={x} y1={height} x2={x} y2={y} stroke="#0891b2" strokeWidth="2" />
                  <circle cx={x} cy={y} r="3" fill="#22d3ee" className="drop-shadow-[0_0_8px_rgba(255,255,255,0.8)]" />
                </g>
              );
            })}
          </>
        )}
        {/* ─── 6. CLASSIC BARS ─── */}
        {waveformStyle === 'bars' && (
          <foreignObject x="0" y="0" width={width} height={height} className="opacity-60">
            <div className="absolute inset-0 flex items-end justify-between px-0.5 gap-[2px]">
              {peaks.map((val, i) => {
                const pct = (i / peaks.length) * 100;
                const isPlayed = pct <= progressPct;

                return (
                  <div
                    key={i}
                    className={`w-full rounded-t-sm transition-all duration-300 ${
                      isPlayed 
                        ? 'bg-gradient-to-t from-cyan-500 to-cyan-300 drop-shadow-[0_0_4px_rgba(6,182,212,0.8)]' 
                        : 'bg-studio-text-dim/30'
                    }`}
                    style={{ height: `${Math.max(4, val * 100)}%` }}
                  />
                );
              })}
            </div>
          </foreignObject>
        )}

        {/* ─── 7. CLASSIC SOLID ─── */}
        {waveformStyle === 'solid' && (
          <>
            <path
              d={solidD}
              fill="url(#premiumSolidUnplayed)" // Reuse the premium solid unplayed for classic as well
              clipPath="url(#clipUnplayed)"
              className="transition-all duration-300"
            />
            <path
              d={solidD}
              fill="url(#premiumSolidPlayed)"
              clipPath="url(#clipPlayed)"
              className="transition-all duration-300 drop-shadow-[0_0_10px_rgba(34,211,238,0.5)]"
            />
          </>
        )}

        {/* ─── 8. MINIMAL LINE ─── */}
        {waveformStyle === 'line' && (
          <>
            <path
              d={lineD}
              fill="none"
              stroke="#64748b"
              strokeWidth="3"
              strokeLinecap="round"
              strokeLinejoin="round"
              clipPath="url(#clipUnplayed)"
              className="opacity-50 transition-all duration-300"
            />
            <path
              d={lineD}
              fill="none"
              stroke="#22d3ee"
              strokeWidth="4"
              strokeLinecap="round"
              strokeLinejoin="round"
              clipPath="url(#clipPlayed)"
              className="transition-all duration-300 drop-shadow-[0_0_10px_rgba(34,211,238,0.8)]"
            />
          </>
        )}
      </svg>
    </div>
  );
}
