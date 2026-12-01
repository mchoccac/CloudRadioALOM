'use client';

import { useState, useEffect, useRef } from 'react';
import { useI18n } from '../lib/I18nContext';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface Props {
  queueIndex: number;
  onClose: () => void;
  onSaved?: () => void;
}

export function SegueEditorModal({ queueIndex, onClose, onSaved }: Props) {
  const { dict, t } = useI18n();
  const [offsetMs, setOffsetMs] = useState(0);
  const [duckLevel, setDuckLevel] = useState(0.2);
  const [fadeInMs, setFadeInMs] = useState(300);
  const [fadeOutMs, setFadeOutMs] = useState(300);
  const [vtId, setVtId] = useState<string | null>(null);
  const [prevTitle, setPrevTitle] = useState('Outgoing Track (last 20s)');
  const [nextTitle, setNextTitle] = useState('Incoming Track (first 20s)');
  const [saving, setSaving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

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
        setVtId(s.vt_id ?? null);
        if (d.prev_track?.title) setPrevTitle(d.prev_track.title);
        if (d.current_track?.title) setNextTitle(d.current_track.title);
      })
      .catch(() => {});
  }, [queueIndex]);

  // Render 3-track synchronized segue timeline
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
    const midX = w / 2;
    const offsetPx = (offsetMs / 10000) * (w * 0.35);

    // Track 1: Outgoing (last 20s)
    ctx.fillStyle = 'rgba(6, 182, 212, 0.22)';
    ctx.fillRect(10, 8, midX + 30, rowH - 16);
    ctx.fillStyle = '#67E8F9';
    ctx.font = '11px sans-serif';
    ctx.fillText(`1. ${prevTitle}`, 16, 26);

    // Track 2: Voice Track + Ducking Envelope
    const vtWidth = 140;
    const vtX = Math.max(10, Math.min(w - vtWidth - 10, midX - vtWidth / 2 + offsetPx));
    ctx.fillStyle = 'rgba(99, 102, 241, 0.35)';
    ctx.fillRect(vtX, rowH + 8, vtWidth, rowH - 16);
    ctx.strokeStyle = '#F59E0B';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(10, rowH + 14);
    ctx.lineTo(vtX, rowH + 14);
    ctx.lineTo(vtX + 12, rowH + rowH - 14 - (1 - duckLevel) * 18);
    ctx.lineTo(vtX + vtWidth - 12, rowH + rowH - 14 - (1 - duckLevel) * 18);
    ctx.lineTo(vtX + vtWidth, rowH + 14);
    ctx.lineTo(w - 10, rowH + 14);
    ctx.stroke();
    ctx.fillStyle = '#C7D2FE';
    ctx.fillText(`2. Voice Track (Duck ${Math.round(duckLevel * 100)}%)`, vtX + 8, rowH + 26);

    // Track 3: Incoming (first 20s)
    ctx.fillStyle = 'rgba(16, 185, 129, 0.22)';
    ctx.fillRect(midX - 30, rowH * 2 + 8, w - midX + 20, rowH - 16);
    ctx.fillStyle = '#6EE7B7';
    ctx.fillText(`3. ${nextTitle}`, midX - 22, rowH * 2 + 26);
  }, [offsetMs, duckLevel, prevTitle, nextTitle]);

  const handlePreviewMix = async () => {
    try {
      setPreviewing(true);
      const qRes = await fetch(`${API_BASE}/api/queue`);
      if (qRes.ok) {
        const qData = await qRes.json();
        const item = (qData.queue || [])[queueIndex];
        if (item?.filename) {
          const pflUrl = `${API_BASE}/api/library/tracks/stream-by-path?filename=${encodeURIComponent(item.filename)}`;
          const audio = new Audio(pflUrl);
          audio.volume = Math.max(0.1, Math.min(1, duckLevel));
          audio.onended = () => setPreviewing(false);
          audio.onerror = () => setPreviewing(false);
          await audio.play().catch(() => {});
          setTimeout(() => {
            audio.pause();
            setPreviewing(false);
          }, 2000);
          return;
        }
      }
      setTimeout(() => setPreviewing(false), 1150);
    } catch {
      setPreviewing(false);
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
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setMsg(dict.segue.savedMsg);
      onSaved?.();
      setTimeout(() => onClose(), 2500);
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
          <h3 className="text-sm font-bold text-studio-text">🎛️ {dict.segue.title}</h3>
          <button onClick={onClose} className="text-studio-text-dim hover:text-studio-text">✕</button>
        </div>

        <canvas
          ref={canvasRef}
          width={600}
          height={165}
          className="w-full rounded border border-studio-border bg-[#0B0F17]"
        />

        {msg && (
          <div className="px-3 py-2 rounded bg-studio-accent/20 text-studio-accent border border-studio-accent/30">
            {msg}
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <label className="space-y-1">
            <span className="text-studio-text-dim">{t(dict.segue.vtOffset, { ms: offsetMs })}</span>
            <input
              type="range"
              min={-5000}
              max={5000}
              step={100}
              value={offsetMs}
              onChange={(e) => setOffsetMs(parseInt(e.target.value, 10))}
              className="w-full"
            />
          </label>
          <label className="space-y-1">
            <span className="text-studio-text-dim">{t(dict.segue.musicDucking, { pct: Math.round(duckLevel * 100) })}</span>
            <input
              type="range"
              min={0.05}
              max={0.8}
              step={0.05}
              value={duckLevel}
              onChange={(e) => setDuckLevel(parseFloat(e.target.value))}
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
        </div>

        <div className="flex justify-between pt-2">
          <button
            type="button"
            onClick={handlePreviewMix}
            disabled={previewing}
            className="px-3 py-1.5 rounded bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 hover:bg-indigo-500/30"
          >
            {previewing ? `🔊 ${dict.segue.previewing}` : `🎧 ${dict.segue.previewMix}`}
          </button>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-text"
            >
              {dict.common.cancel}
            </button>
            <button
              type="button"
              onClick={handleSave}
              disabled={saving}
              className="px-4 py-1.5 rounded bg-studio-accent text-white font-semibold hover:bg-studio-accent/80 disabled:opacity-50"
            >
              {saving ? dict.segue.saving : dict.segue.saveSegue}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
