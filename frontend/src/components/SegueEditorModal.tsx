'use client';

import { useState, useEffect, useRef, useCallback } from 'react';
import { SlidersHorizontal, Headphones, Square, Save, X, Mic } from 'lucide-react';
import { useI18n } from '../lib/I18nContext';
import { useSettings } from '../lib/SettingsContext';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface Props {
  queueIndex: number;
  onClose: () => void;
  onSaved?: () => void;
}

interface SegueWaveforms {
  prev_peaks: number[];
  prev_duration_sec: number;
  vt_peaks: number[];
  vt_duration_sec: number;
  curr_peaks: number[];
  curr_duration_sec: number;
}

function drawWaveformBars(
  ctx: CanvasRenderingContext2D,
  peaks: number[],
  x: number,
  y: number,
  w: number,
  h: number,
  color: string
) {
  if (!peaks || peaks.length === 0 || w <= 2) return;
  const midY = y + h / 2;
  const maxAmp = (h - 14) / 2;
  const step = w / peaks.length;
  const barW = Math.max(1, step - 1);
  ctx.fillStyle = color;
  for (let i = 0; i < peaks.length; i++) {
    const amp = Math.max(2, peaks[i] * maxAmp);
    const bx = x + i * step;
    ctx.fillRect(bx, midY - amp, barW, amp * 2);
  }
}

