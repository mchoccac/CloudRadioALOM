'use client';

import { useState } from 'react';
import { Play, Pause, Square, SkipBack, SkipForward } from 'lucide-react';
import { motion } from 'framer-motion';
import { useI18n } from '../lib/I18nContext';
import { useAuth } from '../lib/AuthContext';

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
  const { dict } = useI18n();
  const { hasPermission, authenticated } = useAuth();
  const canControlPlayback = !authenticated || hasPermission('playback_control');
  const [isProcessing, setIsProcessing] = useState(false);

  const wrapAction = (action: () => void) => {
    return () => {
      if (!canControlPlayback || isProcessing) return;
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
        disabled={!canControlPlayback || isProcessing}
        className={`w-12 h-12 flex items-center justify-center rounded-full bg-studio-deck-header border border-studio-border
                   text-studio-danger shadow-sm
                   hover:bg-studio-danger/10 hover:border-studio-danger/50 hover:shadow-[0_0_15px_rgba(239,68,68,0.4)]
                   transition-colors ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
        title={dict.nowPlaying.stopTitle}
      >
        <Square className="w-5 h-5 fill-current" />
      </motion.button>

      {/* Previous Button */}
      <motion.button
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.9 }}
        onClick={wrapAction(onPrev)}
        disabled={!canControlPlayback || isProcessing}
        className={`w-12 h-12 flex items-center justify-center rounded-full bg-studio-deck-header border border-studio-border
                   text-studio-text-dim shadow-sm
                   hover:text-studio-text hover:border-studio-text-dim/50
                   transition-colors ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
        title={dict.nowPlaying.prevTitle}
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
          disabled={!canControlPlayback || isProcessing}
          className={`relative w-20 h-20 flex items-center justify-center rounded-full shadow-md
                      transition-all duration-300 ${
            isPlaying
              ? 'bg-gradient-to-br from-studio-warning/20 to-studio-deck-header text-studio-warning border-2 border-studio-warning shadow-[0_0_25px_rgba(245,158,11,0.5)]'
              : 'bg-gradient-to-br from-studio-accent/20 to-studio-deck-header text-studio-accent border-2 border-studio-accent shadow-[0_0_25px_rgba(6,182,212,0.5)]'
          } ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
          title={isPlaying ? dict.nowPlaying.pauseTitle : dict.nowPlaying.playTitle}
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
        disabled={!canControlPlayback || isProcessing}
        className={`w-14 h-14 flex items-center justify-center rounded-full bg-studio-deck-header border border-studio-border
                   text-studio-accent shadow-sm
                   hover:bg-studio-accent/10 hover:border-studio-accent/50 hover:shadow-[0_0_15px_rgba(6,182,212,0.4)]
                   transition-colors ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
        title={dict.nowPlaying.nextTitle}
      >
        <SkipForward className="w-6 h-6 fill-current" />
      </motion.button>
    </div>
  );
}
