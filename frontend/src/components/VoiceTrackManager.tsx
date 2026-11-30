'use client';

import { useState, useEffect, useRef } from 'react';
import { ChevronDown, ChevronRight, Play, Square, Trash2, Edit3, X, Check, Volume2 } from 'lucide-react';
import { useConfirmDialog } from './ConfirmDialog';
import { useToast } from '../lib/ToastContext';
import { useI18n } from '../lib/I18nContext';

interface VoiceTrack {
  id: string;
  filename: string;
  duration: number;
  intro_overlap: number;
  outro_overlap: number;
  created_at: string;
  assigned_artist?: string;
  assigned_title?: string;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${s.toString().padStart(2, '0')}`;
}

function formatDate(dateStr: string): string {
  try {
    const d = new Date(dateStr);
    return d.toLocaleDateString('es-MX', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  } catch {
    return dateStr;
  }
}

interface VoiceTrackManagerProps {
  queue?: any[];
  hideHeader?: boolean;
}

export function VoiceTrackManager({ queue = [], hideHeader }: VoiceTrackManagerProps) {
  const { toast } = useToast();
  const { dict, t } = useI18n();

  const [collapsed, setCollapsed] = useState(false);
  const [tracks, setTracks] = useState<VoiceTrack[]>([]);
  const [loading, setLoading] = useState(true);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editIntro, setEditIntro] = useState(0);
  const [editOutro, setEditOutro] = useState(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const { confirm, DialogComponent } = useConfirmDialog();

  const loadTracks = async () => {
    try {
      const token = localStorage.getItem('alom_access_token');
      const res = await fetch(`${API_BASE}/api/voicetrack/`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      // Only show voice tracks that are assigned to a song in the queue
      setTracks(data.filter((t: VoiceTrack) => t.assigned_artist && t.assigned_title));
    } catch (err) {
      console.error('[VoiceTrackManager] Failed to load tracks:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTracks();
  }, []);

  // Refresh list when a new voice track is saved
  useEffect(() => {
    const handleVTSaved = () => loadTracks();
    window.addEventListener('voice-track-saved', handleVTSaved);
    return () => window.removeEventListener('voice-track-saved', handleVTSaved);
  }, []);

  const handlePlay = (vt: VoiceTrack) => {
    // Stop current playback if any
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }

    if (playingId === vt.id) {
      setPlayingId(null);
      return;
    }

    const token = localStorage.getItem('alom_access_token');
    const audio = new Audio(`${API_BASE}/api/voicetrack/${vt.id}/audio`);
    audio.crossOrigin = 'anonymous';
    
    // Set auth header via fetch first to get the blob
    fetch(`${API_BASE}/api/voicetrack/${vt.id}/audio`, {
      headers: { 'Authorization': `Bearer ${token}` }
    })
    .then(res => {
      if (!res.ok) throw new Error('Failed to fetch audio');
      return res.blob();
    })
    .then(blob => {
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        setPlayingId(null);
        URL.revokeObjectURL(url);
      };
      audio.play();
      setPlayingId(vt.id);
    })
    .catch(err => {
      console.error('[VoiceTrackManager] Playback error:', err);
      setPlayingId(null);
    });
  };

  const handleStop = () => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    setPlayingId(null);
  };

  const handleDelete = async (vt: VoiceTrack) => {
    const confirmed = await confirm({
      title: dict.voiceTrackPanel.deleteTitle,
      message: t(dict.voiceTrackPanel.deleteConfirm, { duration: formatDuration(vt.duration) }),
      confirmLabel: dict.voiceTrackPanel.delete,
      cancelLabel: dict.voiceTrackPanel.cancel,
      variant: 'danger',
    });
    if (!confirmed) return;
    try {
      const token = localStorage.getItem('alom_access_token');
      const res = await fetch(`${API_BASE}/api/voicetrack/${vt.id}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setTracks(prev => prev.filter(t => t.id !== vt.id));
      toast({ type: 'success', message: dict.voiceTrackPanel.deletedToast });
    } catch (err) {
      console.error('[VoiceTrackManager] Delete error:', err);
    }
  };

  const startEditing = (vt: VoiceTrack) => {
    setEditingId(vt.id);
    setEditIntro(vt.intro_overlap);
    setEditOutro(vt.outro_overlap);
  };

  const cancelEditing = () => {
    setEditingId(null);
  };

  const saveEditing = async (vt: VoiceTrack) => {
    try {
      const token = localStorage.getItem('alom_access_token');
      const res = await fetch(`${API_BASE}/api/voicetrack/${vt.id}`, {
        method: 'PUT',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          intro_overlap: editIntro,
          outro_overlap: editOutro
        })
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const updated = await res.json();
      setTracks(prev => prev.map(t => t.id === vt.id ? { ...t, ...updated } : t));
      setEditingId(null);
    } catch (err) {
      console.error('[VoiceTrackManager] Update error:', err);
      toast({ type: 'error', message: dict.voiceTrackPanel.updateErrorToast });
    }
  };

  return (
    <>
      {DialogComponent}
      <div className="border-t border-studio-border shrink-0">
      {/* Header - only show when hideHeader is false */}
      {!hideHeader && (
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="w-full flex items-center justify-between px-3 py-2.5 bg-studio-surface/50 hover:bg-studio-surface transition-colors"
        >
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-indigo-400">🎤 Voice Tracks</span>
            {!loading && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-400">
                {tracks.length}
              </span>
            )}
          </div>
          {collapsed ? <ChevronRight className="w-4 h-4 text-studio-text-dim" /> : <ChevronDown className="w-4 h-4 text-studio-text-dim" />}
        </button>
      )}

      {/* Content - always visible when hideHeader is true, otherwise respect collapsed */}
      {(hideHeader || !collapsed) && (

        <div className="max-h-[180px] overflow-y-auto">
          {loading ? (
            <div className="text-center text-studio-text-dim text-xs py-4">{dict.voiceTrackPanel.loading}</div>
          ) : queue.length === 0 ? (
            <div className="text-center text-studio-text-dim text-xs py-4">
              {dict.voiceTrackPanel.queueEmpty}<br />
              <span className="text-indigo-400">{dict.voiceTrackPanel.queueEmptyHint}</span>
            </div>
          ) : tracks.length === 0 ? (
            <div className="text-center text-studio-text-dim text-xs py-4">
              {dict.voiceTrackPanel.noneAssigned}<br />
              <span className="text-indigo-400">{dict.voiceTrackPanel.noneAssignedHint} 🎤</span>
            </div>
          ) : (
            <div className="divide-y divide-studio-border/30">
              {tracks.map((vt) => (
                <div key={vt.id} className="px-3 py-2 hover:bg-studio-surface/30 transition-colors">
                  <div className="flex items-center gap-2">
                    {/* Play/Stop button */}
                    <button
                      onClick={() => playingId === vt.id ? handleStop() : handlePlay(vt)}
                      className="shrink-0 w-7 h-7 flex items-center justify-center rounded bg-studio-surface-2 hover:bg-studio-accent/20 text-studio-text-dim hover:text-studio-accent transition-colors"
                      title={playingId === vt.id ? 'Stop' : 'Preview'}
                    >
                      {playingId === vt.id ? (
                        <Square className="w-3.5 h-3.5" />
                      ) : (
                        <Play className="w-3.5 h-3.5 ml-0.5" />
                      )}
                    </button>

                    {/* Info */}
                    <div className="flex-1 min-w-0">
                      <div className="text-xs text-studio-text truncate">
                        {formatDuration(vt.duration)}
                      </div>
                      {vt.assigned_artist && vt.assigned_title ? (
                        <div className="text-[10px] text-indigo-400 truncate" title={`Asignado a: ${vt.assigned_title} - ${vt.assigned_artist}`}>
                          ← {vt.assigned_title} - {vt.assigned_artist}
                        </div>
                      ) : (
                        <div className="text-[10px] text-studio-text-dim">
                          {formatDate(vt.created_at)}
                        </div>
                      )}
                    </div>

                    {/* Edit button */}
                    <button
                      onClick={() => startEditing(vt)}
                      className="shrink-0 w-6 h-6 flex items-center justify-center rounded text-studio-text-dim hover:text-amber-400 hover:bg-amber-400/10 transition-colors"
                      title="Edit overlaps"
                    >
                      <Edit3 className="w-3 h-3" />
                    </button>

                    {/* Delete button */}
                    <button
                      onClick={() => handleDelete(vt)}
                      className="shrink-0 w-6 h-6 flex items-center justify-center rounded text-studio-text-dim hover:text-red-400 hover:bg-red-400/10 transition-colors"
                      title={dict.common.delete}
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>

                  {/* Edit overlaps inline */}
                  {editingId === vt.id && (
                    <div className="mt-2 ml-9 flex items-center gap-2">
                      <div className="flex-1 flex items-center gap-1">
                        <label className="text-[10px] text-studio-text-dim whitespace-nowrap">Intro:</label>
                        <input
                          type="number"
                          step="0.1"
                          min="0"
                          value={editIntro}
                          onChange={(e) => setEditIntro(parseFloat(e.target.value) || 0)}
                          className="w-16 bg-studio-bg border border-studio-border rounded px-1.5 py-0.5 text-[11px] text-studio-text text-center"
                        />
                      </div>
                      <div className="flex-1 flex items-center gap-1">
                        <label className="text-[10px] text-studio-text-dim whitespace-nowrap">Outro:</label>
                        <input
                          type="number"
                          step="0.1"
                          min="0"
                          value={editOutro}
                          onChange={(e) => setEditOutro(parseFloat(e.target.value) || 0)}
                          className="w-16 bg-studio-bg border border-studio-border rounded px-1.5 py-0.5 text-[11px] text-studio-text text-center"
                        />
                      </div>
                      <button
                        onClick={() => saveEditing(vt)}
                        className="shrink-0 w-6 h-6 flex items-center justify-center rounded text-green-400 hover:bg-green-400/10 transition-colors"
                        title={dict.common.save}
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        onClick={cancelEditing}
                        className="shrink-0 w-6 h-6 flex items-center justify-center rounded text-studio-text-dim hover:text-studio-text transition-colors"
                        title={dict.common.cancel}
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
    </>
  );
}
