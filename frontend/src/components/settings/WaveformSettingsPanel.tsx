'use client';

import { useSettings, WaveformStyle } from '@/lib/SettingsContext';
import { Activity, Square, Minus, Check } from 'lucide-react';

interface Props {
  onClose: () => void;
}

export function WaveformSettingsPanel({ onClose }: Props) {
  const { waveformStyle, setWaveformStyle } = useSettings();

  const styleOptions: { id: WaveformStyle; label: string; icon: React.ReactNode; description: string }[] = [
    {
      id: 'neon_stems',
      label: 'Neon Stems',
      icon: <Activity className="w-5 h-5" />,
      description: 'Thin stems with cyan bloom at the peaks. Highly dynamic.',
    },
    {
      id: 'premium_solid',
      label: 'Premium Solid',
      icon: <Square className="w-5 h-5" />,
      description: 'Smooth filled waveform with an opacity gradient.',
    },
    {
      id: 'mirrored_bars',
      label: 'Mirrored Bars',
      icon: <Activity className="w-5 h-5" />,
      description: 'Symmetrical vertical bars expanding from the center.',
    },
    {
      id: 'fluid_gradient',
      label: 'Fluid Gradient',
      icon: <Activity className="w-5 h-5" />,
      description: 'Solid wave with flowing holographic color gradients.',
    },
    {
      id: 'isometric_3d',
      label: '3D Isometric',
      icon: <Square className="w-5 h-5" />,
      description: '3D isometric bars with dynamic shading and depth.',
    },
    {
      id: 'bars',
      label: 'Bars/Spectrum',
      icon: <Activity className="w-5 h-5" />,
      description: 'Classic segmented visualizer bars',
    },
    {
      id: 'solid',
      label: 'Classic/Solid',
      icon: <Square className="w-5 h-5" />,
      description: 'Filled continuous waveform block',
    },
    {
      id: 'line',
      label: 'Line/Minimal',
      icon: <Minus className="w-5 h-5" />,
      description: 'Clean, elegant single stroke',
    },
  ];

  return (
    <div className="p-4 space-y-4">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold text-white">Waveform Presets</h3>
        <p className="text-xs text-studio-text-dim">
          Choose a premium visualizer style for the ON AIR DECK.
        </p>
      </div>

      <div className="space-y-2 mt-4 max-h-[60vh] overflow-y-auto pr-2 custom-scrollbar">
        {styleOptions.map((option) => (
          <button
            key={option.id}
            onClick={() => setWaveformStyle(option.id)}
            className={`w-full flex items-center gap-4 p-4 rounded-xl text-left transition-all duration-300 group relative border
              ${waveformStyle === option.id 
                ? 'bg-gradient-to-br from-[#080A0E] to-[#11141B] border-studio-accent shadow-[0_0_15px_rgba(6,182,212,0.3)]' 
                : 'bg-studio-surface-2 border-transparent hover:bg-studio-surface-3 text-studio-text-dim hover:text-white'
              }`}
          >
            <div className={`p-3 rounded-lg transition-colors
              ${waveformStyle === option.id ? 'bg-studio-accent/20 text-studio-accent shadow-inner' : 'bg-black/30 group-hover:bg-black/50'}
            `}>
              {option.icon}
            </div>
            
            <div className="flex-1 min-w-0">
              <div className={`text-sm font-bold ${waveformStyle === option.id ? 'text-white' : ''}`}>{option.label}</div>
              <div className="text-xs text-studio-text-dim/80 mt-1 leading-relaxed">{option.description}</div>
            </div>

            {waveformStyle === option.id && (
              <div className="w-6 h-6 rounded-full bg-studio-accent/20 flex items-center justify-center shrink-0 shadow-[0_0_10px_rgba(6,182,212,0.5)]">
                <Check className="w-3.5 h-3.5 text-studio-accent" />
              </div>
            )}
          </button>
        ))}
      </div>
      
      <div className="pt-4 flex justify-end border-t border-studio-border mt-4">
        <button
          onClick={onClose}
          className="px-6 py-2 text-sm font-semibold bg-studio-surface-2 hover:bg-studio-surface-3 rounded-lg text-white transition-all shadow-md"
        >
          Close
        </button>
      </div>
    </div>
  );
}
