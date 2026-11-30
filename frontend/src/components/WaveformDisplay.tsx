'use client';

import { useEffect, useRef } from 'react';
import { useSettings } from '@/lib/SettingsContext';

interface Props {
  peaks: number[];
  progressPct: number; // 0 to 100
}

export function WaveformDisplay({ peaks, progressPct }: Props) {
  const { waveformEnabled, waveformStyle, theme } = useSettings();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (!waveformEnabled) return;
    const canvas = canvasRef.current;
    if (!canvas || !peaks || peaks.length === 0) return;

    const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1;
    const width = canvas.clientWidth || 600;
    const height = canvas.clientHeight || 80;
    if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);

    const isLight = theme === 'light';
    const rootStyle = getComputedStyle(document.documentElement);
    const accentRgb = rootStyle.getPropertyValue('--studio-accent-rgb').trim() || '56 189 248';
    const playedColor = `rgb(${accentRgb.replace(/\s+/g, ', ')})`;
    const unplayedColor = isLight ? 'rgba(15, 23, 42, 0.22)' : 'rgba(148, 163, 184, 0.28)';

    const n = peaks.length;
    const progressRatio = Math.max(0, Math.min(1, progressPct / 100));

    if (waveformStyle === 'mirrored_bars' || waveformStyle === 'bars' || waveformStyle === 'neon_stems' || waveformStyle === 'isometric_3d') {
      const gap = 2;
      const barWidth = Math.max(2, (width - gap * (n - 1)) / n);
      const midY = height / 2;

      for (let i = 0; i < n; i++) {
        const val = Math.max(0.05, Math.min(1, peaks[i]));
        const x = i * (barWidth + gap);
        const isPlayed = i / n <= progressRatio;
        ctx.fillStyle = isPlayed ? playedColor : unplayedColor;

        if (waveformStyle === 'mirrored_bars' || waveformStyle === 'isometric_3d') {
          const barH = Math.max(4, val * (height * 0.85));
          ctx.fillRect(x, midY - barH / 2, barWidth, barH);
        } else {
          const barH = Math.max(4, val * (height * 0.9));
          ctx.fillRect(x, height - barH, barWidth, barH);
        }
      }
    } else {
      // Solid / fluid_gradient / line modes
      const step = n > 1 ? width / (n - 1) : width;

      const drawPath = (endIndex: number) => {
        ctx.beginPath();
        ctx.moveTo(0, height);
        for (let i = 0; i <= endIndex; i++) {
          const x = i * step;
          const y = height - Math.max(4, peaks[i] * height * 0.9);
          ctx.lineTo(x, y);
        }
        ctx.lineTo(endIndex * step, height);
        ctx.closePath();
      };

      // Unplayed background
      drawPath(n - 1);
      ctx.fillStyle = unplayedColor;
      ctx.fill();

      // Played region clipped
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, width * progressRatio, height);
      ctx.clip();
      drawPath(n - 1);
      ctx.fillStyle = playedColor;
      ctx.fill();
      ctx.restore();
    }

    ctx.restore();
  }, [peaks, progressPct, waveformEnabled, waveformStyle, theme]);

  if (!waveformEnabled || !peaks || peaks.length === 0) {
    return null;
  }

  return (
    <canvas
      ref={canvasRef}
      data-testid="waveform-canvas"
      className="absolute inset-0 w-full h-full pointer-events-none opacity-85"
    />
  );
}
