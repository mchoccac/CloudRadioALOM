'use client';

import { useState, useRef, useCallback, useEffect } from 'react';
import { TrackStatus } from '@/lib/types';
import { WaveformDisplay } from './WaveformDisplay';
import { Play, Pause, Square, SkipBack, SkipForward } from 'lucide-react';
import { motion } from 'framer-motion';
import { MicrophoneButton } from './MicrophoneButton';
import { VuMeterDisplay } from './VuMeterDisplay';
import { VuMeterPopover } from './VuMeterPopover';
import type { WsMessage } from '@/lib/types';
import { useI18n } from '@/lib/I18nContext';
import { useAuth } from '@/lib/AuthContext';
import { useRadioTickStatus } from '@/lib/RadioStore';

interface Props {
  status: TrackStatus;
  onSeek: (position: number) => void;
  onPlay: () => void;
  onPause: () => void;
  onStop: () => void;
  onNext: () => void;
  onPrev: () => void;
  onResumeAudio?: () => void;
  send: (msg: WsMessage) => void;
}

function formatTime(seconds: number): string {
  if (seconds <= 0) return '00:00';
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
}

function formatRemaining(duration: number, position: number): string {
  const remaining = Math.max(0, duration - position);
  return `-${formatTime(remaining)}`;
}