export function SegueEditorModal({ queueIndex, onClose, onSaved }: Props) {
  const { dict, t } = useI18n();
  const { pflAudioDeviceId } = useSettings();
  const [offsetMs, setOffsetMs] = useState(0);
  const [duckLevel, setDuckLevel] = useState(0.2);
  const [fadeInMs, setFadeInMs] = useState(300);
  const [fadeOutMs, setFadeOutMs] = useState(300);
  const [overlapMs, setOverlapMs] = useState(2500);
  const [vtId, setVtId] = useState<string | null>(null);
  const [prevTitle, setPrevTitle] = useState('Outgoing Track');
  const [nextTitle, setNextTitle] = useState('Incoming Track');
  const [waveforms, setWaveforms] = useState<SegueWaveforms>({
    prev_peaks: [],
    prev_duration_sec: 12,
    vt_peaks: [],
    vt_duration_sec: 0,
    curr_peaks: [],
    curr_duration_sec: 12,
  });
  const [saving, setSaving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [draggingRow, setDraggingRow] = useState<'vt' | 'incoming' | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const previewAudioRef = useRef<HTMLAudioElement | null>(null);
  const previewUrlRef = useRef<string | null>(null);
  const dragStateRef = useRef<{
    row: 'vt' | 'incoming';
    startX: number;
    startVal: number;
  } | null>(null);

  const stopPreview = useCallback(() => {
    if (previewAudioRef.current) {
      previewAudioRef.current.pause();
      previewAudioRef.current = null;
    }
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setPreviewing(false);
  }, []);

  useEffect(() => {
    return () => {
      stopPreview();
    };
  }, [stopPreview]);

  useEffect(() => {
    fetch(`${API_BASE}/api/voicetrack/segue/${queueIndex}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d) return;
        const s = d.segue || {};
        setOffsetMs(s.offset_ms ?? 0);
        setDuckLevel(s.duck_level ?? 0.2);
        setFadeInMs(s.fade_in_ms ?? 300);
        setFadeOutMs(s.fade_out_ms ?? 300);
        setOverlapMs(s.overlap_ms ?? 2500);
        setVtId(s.vt_id ?? null);
        if (d.prev_track?.title) setPrevTitle(d.prev_track.title);
        if (d.current_track?.title) setNextTitle(d.current_track.title);
      })
      .catch(() => {});

    fetch(`${API_BASE}/api/voicetrack/segue/${queueIndex}/waveforms`)
      .then((r) => (r.ok ? r.json() : null))
      .then((w) => {
        if (w) setWaveforms(w);
      })
      .catch(() => {});
  }, [queueIndex]);

  // Render 3-track synchronized segue timeline with real waveforms
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    ctx.fillStyle = '#0B0F17';
    ctx.fillRect(0, 0, w, h);

    const rowH = h / 3;
    const totalSec = 24.0;
    const pxPerSec = (w - 20) / totalSec;
    const prevDur = waveforms.prev_duration_sec > 0 ? waveforms.prev_duration_sec : 10;
    const currDur = waveforms.curr_duration_sec > 0 ? waveforms.curr_duration_sec : 10;
    const overlapSec = overlapMs / 1000.0;

    // Row dividers
    ctx.strokeStyle = 'rgba(255,255,255,0.06)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, rowH);
    ctx.lineTo(w, rowH);
    ctx.moveTo(0, rowH * 2);
    ctx.lineTo(w, rowH * 2);
    ctx.stroke();

    // Track 1: Outgoing tail
    const prevX = 10;
    const prevW = Math.min(w * 0.55, prevDur * pxPerSec);
    ctx.fillStyle = 'rgba(6, 182, 212, 0.14)';
    ctx.fillRect(prevX, 6, prevW, rowH - 12);
    drawWaveformBars(ctx, waveforms.prev_peaks, prevX, 6, prevW, rowH - 12, 'rgba(34, 211, 238, 0.55)');

    // Fade-out indicator on Track 1
    const foW = Math.min(prevW, (fadeOutMs / 1000.0) * pxPerSec);
    if (foW > 2) {
      ctx.strokeStyle = '#22D3EE';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(prevX + prevW - foW, 10);
      ctx.lineTo(prevX + prevW, rowH - 8);
      ctx.stroke();
    }
    ctx.fillStyle = '#A5F3FC';
    ctx.font = '11px sans-serif';
    ctx.fillText(`1. ${prevTitle}`, prevX + 6, 20);

    // Track 3: Incoming head shifted by overlapMs
    const currX = Math.max(10, prevX + prevW - overlapSec * pxPerSec);
    const currW = Math.min(w - currX - 10, currDur * pxPerSec);
    ctx.fillStyle = 'rgba(16, 185, 129, 0.14)';
    ctx.fillRect(currX, rowH * 2 + 6, currW, rowH - 12);
    drawWaveformBars(ctx, waveforms.curr_peaks, currX, rowH * 2 + 6, currW, rowH - 12, 'rgba(52, 211, 153, 0.55)');

    // Fade-in indicator on Track 3
    const fiW = Math.min(currW, (fadeInMs / 1000.0) * pxPerSec);
    if (fiW > 2) {
      ctx.strokeStyle = '#34D399';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(currX, rowH * 2 + rowH - 8);
      ctx.lineTo(currX + fiW, rowH * 2 + 10);
      ctx.stroke();
    }
    ctx.fillStyle = '#A7F3D0';
    ctx.fillText(`3. ${nextTitle} (Overlap ${overlapSec.toFixed(1)}s)`, currX + 6, rowH * 2 + 20);

    // Vertical crossfade guide line
    ctx.strokeStyle = 'rgba(255,255,255,0.18)';
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(currX, 4);
    ctx.lineTo(currX, h - 4);
    ctx.stroke();
    ctx.setLineDash([]);

    // Track 2: Voice Track + Ducking Envelope (or empty hint)
    if (vtId) {
      const vtDur = waveforms.vt_duration_sec > 0 ? waveforms.vt_duration_sec : 4.5;
      const vtW = Math.max(70, Math.min(w * 0.55, vtDur * pxPerSec));
      const vtCenter = currX;
      const vtX = Math.max(10, Math.min(w - vtW - 10, vtCenter - vtW / 2 + (offsetMs / 1000.0) * pxPerSec));

      ctx.fillStyle = 'rgba(99, 102, 241, 0.22)';
      ctx.fillRect(vtX, rowH + 6, vtW, rowH - 12);
      drawWaveformBars(ctx, waveforms.vt_peaks, vtX, rowH + 6, vtW, rowH - 12, 'rgba(165, 180, 252, 0.7)');

      ctx.strokeStyle = '#F59E0B';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(10, rowH + 12);
      ctx.lineTo(vtX, rowH + 12);
      ctx.lineTo(vtX + 10, rowH + rowH - 12 - (1 - duckLevel) * 16);
      ctx.lineTo(vtX + vtW - 10, rowH + rowH - 12 - (1 - duckLevel) * 16);
      ctx.lineTo(vtX + vtW, rowH + 12);
      ctx.lineTo(w - 10, rowH + 12);
      ctx.stroke();

      ctx.fillStyle = '#C7D2FE';
      ctx.fillText(`2. Voice Track (${offsetMs >= 0 ? '+' : ''}${(offsetMs / 1000).toFixed(1)}s • Duck ${Math.round(duckLevel * 100)}%)`, vtX + 6, rowH + 20);
    } else {
      ctx.fillStyle = 'rgba(255,255,255,0.03)';
      ctx.fillRect(10, rowH + 6, w - 20, rowH - 12);
      ctx.fillStyle = 'rgba(148,163,184,0.65)';
      ctx.font = '11px sans-serif';
      ctx.fillText(
        `2. ${dict.segue.noVoiceTrack || 'No Voice Track attached — drag Track 3 below to adjust crossfade'}`,
        18,
        rowH + rowH / 2 + 4
      );
    }
  }, [offsetMs, duckLevel, fadeInMs, fadeOutMs, overlapMs, vtId, prevTitle, nextTitle, waveforms, dict.segue.noVoiceTrack]);

  // Direct mouse drag on canvas rows (Row 2 = VT Offset, Row 3 = Incoming Overlap)
  const handleCanvasMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const relY = e.clientY - rect.top;
    const rowIdx = Math.floor((relY / rect.height) * 3);

    if (rowIdx === 1 && vtId) {
      setDraggingRow('vt');
      dragStateRef.current = { row: 'vt', startX: e.clientX, startVal: offsetMs };
    } else if (rowIdx === 2) {
      setDraggingRow('incoming');
      dragStateRef.current = { row: 'incoming', startX: e.clientX, startVal: overlapMs };
    }
  };

  useEffect(() => {
    if (!draggingRow) return;
    const handleMove = (e: MouseEvent) => {
      const ds = dragStateRef.current;
      const canvas = canvasRef.current;
      if (!ds || !canvas) return;
      const rect = canvas.getBoundingClientRect();
      const pxPerSec = (rect.width - 20) / 24.0;
      const deltaMs = Math.round(((e.clientX - ds.startX) / pxPerSec) * 1000);

      if (ds.row === 'vt') {
        const nextOffset = Math.max(-5000, Math.min(5000, Math.round((ds.startVal + deltaMs) / 50) * 50));
        setOffsetMs(nextOffset);
      } else {
        // Dragging Track 3 left increases overlap, dragging right decreases overlap
        const nextOverlap = Math.max(0, Math.min(10000, Math.round((ds.startVal - deltaMs) / 50) * 50));
        setOverlapMs(nextOverlap);
      }
    };
    const handleUp = () => {
      setDraggingRow(null);
      dragStateRef.current = null;
    };
    window.addEventListener('mousemove', handleMove);
    window.addEventListener('mouseup', handleUp);
    return () => {
      window.removeEventListener('mousemove', handleMove);
      window.removeEventListener('mouseup', handleUp);
    };
  }, [draggingRow]);

  const handlePreviewMix = async () => {
    if (previewing) {
      stopPreview();
      return;
    }
    setMsg(null);
    setPreviewing(true);
    try {
      const res = await fetch(`${API_BASE}/api/voicetrack/segue/preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          queue_index: queueIndex,
          vt_id: vtId,
          offset_ms: offsetMs,
          duck_level: duckLevel,
          fade_in_ms: fadeInMs,
          fade_out_ms: fadeOutMs,
          overlap_ms: overlapMs,
        }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      previewUrlRef.current = url;
      const audio = new Audio(url);
      previewAudioRef.current = audio;

      if (
        pflAudioDeviceId &&
        pflAudioDeviceId !== 'default' &&
        typeof (audio as any).setSinkId === 'function'
      ) {
        await (audio as any).setSinkId(pflAudioDeviceId).catch(() => {});
      }

      audio.onended = () => stopPreview();
      audio.onerror = () => {
        stopPreview();
        setMsg('Error playing segue preview');
      };
      await audio.play();
    } catch (err: any) {
      stopPreview();
      setMsg(`Preview error: ${err?.message || 'Failed to render mix'}`);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/voicetrack/segue`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          queue_index: queueIndex,
          vt_id: vtId,
          offset_ms: offsetMs,
          duck_level: duckLevel,
          fade_in_ms: fadeInMs,
          fade_out_ms: fadeOutMs,
          overlap_ms: overlapMs,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setMsg(dict.segue.savedMsg);
      onSaved?.();
      setTimeout(() => {
        stopPreview();
        onClose();
      }, 1500);
    } catch (err: any) {
      setMsg(`Error: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/70 p-4">
      <div className="bg-studio-surface border border-studio-border rounded-lg shadow-2xl w-full max-w-2xl p-5 space-y-4 text-xs">
        <div className="flex items-center justify-between border-b border-studio-border pb-3">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="w-4 h-4 text-studio-accent" />
            <h3 className="text-sm font-bold text-studio-text">{dict.segue.title}</h3>
          </div>
          <button
            type="button"
            onClick={() => {
              stopPreview();
              onClose();
            }}
            className="text-studio-text-dim hover:text-studio-text"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-1.5">
          <canvas
            ref={canvasRef}
            width={640}
            height={180}
            onMouseDown={handleCanvasMouseDown}
            className={`w-full rounded border border-studio-border bg-[#0B0F17] select-none ${
              draggingRow ? 'cursor-grabbing' : 'cursor-grab'
            }`}
          />
          <p className="text-[11px] text-studio-text-dim flex items-center gap-1.5">
            {vtId && <Mic className="w-3 h-3 text-indigo-400" />}
            <span>
              {dict.segue.dragHint ||
                'Drag Track 2 (Voice Track) or Track 3 (Incoming crossfade) directly on the waveform timeline.'}
            </span>
          </p>
        </div>

        {msg && (
          <div className="px-3 py-2 rounded bg-studio-accent/20 text-studio-accent border border-studio-accent/30">
            {msg}
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <label className="space-y-1 col-span-2">
            <span className="text-studio-text-dim">
              {t(dict.segue.overlap || 'Crossfade Overlap ({s}s)', {
                s: (overlapMs / 1000).toFixed(1),
              })}
            </span>
            <input
              type="range"
              min={0}
              max={10000}
              step={100}
              value={overlapMs}
              onChange={(e) => setOverlapMs(parseInt(e.target.value, 10))}
              className="w-full accent-emerald-500"
            />
          </label>

          {vtId && (
            <>
              <label className="space-y-1">
                <span className="text-studio-text-dim">{t(dict.segue.vtOffset, { ms: offsetMs })}</span>
                <input
                  type="range"
                  min={-5000}
                  max={5000}
                  step={100}
                  value={offsetMs}
                  onChange={(e) => setOffsetMs(parseInt(e.target.value, 10))}
                  className="w-full accent-indigo-500"
                />
              </label>
              <label className="space-y-1">
                <span className="text-studio-text-dim">
                  {t(dict.segue.musicDucking, { pct: Math.round(duckLevel * 100) })}
                </span>
                <input
                  type="range"
                  min={0.05}
                  max={0.8}
                  step={0.05}
                  value={duckLevel}
                  onChange={(e) => setDuckLevel(parseFloat(e.target.value))}
                  className="w-full accent-amber-500"
                />
              </label>
            </>
          )}

          <label className="space-y-1">
            <span className="text-studio-text-dim">{t(dict.segue.fadeOut, { ms: fadeOutMs })}</span>
            <input
              type="range"
              min={0}
              max={3000}
              step={50}
              value={fadeOutMs}
              onChange={(e) => setFadeOutMs(parseInt(e.target.value, 10))}
              className="w-full"
            />
          </label>
          <label className="space-y-1">
            <span className="text-studio-text-dim">{t(dict.segue.fadeIn, { ms: fadeInMs })}</span>
            <input
              type="range"
              min={0}
              max={3000}
              step={50}
              value={fadeInMs}
              onChange={(e) => setFadeInMs(parseInt(e.target.value, 10))}
              className="w-full"
            />
          </label>
        </div>

        <div className="flex justify-between pt-2">
          <button
            type="button"
            onClick={handlePreviewMix}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 hover:bg-indigo-500/30"
          >
            {previewing ? (
              <>
                <Square className="w-3.5 h-3.5" />
                <span>{dict.segue.previewing}</span>
              </>
            ) : (
              <>
                <Headphones className="w-3.5 h-3.5" />
                <span>{dict.segue.previewMix}</span>
              </>
            )}
          </button>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => {
                stopPreview();
                onClose();
              }}
              className="px-3 py-1.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-text"
            >
              {dict.common.cancel}
            </button>
            <button
              type="button"
              onClick={handleSave}
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded bg-studio-accent text-white font-semibold hover:bg-studio-accent/80 disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{saving ? dict.segue.saving : dict.segue.saveSegue}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
