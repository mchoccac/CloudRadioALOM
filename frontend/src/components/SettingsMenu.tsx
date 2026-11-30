'use client';

import { useState, useRef, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Settings, Check, Activity, Square, Minus } from 'lucide-react';
import { useSettings, WaveformStyle } from '@/lib/SettingsContext';
import { useI18n } from '@/lib/I18nContext';

export function SettingsMenu() {
  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const { waveformStyle, setWaveformStyle } = useSettings();
  const { dict } = useI18n();

  // Close when clicking outside
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [isOpen]);

  const styleOptions: { id: WaveformStyle; label: string; icon: React.ReactNode; description: string }[] = [
    {
      id: 'bars',
      label: 'Spectrum',
      icon: <Activity className="w-4 h-4" />,
      description: 'Classic segmented visualizer bars',
    },
    {
      id: 'solid',
      label: 'Solid',
      icon: <Square className="w-4 h-4" />,
      description: 'Filled continuous waveform block',
    },
    {
      id: 'line',
      label: 'Minimal Line',
      icon: <Minus className="w-4 h-4" />,
      description: 'Clean, elegant single stroke',
    },
  ];

  return (
    <div className="relative" ref={menuRef}>
      {/* Settings Trigger */}
      <motion.button
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.95 }}
        onClick={() => setIsOpen(!isOpen)}
        className={`w-9 h-9 flex items-center justify-center rounded-full border transition-all duration-300 shadow-[0_4px_10px_rgba(0,0,0,0.3)]
          ${isOpen 
            ? 'bg-studio-accent/20 border-studio-accent text-studio-accent shadow-[0_0_15px_rgba(6,182,212,0.4)]' 
            : 'bg-studio-deck-header border-studio-border text-studio-text-dim hover:text-studio-text hover:border-studio-text-dim/50'
          }`}
        title={dict.header.settings}
      >
        <Settings className={`w-4 h-4 ${isOpen ? 'animate-[spin_4s_linear_infinite]' : ''}`} />
      </motion.button>

      {/* Popover Menu */}
      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, y: 10, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 10, scale: 0.95 }}
            transition={{ type: 'spring', damping: 25, stiffness: 300 }}
            className="absolute bottom-full right-0 mb-3 w-64 p-1 
                       bg-studio-surface/95 backdrop-blur-xl border border-studio-border 
                       rounded-2xl shadow-2xl
                       z-50 overflow-hidden"
          >
            {/* Header */}
            <div className="px-4 py-3 border-b border-studio-border bg-studio-surface-2/50">
              <h3 className="text-xs font-bold text-studio-text tracking-widest uppercase">{dict.displaySettings.title}</h3>
            </div>

            {/* Content */}
            <div className="p-2 space-y-1">
              <p className="px-2 pt-2 pb-1 text-[10px] text-studio-text-dim font-medium uppercase tracking-wider">
                {dict.displaySettings.waveformStyle}
              </p>
              
              {styleOptions.map((option) => (
                <button
                  key={option.id}
                  onClick={() => {
                    setWaveformStyle(option.id);
                  }}
                  className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-all duration-200 group relative
                    ${waveformStyle === option.id 
                      ? 'bg-studio-accent/15 text-studio-text' 
                      : 'hover:bg-studio-surface-2 text-studio-text-dim hover:text-studio-text'
                    }`}
                >
                  {/* Selection Indicator Glow */}
                  {waveformStyle === option.id && (
                    <div className="absolute inset-0 rounded-xl shadow-[0_0_20px_rgba(6,182,212,0.1)_inset] pointer-events-none" />
                  )}

                  <div className={`p-1.5 rounded-lg transition-colors
                    ${waveformStyle === option.id ? 'bg-studio-accent/20 text-studio-accent' : 'bg-studio-surface-2 group-hover:bg-studio-border'}
                  `}>
                    {option.icon}
                  </div>
                  
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-semibold truncate">{option.label}</div>
                    <div className="text-[10px] text-studio-text-dim/80 truncate">{option.description}</div>
                  </div>

                  {waveformStyle === option.id && (
                    <Check className="w-4 h-4 text-studio-accent shrink-0" />
                  )}
                </button>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