export function NowPlaying({ status: propStatus, onSeek, onPlay, onPause, onStop, onNext, onPrev, onResumeAudio, send }: Props) {
  const tickStatus = useRadioTickStatus();
  const status = tickStatus.timestamp > 0 ? tickStatus : propStatus;
  const { dict } = useI18n();
  const { hasPermission, authenticated } = useAuth();
  const canControlPlayback = !authenticated || hasPermission('playback_control');
  const [hoverPosition, setHoverPosition] = useState<number | null>(null);
  const [isSeeking, setIsSeeking] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [dragPosition, setDragPosition] = useState<number | null>(null);
  const [mouseDownPos, setMouseDownPos] = useState<{ x: number; y: number } | null>(null);
  const [ripple, setRipple] = useState<{ x: number } | null>(null);
  const [peaks, setPeaks] = useState<number[]>([]);
  const [currentFilename, setCurrentFilename] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [isVuPopoverOpen, setIsVuPopoverOpen] = useState(false);
  const barRef = useRef<HTMLDivElement>(null);
  const thumbRef = useRef<HTMLDivElement>(null);

  const progress = status.duration > 0 ? (status.position / status.duration) * 100 : 0;
  const displayProgress = isDragging && dragPosition !== null
    ? (dragPosition / Math.max(1, status.duration)) * 100
    : progress;

  useEffect(() => {
    let filename = null;
    if (status.queue && status.queue.length > 0 && status.current_index >= 0 && status.current_index < status.queue.length) {
      filename = status.queue[status.current_index].filename;
    } else if (status.track_name) {
      filename = status.queue?.[0]?.filename || null;
    }

    if (filename && filename !== currentFilename) {
      setCurrentFilename(filename);
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
      fetch(`${apiBase}/api/waveform?filename=${encodeURIComponent(filename)}`)
        .then(res => res.json())
        .then(data => {
          if (data && data.peaks) setPeaks(data.peaks);
        })
        .catch(err => console.error('Failed to fetch waveform:', err));
    }
  }, [status.queue, status.current_index, status.track_name, currentFilename]);

  const getClickPosition = useCallback((clientX: number): number => {
    if (!barRef.current || status.duration <= 0) return 0;
    const rect = barRef.current.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    return ratio * status.duration;
  }, [status.duration]);

  const performSeek = useCallback(async (position: number) => {
    if (position <= 0) return;
    setIsSeeking(true);
    try {
      onSeek(position);
    } catch (err) {
      console.error('Seek error:', err);
    } finally {
      setIsSeeking(false);
    }
  }, [onSeek]);

  const handleMouseMove = useCallback((e: React.MouseEvent) => {
    const pos = getClickPosition(e.clientX);
    setHoverPosition(pos);
    if (isDragging) {
      setDragPosition(pos);
    }
  }, [getClickPosition, isDragging]);

  const handleMouseLeave = useCallback(() => {
    setHoverPosition(null);
    if (!isDragging) {
      setDragPosition(null);
      setMouseDownPos(null);
    }
  }, [isDragging]);

  const handleSeek = useCallback((e: React.MouseEvent) => {
    // Only handle click if it wasn't a drag (mouse didn't move)
    if (mouseDownPos) {
      const dx = Math.abs(e.clientX - mouseDownPos.x);
      const dy = Math.abs(e.clientY - mouseDownPos.y);
      if (dx > 3 || dy > 3) return; // Was a drag, skip
    }

    const position = getClickPosition(e.clientX);
    if (position <= 0) return;

    if (barRef.current) {
      const rect = barRef.current.getBoundingClientRect();
      const x = ((e.clientX - rect.left) / rect.width) * 100;
      setRipple({ x });
      setTimeout(() => setRipple(null), 600);
    }

    performSeek(position);
  }, [getClickPosition, performSeek, mouseDownPos]);

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    const position = getClickPosition(e.clientX);
    if (position <= 0) return;
    setMouseDownPos({ x: e.clientX, y: e.clientY });
    setIsDragging(true);
    setDragPosition(position);
  }, [getClickPosition]);

  useEffect(() => {
    if (!isDragging) return;

    const handleGlobalMouseMove = (e: MouseEvent) => {
      if (!barRef.current) return;
      const rect = barRef.current.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const pos = ratio * status.duration;
      setDragPosition(pos);
    };

    const handleGlobalMouseUp = (e: MouseEvent) => {
      if (!barRef.current) return;
      const rect = barRef.current.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const pos = ratio * status.duration;
      setIsDragging(false);
      setDragPosition(null);
      // Only seek if mouse actually moved (was a drag, not a click)
      if (mouseDownPos) {
        const dx = Math.abs(e.clientX - mouseDownPos.x);
        const dy = Math.abs(e.clientY - mouseDownPos.y);
        if (dx > 3 || dy > 3) {
          performSeek(pos);
        }
      }
      setMouseDownPos(null);
    };

    window.addEventListener('mousemove', handleGlobalMouseMove);
    window.addEventListener('mouseup', handleGlobalMouseUp);

    return () => {
      window.removeEventListener('mousemove', handleGlobalMouseMove);
      window.removeEventListener('mouseup', handleGlobalMouseUp);
    };
  }, [isDragging, status.duration, performSeek]);

  // VU meter bars - normalized from vu_level (-120dB to 0dB)
  const vuNormalized = status.vu_level <= -60 ? 0 : Math.min(1, Math.max(0, (status.vu_level + 60) / 60));

  const hoverTime = hoverPosition !== null ? hoverPosition : (isDragging && dragPosition !== null ? dragPosition : null);
  const hoverPct = hoverTime !== null ? (hoverTime / status.duration) * 100 : 0;

  // Transport action wrapper (snappy 150ms studio lockout)
  const wrapAction = (action: () => void) => {
    return () => {
      if (isProcessing) return;
      setIsProcessing(true);
      action();
      setTimeout(() => setIsProcessing(false), 150);
    };
  };

  const handlePlay = () => {
    if (onResumeAudio) onResumeAudio();
    onPlay();
  };

  const currentItem = status.queue?.[status.current_index];
  const introSec = currentItem?.intro_ms && currentItem.intro_ms > 0 ? currentItem.intro_ms / 1000 : 0;
  const introRemaining = status.is_playing && introSec > 0 && status.position < introSec
    ? Math.max(0, introSec - status.position)
    : 0;

  const remainingSec = Math.max(0, (status.duration || 0) - (status.position || 0));
  const endEtaStr = status.is_playing && remainingSec > 0
    ? new Date(Date.now() + remainingSec * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
    : null;

  return (
    <div data-tour="now-playing" data-testid="now-playing-deck" className="bg-studio-deck-bg border border-studio-border rounded-xl shadow-lg flex flex-col relative">
      <div className="bg-studio-deck-header border-b border-studio-border px-4 py-2 flex items-center justify-between gap-3 rounded-t-xl flex-wrap">
        <div className="flex items-center gap-2">
          <div className={`w-2 h-2 rounded-full ${status.is_playing ? 'bg-studio-danger animate-pulse' : 'bg-studio-text-dim/40'}`} />
          <span className="text-xs font-bold text-studio-text tracking-widest">{dict.nowPlaying.onAirDeck}</span>
          {introRemaining > 0 && (
            <span data-testid="intro-countdown-pill" className="ml-2 px-2 py-0.5 rounded bg-amber-500/20 border border-amber-500/50 text-amber-400 text-[11px] font-mono font-bold animate-pulse">
              INTRO {formatTime(introRemaining)}
            </span>
          )}
        </div>

        {status.next_track && (
          <div data-testid="next-track-banner" className="text-xs text-studio-text-dim truncate max-w-md flex items-center gap-1.5">
            <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-studio-surface-2 text-studio-accent font-semibold">NEXT</span>
            <span className="truncate text-studio-text font-medium">{status.next_track}</span>
          </div>
        )}

        {status.relay_mode !== 'NONE' && (
          <div className="flex items-center gap-2">
            {status.relay_status === 'ACTIVE' && (
              <motion.div
                initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                className="bg-emerald-500/20 border border-emerald-500/50 px-2 py-0.5 rounded text-[10px] font-bold text-emerald-400 flex items-center gap-1.5"
              >
                <motion.div animate={{ opacity: [1, 0.5, 1] }} transition={{ repeat: Infinity, duration: 1.5 }} className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                {dict.nowPlaying.networkRelayLive}
              </motion.div>
            )}
            {status.relay_status === 'RECONNECTING' && status.engine_state !== 'GLOBAL_FALLBACK' && (
              <motion.div
                initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                className="bg-yellow-500/20 border border-yellow-500/50 px-2 py-0.5 rounded text-[10px] font-bold text-yellow-400 flex items-center gap-1.5"
              >
                <div className="w-3 h-3 border-2 border-yellow-400 border-t-transparent rounded-full animate-spin" />
                {dict.nowPlaying.connecting}
              </motion.div>
            )}
          </div>
        )}
      </div>

      <div className="p-4 flex-1 flex flex-col justify-between gap-3">
        {/* Track info + time */}
        <div className="flex items-center justify-between gap-4">
          <div className="min-w-0 flex-1">
            <h2 className="text-2xl font-black text-studio-text truncate drop-shadow-sm">
              {status.track_name || dict.nowPlaying.noMediaLoaded}
            </h2>
            {status.artist && (
              <p className="text-sm font-medium text-studio-accent truncate mt-0.5">{status.artist}</p>
            )}
          </div>

          <div className="flex items-center gap-5 shrink-0 bg-studio-waveform-bg px-6 py-3 rounded-lg border border-studio-border shadow-inner relative">
            <div className="text-right">
              <div className="text-4xl font-mono font-bold text-studio-accent drop-shadow-[0_0_12px_rgba(6,182,212,0.6)] tracking-tight">
                {formatTime(status.position)}
              </div>
              <div className="text-sm text-studio-text-dim font-mono mt-0.5 text-right font-medium flex items-center justify-end gap-2">
                {endEtaStr && (
                  <span data-testid="track-end-eta" className="text-[11px] text-studio-text-dim/80">
                    → {endEtaStr}
                  </span>
                )}
                <span>{formatRemaining(status.duration, status.position)}</span>
              </div>
            </div>

            {/* VU Meter Container */}
            <div
              className="flex flex-col items-center gap-1 cursor-pointer hover:opacity-80 transition-opacity relative group"
              onClick={() => setIsVuPopoverOpen(true)}
            >
              <div className="px-1">
                <VuMeterDisplay
                  vuLevel={status.vu_level}
                  vuLeft={status.vu_left}
                  vuRight={status.vu_right}
                  clipDetected={status.clip_detected}
                  momentaryLufs={status.momentary_lufs}
                />
              </div>
              <div className="flex items-center gap-1 mt-2.5">
                <span className="text-[10px] font-mono text-studio-text-dim tracking-wider group-hover:text-studio-accent transition-colors uppercase">{dict.nowPlaying.vuMeter}</span>
              </div>
            </div>

            {/* Popover */}
            <VuMeterPopover isOpen={isVuPopoverOpen} onClose={() => setIsVuPopoverOpen(false)} />
          </div>
        </div>

        {/* Fallback Emergency Warning */}
        {status.engine_state === 'GLOBAL_FALLBACK' && status.relay_status === 'RECONNECTING' && (
          <motion.div
            initial={{ opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: 0 }}
            className="bg-orange-500/20 border border-orange-500/50 rounded-lg p-3 flex items-center justify-between"
          >
            <div className="flex items-center gap-3 text-orange-400 text-sm font-medium">
              <motion.div animate={{ scale: [1, 1.2, 1] }} transition={{ repeat: Infinity, duration: 1 }}>
                <span className="text-xl">⚠️</span>
              </motion.div>
              <span>{dict.nowPlaying.fallbackWarning}</span>
            </div>
            {/* Snippet para Forzar Reconexión manual */}
            {/* 
            <button 
              onClick={() => send({ action: 'custom', command: 'force_relay_reconnect' })}
              className="text-xs bg-orange-500/20 hover:bg-orange-500/40 text-orange-400 border border-orange-500/50 px-3 py-1.5 rounded transition-colors"
            >
              Forzar Reconexión
            </button> 
            */}
          </motion.div>
        )}

        {/* Failed Toast Warning (Internal Banner) */}
        {status.relay_status === 'FAILED' && status.relay_mode === 'EVENT' && (
          <motion.div
            initial={{ opacity: 0, scale: 0.95 }}
            animate={{ opacity: 1, scale: 1 }}
            className="bg-red-500/20 border border-red-500/50 rounded-lg p-3 flex items-center justify-between mb-2"
          >
            <div className="text-red-400 text-sm font-medium">
              ❌ {dict.nowPlaying.eventAbortedWarning}
            </div>
          </motion.div>
        )}

        {/* Waveform */}
        <div className="relative group" ref={barRef} onMouseMove={handleMouseMove} onMouseLeave={handleMouseLeave} onMouseDown={handleMouseDown} onClick={handleSeek}>
          {hoverTime !== null && (
            <div
              className="absolute -top-6 transform -translate-x-1/2 text-[10px] font-mono 
                         bg-studio-surface-2 text-studio-text px-1.5 py-0.5 rounded 
                         border border-studio-border whitespace-nowrap z-20
                         transition-opacity duration-100"
              style={{
                left: `${Math.max(2, Math.min(98, hoverPct))}%`,
              }}
            >
              {formatTime(hoverTime)}
              <span className="text-studio-text-dim ml-1">
                / {formatTime(status.duration)}
              </span>
            </div>
          )}

          <div className="relative h-14 bg-studio-surface-2 rounded-md overflow-hidden shadow-inner border border-studio-border">
            {/* Background */}
            <div className="absolute inset-0 bg-studio-waveform-bg/80" />

            {/* Waveform peaks */}
            <WaveformDisplay peaks={peaks} progressPct={displayProgress} />
          </div>

          {/* Hover line */}
          {hoverPosition !== null && !isDragging && (
            <div
              className="absolute top-0 bottom-0 w-0.5 bg-white/40 z-10 pointer-events-none shadow-[0_0_8px_rgba(255,255,255,0.6)]"
              style={{ left: `${hoverPct}%` }}
            />
          )}

          {/* Progress bar */}
          <div
            className="absolute left-0 bottom-0 top-auto h-1 rounded-full overflow-hidden group-hover:h-[6px] transition-all duration-300 ease-out z-10"
            style={{
              width: `${displayProgress}%`,
              background: 'linear-gradient(90deg, #10B981, #06B6D4)',
              boxShadow: '0 0 10px rgba(16, 185, 129, 0.4), 0 0 20px rgba(6, 182, 212, 0.4)',
              transform: 'translateY(0px)',
            }}
          >
            <div className="absolute inset-0 bg-gradient-to-r from-transparent via-white/40 to-transparent animate-shimmer" />
          </div>

          {/* Thumb */}
          <div
            ref={thumbRef}
            className={`absolute top-1/2 w-3 h-3 rounded-full z-20
                       bg-white border-2 border-cyan-400 shadow-[0_0_12px_rgba(6,182,212,0.8)]
                       transition-transform duration-150 ease-out
                       ${isDragging ? 'scale-150' : 'scale-0 group-hover:scale-125'}
                     `}
            style={{
              left: `calc(${displayProgress}% - 6px)`,
              transform: `translateY(2px) scale(${isDragging ? 1.5 : 1})`,
            }}
          >
            <div className="absolute inset-[3px] rounded-full bg-cyan-400" />
          </div>

          {/* Ripple effect */}
          {ripple && (
            <div
              className="absolute top-1/2 -translate-y-1/2 w-10 h-10 rounded-full 
                         bg-cyan-400/40 animate-ripple pointer-events-none"
              style={{
                left: `${ripple.x}%`,
                marginLeft: '-20px',
              }}
            />
          )}

          {/* Seeking overlay pulse */}
          {isSeeking && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
              <div className="w-4 h-4 border-2 border-cyan-400 border-t-transparent rounded-full animate-spin shadow-[0_0_10px_rgba(6,182,212,0.5)]" />
            </div>
          )}
        </div>

        {/* Time Labels */}
        <div className="flex justify-between text-[10px] text-studio-text-dim font-mono -mt-1">
          <span>{formatTime(status.position)}</span>
          <span>{formatTime(status.duration)}</span>
        </div>

        {/* Transport Controls + MIC */}
        <div className="flex items-center justify-center gap-3 pt-1">
          <div className="flex items-center gap-3">
            {/* Stop */}
            <motion.button
              whileHover={{ scale: 1.05 }}
              whileTap={{ scale: 0.9 }}
              onClick={wrapAction(onStop)}
              disabled={!canControlPlayback || isProcessing}
              className={`w-9 h-9 flex items-center justify-center rounded-full bg-studio-deck-header border border-studio-border
                         text-studio-danger shadow-sm
                         hover:bg-studio-danger/10 hover:border-studio-danger/50 hover:shadow-[0_0_15px_rgba(239,68,68,0.4)]
                         transition-colors ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
              title={dict.nowPlaying.stopTitle}
            >
              <Square className="w-4 h-4 fill-current" />
            </motion.button>

            {/* Previous */}
            <motion.button
              whileHover={{ scale: 1.05 }}
              whileTap={{ scale: 0.9 }}
              onClick={wrapAction(onPrev)}
              disabled={!canControlPlayback || isProcessing}
              className={`w-9 h-9 flex items-center justify-center rounded-full bg-studio-deck-header border border-studio-border
                         text-studio-text-dim shadow-sm
                         hover:text-studio-text hover:border-studio-text-dim/50
                         transition-colors ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
              title={dict.nowPlaying.prevTitle}
            >
              <SkipBack className="w-4 h-4 fill-current" />
            </motion.button>

            {/* Play/Pause */}
            <motion.div whileHover={{ scale: 1.05 }} whileTap={{ scale: 0.95 }}>
              <button
                onClick={wrapAction(status.is_playing ? onPause : handlePlay)}
                disabled={!canControlPlayback || isProcessing}
                className={`relative w-12 h-12 flex items-center justify-center rounded-full shadow-md
                            transition-all duration-300 ${status.is_playing
                    ? 'bg-gradient-to-br from-studio-warning/20 to-studio-deck-header text-studio-warning border-2 border-studio-warning shadow-[0_0_25px_rgba(245,158,11,0.5)]'
                    : 'bg-gradient-to-br from-studio-accent/20 to-studio-deck-header text-studio-accent border-2 border-studio-accent shadow-[0_0_25px_rgba(6,182,212,0.5)]'
                  } ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
                title={status.is_playing ? dict.nowPlaying.pauseTitle : dict.nowPlaying.playTitle}
              >
                {status.is_playing ? (
                  <Pause className="w-5 h-5 fill-current" />
                ) : (
                  <Play className="w-5 h-5 fill-current ml-0.5" />
                )}
              </button>
            </motion.div>

            {/* Next */}
            <motion.button
              whileHover={{ scale: 1.05 }}
              whileTap={{ scale: 0.9 }}
              onClick={wrapAction(onNext)}
              disabled={!canControlPlayback || isProcessing}
              className={`w-9 h-9 flex items-center justify-center rounded-full bg-studio-deck-header border border-studio-border
                         text-studio-accent shadow-sm
                         hover:bg-studio-accent/10 hover:border-studio-accent/50 hover:shadow-[0_0_15px_rgba(6,182,212,0.4)]
                         transition-colors ${!canControlPlayback || isProcessing ? 'opacity-40 cursor-not-allowed' : ''}`}
              title={dict.nowPlaying.nextTitle}
            >
              <SkipForward className="w-4 h-4 fill-current" />
            </motion.button>
          </div>

          {/* MIC Button */}
          <MicrophoneButton send={send} />
        </div>

      </div>
    </div>
  );
}
