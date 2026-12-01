'use client';

import { useState, useEffect, useRef, useCallback } from 'react';
import { Play, Square, ChevronDown, ChevronRight, Trash2 } from 'lucide-react';
import { useI18n } from '../lib/I18nContext';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface TeaserInfo {
  status: string;
  message?: string;
  tracks?: { artist: string; title: string }[];
  duration?: number;
  filename?: string;
  id?: string;
}

interface TeaserHistoryItem {
  id: string;
  filename: string;
  duration: number;
  track_count: number;
  tracks: { artist: string; title: string }[];
  created_at: string;
}

interface TeaserPanelProps {
  hideHeader?: boolean;
}

export function TeaserPanel({ hideHeader }: TeaserPanelProps) {
  const { dict } = useI18n();
  const [collapsed, setCollapsed] = useState(false);

  const [generating, setGenerating] = useState(false);
  const [lastTeaser, setLastTeaser] = useState<TeaserInfo | null>(null);
  const [lastGeneratedAt, setLastGeneratedAt] = useState<string | null>(null);
  const [autoEnabled, setAutoEnabled] = useState(false);
  const [autoInterval, setAutoInterval] = useState<'10' | '30min' | '1h'>('10');
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [history, setHistory] = useState<TeaserHistoryItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);


  // Load history from PostgreSQL (and populate latest teaser if none selected)
  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    try {
      const token = localStorage.getItem('alom_access_token');
      const res = await fetch(`${API_BASE}/api/auto-dj/teasers`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.ok) {
        const data: TeaserHistoryItem[] = await res.json();
        setHistory(data);
        if (data.length > 0) {
          const latest = data[0];
          setLastTeaser((prev) =>
            prev ?? {
              id: latest.id,
              status: 'ok',
              message: `Teaser (${latest.track_count} tracks)`,
              tracks: latest.tracks || [],
              duration: latest.duration,
              filename: latest.filename,
            }
          );
          setLastGeneratedAt((prev) => prev ?? latest.created_at);
        }
      }
    } catch (err) {
      console.error('Error loading teaser history:', err);
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const handleGenerate = useCallback(async () => {
    if (generating) return;
    setGenerating(true);
    try {
      const token = localStorage.getItem('alom_access_token');
      const res = await fetch(`${API_BASE}/api/auto-dj/generate-teaser`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`
        }
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to generate teaser');
      }
      const data: TeaserInfo = await res.json();
      setLastTeaser(data);
      const now = new Date().toISOString();
      setLastGeneratedAt(now);
      console.log('Teaser generated:', data);
      setErrorMsg(null);
      // Refresh history
      loadHistory();
    } catch (err) {
      console.error('Error generating teaser:', err);
      setErrorMsg(err instanceof Error ? err.message : 'Connection error');
    } finally {
      setGenerating(false);
    }

  }, [generating, loadHistory]);
  const handlePreview = useCallback(async (teaserId: string) => {
    if (playingId === teaserId) {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      setPlayingId(null);
      return;
    }

    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }

    try {
      const token = localStorage.getItem('alom_access_token');
      const res = await fetch(`${API_BASE}/api/auto-dj/teasers/${teaserId}/audio`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (!res.ok) throw new Error('Failed to fetch audio');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        setPlayingId(null);
        URL.revokeObjectURL(url);
      };
      audio.play();
      setPlayingId(teaserId);
    } catch (err) {
      console.error('Preview error:', err);
    }
  }, [playingId]);
  const handleDelete = useCallback(async (teaserId: string) => {
    try {
      const token = localStorage.getItem('alom_access_token');
      const res = await fetch(`${API_BASE}/api/auto-dj/teasers/${teaserId}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (!res.ok && res.status !== 404) {
        throw new Error('Failed to delete');
      }
      // Refresh history
      loadHistory();
    } catch (err) {
      console.error('Error deleting teaser:', err);
    } finally {
      // Always clear local cache if it matches, to fix out-of-sync states (e.g. after a clean reinstall)
      if (lastTeaser?.id === teaserId) {
        setLastTeaser(null);
        setLastGeneratedAt(null);
      }
    }
  }, [loadHistory, lastTeaser]);

  // Cleanup audio on unmount
  useEffect(() => {
    return () => {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
    };
  }, []);

  const formatTimeAgo = (isoString: string): string => {
    const diff = Date.now() - new Date(isoString).getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return 'just now';
    if (mins < 60) return `${mins} mins ago`;
    const hours = Math.floor(mins / 60);
    return `${hours}h ago`;
  };

  const formatDuration = (seconds?: number): string => {
    if (!seconds || seconds <= 0) return '';
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${s.toString().padStart(2, '0')}`;
  };

  const trackNames = lastTeaser?.tracks
    ? lastTeaser.tracks.map(t => t.title).join(' + ')
    : '';

  return (
    <div className="flex flex-col h-full">
      {/* Header - only show when hideHeader is false */}
      {!hideHeader && (
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="w-full flex items-center justify-between px-2 py-2 bg-studio-surface/50 hover:bg-studio-surface transition-colors shrink-0"
        >
          <div className="flex items-center gap-1.5">
            <span className="text-xs font-semibold text-amber-400">🔥 Teaser</span>
            {lastTeaser && (
              <span className="text-[9px] px-1 py-0.5 rounded bg-amber-500/20 text-amber-400">
                {lastTeaser.tracks?.length || 0}
              </span>
            )}
          </div>
          {collapsed ? (
            <ChevronRight className="w-3.5 h-3.5 text-studio-text-dim" />
          ) : (
            <ChevronDown className="w-3.5 h-3.5 text-studio-text-dim" />
          )}
        </button>
      )}

      {/* Content - always visible when hideHeader is true, otherwise respect collapsed */}
      {(hideHeader || !collapsed) && (

        <div className="flex-1 overflow-y-auto px-2 py-2 space-y-2">
          {/* Generate Button */}
          <button
            onClick={handleGenerate}
            disabled={generating}
            className={`w-full text-[11px] font-bold px-3 py-2 rounded transition-all ${
              generating
                ? 'bg-amber-500/20 text-amber-400 cursor-wait'
                : 'bg-gradient-to-r from-amber-600 to-orange-600 hover:from-amber-500 hover:to-orange-500 text-white shadow-lg shadow-amber-600/20'
            }`}
          >
            {generating ? `⏳ ${dict.teaserPanel.generating}` : `🎯 ${dict.teaserPanel.generate}`}
          </button>

          {/* Error message (silent, no alert) */}
          {errorMsg && (
            <div className="text-[10px] text-red-400 bg-red-400/10 px-2 py-1.5 rounded text-center">
              {errorMsg}
            </div>
          )}

          {/* Auto-generate toggle */}

          <div className="flex items-center gap-2 text-[10px] text-studio-text-dim">
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                checked={autoEnabled}
                onChange={(e) => setAutoEnabled(e.target.checked)}
                className="sr-only peer"
              />
              <div className="w-7 h-4 bg-studio-surface-2 rounded-full peer peer-checked:bg-amber-500 peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-3 after:w-3 after:transition-all" />
            </label>
            <span>{dict.teaserPanel.auto}</span>
            <select
              value={autoInterval}
              onChange={(e) => setAutoInterval(e.target.value as typeof autoInterval)}
              className="bg-studio-bg border border-studio-border rounded text-[10px] px-1 py-0.5 text-studio-text"
            >
              <option value="10">{dict.teaserPanel.every10}</option>
              <option value="30min">{dict.teaserPanel.every30m}</option>
              <option value="1h">{dict.teaserPanel.every1h}</option>
            </select>
          </div>

          {/* Last teaser info */}
          {lastTeaser ? (
            <div className="p-2 rounded bg-studio-surface-2/50 space-y-1">
              <div className="flex items-center justify-between">
                <div className="text-[9px] text-studio-text-dim uppercase tracking-wider">📋 {dict.teaserPanel.latest}</div>
                {lastTeaser.id && (
                  <button
                    onClick={() => handleDelete(lastTeaser.id!)}
                    className="flex items-center gap-1 text-[9px] text-studio-text-dim hover:text-red-400 transition-colors"
                    title={dict.teaserPanel.deleteTitle}
                  >
                    <Trash2 className="w-3 h-3" />
                    <span>{dict.teaserPanel.delete}</span>
                  </button>
                )}
              </div>
              
              {/* Preview button */}
              <button
                onClick={() => lastTeaser.id && handlePreview(lastTeaser.id)}
                className="flex items-center gap-1.5 text-[11px] text-studio-text hover:text-amber-400 transition-colors w-full text-left"
                title={playingId === lastTeaser.id ? 'Stop' : 'Preview teaser'}
              >
                {playingId === lastTeaser.id ? (
                  <Square className="w-3 h-3 shrink-0" />
                ) : (
                  <Play className="w-3 h-3 shrink-0" />
                )}
                <span className="truncate">{trackNames || 'No tracks'}</span>
              </button>

              {/* Duration & track count */}
              <div className="flex items-center gap-2 text-[10px] text-studio-text-dim">
                {lastTeaser.duration && (
                  <span>{formatDuration(lastTeaser.duration)}</span>
                )}
                {lastTeaser.tracks && lastTeaser.tracks.length > 0 && (
                  <span>· {lastTeaser.tracks.length} tracks</span>
                )}
              </div>

              {/* Time ago */}
              {lastGeneratedAt && (
                <div className="text-[9px] text-studio-text-dim/60">
                  {formatTimeAgo(lastGeneratedAt)}
                </div>
              )}
            </div>

          ) : (
            <div className="text-center text-[10px] text-studio-text-dim py-4">
              No teasers yet.<br />
              <span className="text-amber-400">Press "Generate Teaser"</span>
            </div>
          )}

          {/* History section */}
          {history.length > 0 && (
            <div className="space-y-1">
              <div className="text-[9px] text-studio-text-dim uppercase tracking-wider px-1">
                📜 History ({history.length})
              </div>
              {loadingHistory ? (
                <div className="text-center text-[10px] text-studio-text-dim py-2">Loading...</div>
              ) : (
                <div className="divide-y divide-studio-border/20 max-h-[200px] overflow-y-auto">
                  {history.map((item) => (
                    <div key={item.id} className="flex items-center gap-1.5 px-1 py-1.5 hover:bg-studio-surface/30 rounded group">
                      <div className="flex-1 min-w-0">
                        <div className="text-[10px] text-studio-text truncate">
                          {item.tracks.map(t => t.title).join(' + ') || 'No tracks'}
                        </div>
                        <div className="flex items-center gap-1.5 text-[9px] text-studio-text-dim">
                          <span>{formatDuration(item.duration)}</span>
                          <span>· {item.track_count} tracks</span>
                          <span>· {formatTimeAgo(item.created_at)}</span>
                        </div>
                      </div>
                      <div className="flex items-center gap-1">
                        <button
                          onClick={() => handlePreview(item.id)}
                          className="shrink-0 w-5 h-5 flex items-center justify-center rounded text-studio-text-dim hover:text-amber-400 hover:bg-amber-400/10 transition-all"
                          title={playingId === item.id ? 'Stop teaser' : 'Play teaser'}
                        >
                          {playingId === item.id ? <Square className="w-3 h-3" /> : <Play className="w-3 h-3" />}
                        </button>
                        <button
                          onClick={() => handleDelete(item.id)}
                          className="shrink-0 w-5 h-5 flex items-center justify-center rounded text-studio-text-dim hover:text-red-400 hover:bg-red-400/10 transition-all"
                          title={dict.common.delete}
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>

                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
