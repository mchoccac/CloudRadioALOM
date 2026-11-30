'use client';

import { useState, useCallback } from 'react';

interface Props {
  volume: number;
  onChange: (volume: number) => void;
}

export function VolumeControl({ volume, onChange }: Props) {
  const [prevVolume, setPrevVolume] = useState(0.8);

  const handleChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const val = parseFloat(e.target.value);
      if (val > 0) setPrevVolume(val);
      onChange(val);
    },
    [onChange]
  );

  const toggleMute = useCallback(() => {
    if (volume > 0) {
      setPrevVolume(volume);
      onChange(0);
    } else {
      onChange(prevVolume > 0 ? prevVolume : 0.8);
    }
  }, [volume, prevVolume, onChange]);

  const volumePercent = Math.round(volume * 100);

  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        onClick={toggleMute}
        className="text-sm select-none hover:opacity-80 transition-opacity"
        title={volumePercent === 0 ? 'Unmute' : 'Mute'}
        aria-label={volumePercent === 0 ? 'Unmute' : 'Mute'}
      >
        {volumePercent === 0 ? '🔇' : volumePercent < 50 ? '🔉' : '🔊'}
      </button>
      <div className="relative flex items-center">
        <input
          type="range"
          min="0"
          max="1"
          step="0.01"
          value={volume}
          onChange={handleChange}
          className="w-20 h-1 appearance-none bg-studio-surface-2 rounded-full cursor-pointer
                     [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-3 
                     [&::-webkit-slider-thumb]:h-3 [&::-webkit-slider-thumb]:rounded-full 
                     [&::-webkit-slider-thumb]:bg-studio-accent
                     [&::-webkit-slider-thumb]:hover:bg-studio-accent-hover
                     [&::-webkit-slider-thumb]:transition-colors"
        />
        <div
          className="absolute left-0 top-1/2 -translate-y-1/2 h-1 rounded-full pointer-events-none bg-studio-accent/50"
          style={{ width: `${volumePercent}%` }}
        />
      </div>
      <span className="text-xs text-studio-text-dim font-mono w-8 text-right tabular-nums">
        {volumePercent}%
      </span>
    </div>
  );
}
