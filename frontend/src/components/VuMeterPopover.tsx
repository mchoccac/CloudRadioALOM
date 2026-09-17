'use client';

import { useSettings, VuMeterStyle } from '@/lib/SettingsContext';
import { Activity, CircleDot, GitCommit, Settings2, Gauge } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

interface Props {
  isOpen: boolean;
  onClose: () => void;
}

export function VuMeterPopover({ isOpen, onClose }: Props) {
  const { vuMeterStyle, setVuMeterStyle } = useSettings();

  const options: { id: VuMeterStyle; label: string; icon: React.ReactNode; desc: string }[] = [
    { id: 'digital_led', label: 'Digital LED', icon: <Activity className="w-4 h-4" />, desc: 'Stacked classic bars' },
    { id: 'classic_analog', label: 'Classic Analog', icon: <Gauge className="w-4 h-4" />, desc: 'Retro needle dial' },
    { id: 'plasma_orb', label: 'Plasma Orb', icon: <CircleDot className="w-4 h-4" />, desc: 'Glowing reactive sphere' },
    { id: 'radial_spectrum', label: 'Radial Arc', icon: <Settings2 className="w-4 h-4" />, desc: 'Curved spectrum bars' },
    { id: 'vfd_segments', label: 'VFD Segments', icon: <GitCommit className="w-4 h-4" />, desc: 'Vintage fluorescent cyan' },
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
            className="absolute top-14 right-0 w-64 bg-[#11141B] border border-studio-border rounded-xl shadow-2xl z-50 overflow-hidden"
          >
            <div className="px-3 py-2 bg-[#1A1D24] border-b border-studio-border">
              <h4 className="text-xs font-bold text-white uppercase tracking-wider">VU Meter Presets</h4>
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
                      ? 'bg-studio-accent/20 text-white' 
                      : 'hover:bg-studio-surface-2 text-studio-text-dim hover:text-white'
                  }`}
                >
                  <div className={`p-1.5 rounded-md ${
                    vuMeterStyle === opt.id ? 'bg-studio-accent text-white shadow-[0_0_8px_rgba(6,182,212,0.6)]' : 'bg-[#1A1D24]'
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
