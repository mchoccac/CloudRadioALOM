'use client';

import { useSettings, VuMeterStyle } from '@/lib/SettingsContext';
import { useI18n } from '@/lib/I18nContext';
import { Activity, CircleDot, GitCommit, Settings2, Gauge } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

interface Props {
  isOpen: boolean;
  onClose: () => void;
}

export function VuMeterPopover({ isOpen, onClose }: Props) {
  const { vuMeterStyle, setVuMeterStyle } = useSettings();
  const { dict } = useI18n();

  const options: { id: VuMeterStyle; label: string; icon: React.ReactNode; desc: string }[] = [
    { id: 'digital_led', label: dict.vuMeterPopover.digitalLed, icon: <Activity className="w-4 h-4" />, desc: dict.vuMeterPopover.digitalLedDesc },
    { id: 'classic_analog', label: dict.vuMeterPopover.classicAnalog, icon: <Gauge className="w-4 h-4" />, desc: dict.vuMeterPopover.classicAnalogDesc },
    { id: 'plasma_orb', label: dict.vuMeterPopover.plasmaOrb, icon: <CircleDot className="w-4 h-4" />, desc: dict.vuMeterPopover.plasmaOrbDesc },
    { id: 'radial_spectrum', label: dict.vuMeterPopover.radialArc, icon: <Settings2 className="w-4 h-4" />, desc: dict.vuMeterPopover.radialArcDesc },
    { id: 'vfd_segments', label: dict.vuMeterPopover.vfdSegments, icon: <GitCommit className="w-4 h-4" />, desc: dict.vuMeterPopover.vfdSegmentsDesc },
  ];

  return (
    <AnimatePresence>
      {isOpen && (
        <>
          <div className="fixed inset-0 z-40" onClick={onClose} />
          
          <motion.div
            initial={{ opacity: 0, y: -10, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -10, scale: 0.95 }}
            transition={{ duration: 0.15 }}
            className="absolute top-14 right-0 w-64 bg-studio-surface border border-studio-border rounded-xl shadow-2xl z-50 overflow-hidden"
          >
            <div className="px-3 py-2 bg-studio-deck-header border-b border-studio-border">
              <h4 className="text-xs font-bold text-studio-text uppercase tracking-wider">{dict.vuMeterPopover.title}</h4>
            </div>
            
            <div className="p-2 flex flex-col gap-1 max-h-[300px] overflow-y-auto custom-scrollbar">
              {options.map(opt => (
                <button
                  key={opt.id}
                  onClick={() => {
                    setVuMeterStyle(opt.id);
                    onClose();
                  }}
                  className={`w-full flex items-center gap-3 p-2 rounded-lg text-left transition-colors ${
                    vuMeterStyle === opt.id 
                      ? 'bg-studio-accent/20 text-studio-text' 
                      : 'hover:bg-studio-surface-2 text-studio-text-dim hover:text-studio-text'
                  }`}
                >
                  <div className={`p-1.5 rounded-md ${
                    vuMeterStyle === opt.id ? 'bg-studio-accent text-white shadow-[0_0_8px_rgba(6,182,212,0.6)]' : 'bg-studio-surface-2 text-studio-text'
                  }`}>
                    {opt.icon}
                  </div>
                  <div className="flex-1 leading-tight">
                    <div className={`text-xs font-bold ${vuMeterStyle === opt.id ? 'text-studio-accent' : ''}`}>
                      {opt.label}
                    </div>
                    <div className="text-[10px] opacity-70 mt-0.5">{opt.desc}</div>
                  </div>
                </button>
              ))}
            </div>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}
