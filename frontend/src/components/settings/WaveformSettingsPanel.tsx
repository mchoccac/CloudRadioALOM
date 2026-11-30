'use client';

import { useSettings, WaveformStyle } from '@/lib/SettingsContext';
import { useI18n } from '@/lib/I18nContext';
import { Activity, Square, Minus, Check } from 'lucide-react';

interface Props {
  onClose: () => void;
}

export function WaveformSettingsPanel({ onClose }: Props) {
  const { waveformStyle, setWaveformStyle } = useSettings();
  const { dict } = useI18n();

  const styleOptions: { id: WaveformStyle; label: string; icon: React.ReactNode; description: string }[] = [
    {
      id: 'neon_stems',
      label: dict.settingsWaveform.neonStems,
      icon: <Activity className="w-5 h-5" />,
      description: dict.settingsWaveform.neonStemsDesc,
    },
    {
      id: 'premium_solid',
      label: dict.settingsWaveform.premiumSolid,
      icon: <Square className="w-5 h-5" />,
      description: dict.settingsWaveform.premiumSolidDesc,
    },
    {
      id: 'mirrored_bars',
      label: dict.settingsWaveform.mirroredBars,
      icon: <Activity className="w-5 h-5" />,
      description: dict.settingsWaveform.mirroredBarsDesc,
    },
    {
      id: 'fluid_gradient',
      label: dict.settingsWaveform.fluidGradient,
      icon: <Activity className="w-5 h-5" />,
      description: dict.settingsWaveform.fluidGradientDesc,
    },
    {
      id: 'isometric_3d',
      label: dict.settingsWaveform.isometric3d,
      icon: <Square className="w-5 h-5" />,
      description: dict.settingsWaveform.isometric3dDesc,
    },
    {
      id: 'bars',
      label: dict.settingsWaveform.bars,
      icon: <Activity className="w-5 h-5" />,
      description: dict.settingsWaveform.barsDesc,
    },
    {
      id: 'solid',
      label: dict.settingsWaveform.solid,
      icon: <Square className="w-5 h-5" />,
      description: dict.settingsWaveform.solidDesc,
    },
    {
      id: 'line',
      label: dict.settingsWaveform.line,
      icon: <Minus className="w-5 h-5" />,
      description: dict.settingsWaveform.lineDesc,
    },
  ];

  return (
    <div className="p-4 space-y-4">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold text-studio-text">{dict.settingsWaveform.title}</h3>
        <p className="text-xs text-studio-text-dim">
          {dict.settingsWaveform.subtitle}
        </p>
      </div>

      <div className="space-y-2 mt-4 max-h-[60vh] overflow-y-auto pr-2 custom-scrollbar">
        {styleOptions.map((option) => (
          <button
            key={option.id}
            onClick={() => setWaveformStyle(option.id)}
            className={`w-full flex items-center gap-4 p-4 rounded-xl text-left transition-all duration-300 group relative border
              ${waveformStyle === option.id 
                ? 'bg-studio-accent/10 border-studio-accent shadow-[0_0_15px_rgba(6,182,212,0.2)]' 
                : 'bg-studio-surface-2 border-studio-border hover:bg-studio-surface text-studio-text-dim hover:text-studio-text'
              }`}
          >
            <div className={`p-3 rounded-lg transition-colors
              ${waveformStyle === option.id ? 'bg-studio-accent/20 text-studio-accent shadow-inner' : 'bg-studio-surface group-hover:bg-studio-surface-2'}
            `}>
              {option.icon}
            </div>
            
            <div className="flex-1 min-w-0">
              <div className={`text-sm font-bold ${waveformStyle === option.id ? 'text-studio-text' : ''}`}>{option.label}</div>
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
          className="px-6 py-2 text-sm font-semibold bg-studio-surface-2 hover:bg-studio-surface-3 rounded-lg text-studio-text transition-all shadow-md"
        >
          {dict.common.close}
        </button>
      </div>
    </div>
  );
}
