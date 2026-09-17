'use client';

import { useState } from 'react';
import { Play, Pause, Square, SkipBack, SkipForward } from 'lucide-react';
import { motion } from 'framer-motion';

interface Props {
  isPlaying: boolean;
  isPaused: boolean;
  onPlay: () => void;
  onPause: () => void;
  onStop: () => void;
  onNext: () => void;
  onPrev: () => void;
  onResumeAudio?: () => void;
}

export function TransportControls({
  isPlaying,
  isPaused,
  onPlay,
  onPause,
  onStop,
  onNext,
  onPrev,
  onResumeAudio,
}: Props) {
  const [isProcessing, setIsProcessing] = useState(false);

  const wrapAction = (action: () => void) => {
    return () => {
      if (isProcessing) return;
      setIsProcessing(true);
      action();
      setTimeout(() => setIsProcessing(false), 800);
    };
  };

  const handlePlay = () => {
    // Resume AudioContext on user gesture (required by browser autoplay policy)
    if (onResumeAudio) {
      onResumeAudio();
    }
    onPlay();
  };

  return (
    <div className="flex items-center justify-center gap-6">
      {/* Stop Button */}
      <motion.button
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.9 }}
        onClick={wrapAction(onStop)}
        disabled={isProcessing}
        className={`w-12 h-12 flex items-center justify-center rounded-full bg-[#1A1D24] border border-[#2D323E]
                   text-studio-danger shadow-[0_4px_10px_rgba(0,0,0,0.3)]
                   hover:bg-studio-danger/10 hover:border-studio-danger/50 hover:shadow-[0_0_15px_rgba(239,68,68,0.4)]
                   transition-colors ${isProcessing ? 'opacity-50 cursor-not-allowed' : ''}`}
        title="Stop (Fade Out 2s)"
      >
        <Square className="w-5 h-5 fill-current" />
      </motion.button>

      {/* Previous Button */}
      <motion.button
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.9 }}
        onClick={wrapAction(onPrev)}
        disabled={isProcessing}
        className={`w-12 h-12 flex items-center justify-center rounded-full bg-[#1A1D24] border border-[#2D323E]
                   text-studio-text-dim shadow-[0_4px_10px_rgba(0,0,0,0.3)]
                   hover:text-white hover:border-studio-text-dim/50
                   transition-colors ${isProcessing ? 'opacity-50 cursor-not-allowed' : ''}`}
        title="Previous Track"
      >
        <SkipBack className="w-5 h-5 fill-current" />
      </motion.button>

      {/* Play/Pause Button */}
      <motion.div
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.95 }}
      >
        <button
          onClick={wrapAction(isPlaying ? onPause : handlePlay)}
          disabled={isProcessing}
          className={`relative w-20 h-20 flex items-center justify-center rounded-full shadow-[0_8px_20px_rgba(0,0,0,0.4)]
                      transition-all duration-300 ${
            isPlaying
              ? 'bg-gradient-to-br from-studio-warning/20 to-[#1A1D24] text-studio-warning border-2 border-studio-warning shadow-[0_0_25px_rgba(245,158,11,0.5)]'
              : 'bg-gradient-to-br from-studio-accent/20 to-[#1A1D24] text-studio-accent border-2 border-studio-accent shadow-[0_0_25px_rgba(6,182,212,0.5)]'
          } ${isProcessing ? 'opacity-50 cursor-not-allowed' : ''}`}
          title={isPlaying ? 'Pause' : 'Play'}
        >
          {isPlaying ? (
            <Pause className="w-8 h-8 fill-current" />
          ) : (
            <Play className="w-9 h-9 fill-current ml-1" /> // ml-1 to visually center the play triangle
          )}
        </button>
      </motion.div>

      {/* Next Button */}
      <motion.button
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.9 }}
        onClick={wrapAction(onNext)}
        disabled={isProcessing}
        className={`w-14 h-14 flex items-center justify-center rounded-full bg-[#1A1D24] border border-[#2D323E]
                   text-studio-accent shadow-[0_4px_10px_rgba(0,0,0,0.3)]
                   hover:bg-studio-accent/10 hover:border-studio-accent/50 hover:shadow-[0_0_15px_rgba(6,182,212,0.4)]
                   transition-colors ${isProcessing ? 'opacity-50 cursor-not-allowed' : ''}`}
        title="Next (Fade out & Crossfade)"
      >
        <SkipForward className="w-6 h-6 fill-current" />
      </motion.button>
    </div>
  );
}
