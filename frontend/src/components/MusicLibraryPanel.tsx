'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { HookEditorPanel } from './HookEditorPanel';
import { SavePlaylistModal, TrackForPlaylist } from './SavePlaylistModal';
import { useI18n } from '@/lib/I18nContext';
import { useSettings } from '@/lib/SettingsContext';
import { useToast } from '@/lib/ToastContext';
import { Library, CopyCheck, BarChart3 } from 'lucide-react';

// ─── Types ──────────────────────────────────────────────────────────────

interface TrackTag {
  id: string;
  name: string;
}

interface MusicTrack {
  id: string;
  filepath: string;
  filename: string;
  file_extension: string;
  file_size: number;
  artist: string;
  title: string;
  album: string;
  year: string;
  genre: string;
  duration: number;
  rotation_tier?: string;
  bitrate: number;
  sample_rate: number;
  channels: number;
  bpm: number;
  rating: number;
  language: string;
  gender: string;
  playcount: number;
  tags: TrackTag[];
  disabled: boolean;
  date_added: string;
  date_modified: string;
  hook_in?: number | null;
  hook_out?: number | null;
  cue_in_ms?: number;
  intro_ms?: number;
  mix_out_ms?: number;
  cue_out_ms?: number;
}

interface TrackListResponse {
  tracks: MusicTrack[];
  total: number;
  page: number;
  page_size: number;
}

interface LibraryStats {
  total_tracks: number;
  total_duration_seconds: number;
  total_file_size_bytes: number;
  genre_distribution: Record<string, number>;
  top_artists: { artist: string; count: number }[];
  top_tags: { name: string; count: number }[];
}

interface ScanResponse {
  status: string;
  scanned: number;
  added: number;
  updated: number;
  errors: number;
  message: string;
}

// ─── Helpers ────────────────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

function formatDuration(seconds: number): string {
  if (seconds <= 0) return '0:00';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (h > 0) return `${h}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  return `${m}:${s.toString().padStart(2, '0')}`;
}

function formatFileSize(bytes: number): string {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

function formatTotalDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

// ─── Component ──────────────────────────────────────────────────────────

interface Props {
  onAddToQueue: (filename: string) => void;
}

export function MusicLibraryPanel({ onAddToQueue }: Props) {
  const { dict, t } = useI18n();
  const { pflAudioDeviceId } = useSettings();
  const { toast } = useToast();
  // Search & pagination
  const [query, setQuery] = useState('');
  const [artistFilter, setArtistFilter] = useState('');
  const [genreFilter, setGenreFilter] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize] = useState(50);

  // Data
  const [tracks, setTracks] = useState<MusicTrack[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [availableArtists, setAvailableArtists] = useState<string[]>([]);
  const [availableGenres, setAvailableGenres] = useState<string[]>([]);
  const [stats, setStats] = useState<LibraryStats | null>(null);
  const [showStats, setShowStats] = useState(false);
  const [showDuplicates, setShowDuplicates] = useState(false);
  const [duplicatesData, setDuplicatesData] = useState<{ exact_groups: any[]; similar_groups: any[] } | null>(null);
  const [dupTab, setDupTab] = useState<'exact' | 'similar'>('exact');

  // Debounce timer & abort controller for search
  const searchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const searchAbortRef = useRef<AbortController | null>(null);

  // ─── Fetch tracks ───────────────────────────────────────────────────

  const fetchTracks = useCallback(async (searchQuery: string, artist: string, genre: string, p: number) => {
    if (searchAbortRef.current) {
      searchAbortRef.current.abort();
    }
    const controller = new AbortController();
    searchAbortRef.current = controller;

    setLoading(true);
    try {
      const params = new URLSearchParams();
      params.set('page', String(p));
      params.set('page_size', String(pageSize));
      if (searchQuery.trim()) params.set('query', searchQuery.trim());
      if (artist.trim()) params.set('artist', artist.trim());
      if (genre.trim()) params.set('genre', genre.trim());

      const res = await fetch(`${API_BASE}/api/library/tracks?${params}`, {
        signal: controller.signal,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: TrackListResponse = await res.json();
      if (!controller.signal.aborted) {
        setTracks(data?.tracks ?? []);
        setTotal(data.total);
      }
    } catch (err: any) {
      if (err?.name === 'AbortError') return;
      console.error('[Library] Failed to fetch tracks:', err);
      setTracks([]);
      setTotal(0);
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [pageSize]);

  const fetchFilters = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/library/filters?limit=250`);
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.artists)) setAvailableArtists(data.artists);
      if (Array.isArray(data.genres)) setAvailableGenres(data.genres);
    } catch (err) {
      console.error('[Library] Failed to fetch filters:', err);
    }
  }, []);

  // ─── Fetch stats ────────────────────────────────────────────────────

  const fetchStats = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/library/statistics`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: LibraryStats = await res.json();
      setStats(data);
    } catch (err) {
      console.error('[Library] Failed to fetch stats:', err);
    }
  }, []);

  // ─── Hook Editor state ──────────────────────────────────────────────

  const [editingHookTrack, setEditingHookTrack] = useState<MusicTrack | null>(null);
  const [playlistDialogTrack, setPlaylistDialogTrack] = useState<TrackForPlaylist | null>(null);
  const pflAudioRef = useRef<HTMLAudioElement | null>(null);
  const pflAbortRef = useRef<AbortController | null>(null);
  const pflBlobUrlRef = useRef<string | null>(null);
  const [pflTrack, setPflTrack] = useState<MusicTrack | null>(null);
  const [pflLoadingId, setPflLoadingId] = useState<string | null>(null);
  const [pflTime, setPflTime] = useState(0);
  const [pflDuration, setPflDuration] = useState(0);
  const [pflVolume, setPflVolume] = useState(0.85);

  const stopPfl = useCallback(() => {
    if (pflAbortRef.current) {
      pflAbortRef.current.abort();
      pflAbortRef.current = null;
    }
    if (pflAudioRef.current) {
      pflAudioRef.current.pause();
      pflAudioRef.current.src = '';
      pflAudioRef.current = null;
    }
    if (pflBlobUrlRef.current) {
      URL.revokeObjectURL(pflBlobUrlRef.current);
      pflBlobUrlRef.current = null;
    }
    setPflTrack(null);
    setPflLoadingId(null);
    setPflTime(0);
    setPflDuration(0);
  }, []);

  useEffect(() => {
    return () => stopPfl();
  }, [stopPfl]);

  const handleTogglePfl = async (e: React.MouseEvent, track: MusicTrack) => {
    e.stopPropagation();
    if (pflTrack?.id === track.id || pflLoadingId === track.id) {
      stopPfl();
      return;
    }

    stopPfl();
    const controller = new AbortController();
    pflAbortRef.current = controller;
    setPflLoadingId(track.id);

    try {
      const res = await fetch(`${API_BASE}/api/library/tracks/${track.id}/pfl`, {
        signal: controller.signal,
      });
      if (!res.ok || controller.signal.aborted) {
        if (!controller.signal.aborted) stopPfl();
        return;
      }
      const blob = await res.blob();
      if (controller.signal.aborted) return;

      const url = URL.createObjectURL(blob);
      pflBlobUrlRef.current = url;
      const audio = new Audio(url);
      audio.volume = pflVolume;
      audio.onloadedmetadata = () => {
        setPflDuration(Number.isFinite(audio.duration) ? audio.duration : track.duration || 0);
      };
      audio.ontimeupdate = () => setPflTime(audio.currentTime);
      audio.onended = () => stopPfl();

      if (track.cue_in_ms && track.cue_in_ms > 0) {
        audio.currentTime = track.cue_in_ms / 1000;
      }
      if (pflAudioDeviceId && pflAudioDeviceId !== 'default' && typeof (audio as any).setSinkId === 'function') {
        await (audio as any).setSinkId(pflAudioDeviceId).catch(() => {});
      }
      pflAudioRef.current = audio;
      await audio.play();
      if (controller.signal.aborted) {
        stopPfl();
        return;
      }
      setPflLoadingId(null);
      setPflTrack(track);
    } catch (err: any) {
      if (err?.name !== 'AbortError') {
        stopPfl();
      }
    }
  };

  const handleHookSaved = useCallback(() => {
    // Refresh the current page to reflect updated hook_in/hook_out
    fetchTracks(query, artistFilter, genreFilter, page);
  }, [fetchTracks, query, artistFilter, genreFilter, page]);

  // ─── Multi-select state ─────────────────────────────────────────────

  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const toggleSelect = (trackId: string) => {
    setSelectedIds(prev => {
      const next = new Set(prev);
      if (next.has(trackId)) {
        next.delete(trackId);
      } else {
        next.add(trackId);
      }
      return next;
    });
  };

  const toggleSelectAll = () => {
    if (selectedIds.size === tracks.length) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(tracks.map(t => t.id)));
    }
  };

  // ─── Add to queue ───────────────────────────────────────────────────

  const handleAddToQueue = (track: MusicTrack) => {
    // Generate waveform in background when selected/added
    fetch(`${API_BASE}/api/library/tracks/${track.id}/waveform`, { method: 'POST' }).catch(err => console.error('[Library] Waveform generation failed:', err));
    onAddToQueue(track.filepath);
    const label = track.artist && track.artist !== 'Unknown Artist'
      ? `${track.artist} - ${track.title || track.filename}`
      : (track.title || track.filename);
    toast({
      type: 'success',
      message: t(dict.libraryPanel.addedToQueueToast, { track: label }),
      durationMs: 2500,
    });
  };

  const handleAddAllResults = async () => {
    const filenames = tracks.map(t => t.filepath);
    if (filenames.length === 0) return;
    try {
      const res = await fetch(`${API_BASE}/api/queue/batch-add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filenames }),
      });
      if (!res.ok) {
        tracks.forEach(track => onAddToQueue(track.filepath));
      }
    } catch {
      tracks.forEach(track => onAddToQueue(track.filepath));
    }
    toast({
      type: 'success',
      message: t(dict.libraryPanel.addedBatchToast, { count: filenames.length }),
      durationMs: 2500,
    });
  };

  const handleAddSelected = async () => {
    const filenames = tracks.filter(t => selectedIds.has(t.id)).map(t => t.filepath);
    if (filenames.length === 0) return;
    try {
      const res = await fetch(`${API_BASE}/api/queue/batch-add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filenames }),
      });
      if (!res.ok) {
        filenames.forEach(fn => onAddToQueue(fn));
      }
    } catch {
      filenames.forEach(fn => onAddToQueue(fn));
    }
    toast({
      type: 'success',
      message: t(dict.libraryPanel.addedBatchToast, { count: filenames.length }),
      durationMs: 2500,
    });
    setSelectedIds(new Set());
  };

  const isInitialSearchMountRef = useRef(true);

  // ─── Search debounce ────────────────────────────────────────────────

  useEffect(() => {
    if (isInitialSearchMountRef.current) {
      isInitialSearchMountRef.current = false;
      return;
    }
    if (searchTimerRef.current) {
      clearTimeout(searchTimerRef.current);
    }
    searchTimerRef.current = setTimeout(() => {
      setPage(1);
      fetchTracks(query, artistFilter, genreFilter, 1);
    }, 300);
    return () => {
      if (searchTimerRef.current) clearTimeout(searchTimerRef.current);
    };
  }, [query, artistFilter, genreFilter, fetchTracks]);

  // ─── Initial load ───────────────────────────────────────────────────

  useEffect(() => {
    fetchTracks('', '', '', 1);
    fetchStats();
    fetchFilters();
  }, [fetchTracks, fetchStats, fetchFilters]);

  // ─── Pagination ─────────────────────────────────────────────────────

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  const handlePrevPage = () => {
    if (page > 1) {
      const newPage = page - 1;
      setPage(newPage);
      fetchTracks(query, artistFilter, genreFilter, newPage);
    }
  };

  const handleNextPage = () => {
    if (page < totalPages) {
      const newPage = page + 1;
      setPage(newPage);
      fetchTracks(query, artistFilter, genreFilter, newPage);
    }
  };

  // ─── Render ─────────────────────────────────────────────────────────

  return (
    <div className="panel h-full flex flex-col">
      {/* Header */}
      <div className="panel-header flex items-center justify-between">
        <span className="flex items-center gap-1.5">
          <Library className="w-3.5 h-3.5 text-studio-accent" strokeWidth={1.75} />
          {dict.libraryPanel.title}
        </span>
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] font-normal tabular-nums text-studio-text-dim">
            {dict.libraryPanel.tracksCount.replace('{count}', String(total))}
          </span>
          <button
            type="button"
            data-testid="open-duplicates-btn"
            onClick={async () => {
              setShowDuplicates(true);
              try {
                const res = await fetch(`${API_BASE}/api/library/duplicates`);
                if (res.ok) setDuplicatesData(await res.json());
              } catch {}
            }}
            className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded bg-studio-surface hover:bg-studio-surface-2 border border-studio-border/60 text-studio-text-dim hover:text-studio-text transition-colors"
          >
            <CopyCheck className="w-3 h-3" strokeWidth={1.75} />
            {dict.libraryPanel.duplicatesBtn}
          </button>
          <button
            onClick={() => { setShowStats(!showStats); if (!showStats) fetchStats(); }}
            className="p-1 rounded bg-studio-surface hover:bg-studio-surface-2 border border-studio-border/60 text-studio-text-dim hover:text-studio-text transition-colors"
            title={dict.libraryPanel.statsTitle}
          >
            <BarChart3 className="w-3.5 h-3.5" strokeWidth={1.75} />
          </button>
        </div>
      </div>


      {/* Stats Panel */}
      {showStats && stats && (
        <div className="px-3 py-2 bg-studio-surface-2 border-b border-studio-border text-xs space-y-1">
          <div className="flex items-center gap-4 text-studio-text-dim">
            <span>🎵 <strong className="text-studio-text">{stats.total_tracks}</strong> tracks</span>
            <span>⏱️ <strong className="text-studio-text">{formatTotalDuration(stats.total_duration_seconds)}</strong></span>
            <span>💾 <strong className="text-studio-text">{formatFileSize(stats.total_file_size_bytes)}</strong></span>
          </div>
          {stats.genre_distribution && Object.keys(stats.genre_distribution).length > 0 && (
            <div className="flex flex-wrap gap-1">
              {Object.entries(stats.genre_distribution)
                .sort(([, a], [, b]) => b - a)
                .slice(0, 8)
                .map(([genre, count]) => (
                  <span
                    key={genre}
                    className="px-1.5 py-0.5 rounded bg-studio-surface-3 text-studio-text-dim"
                  >
                    {genre || 'Unknown'}: {count}
                  </span>
                ))
              }
            </div>
          )}
          {stats.top_artists && stats.top_artists.length > 0 && (
            <div className="text-studio-text-dim">
              🎤 Top: {stats.top_artists.slice(0, 5).map(a => a.artist).join(', ')}
            </div>
          )}
        </div>
      )}

      {/* Search & Scan Bar */}
      <div className="px-3 py-2 border-b border-studio-border space-y-2">
        {/* Row 1: Search input + Scan button */}
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <svg
              className="absolute left-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-studio-text-dim"
              fill="none" stroke="currentColor" viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
              />
            </svg>
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={dict.libraryPanel.searchPlaceholder}
              className="w-full pl-8 pr-7 py-1.5 text-xs rounded bg-studio-surface-2 border border-studio-border
                         text-studio-text placeholder-studio-text-dim/50
                         focus:outline-none focus:border-studio-accent focus:ring-1 focus:ring-studio-accent/30"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery('')}
                aria-label="Clear search"
                className="absolute right-2 top-1/2 -translate-y-1/2 text-studio-text-dim hover:text-studio-text text-xs"
              >
                ✕
              </button>
            )}
          </div>
        </div>
        {/* Row 2: Filters */}
        <div className="flex items-center gap-2">
          <select
            value={artistFilter}
            onChange={(e) => setArtistFilter(e.target.value)}
            className="flex-1 text-xs px-2 py-1.5 rounded bg-studio-surface-2 border border-studio-border
                       text-studio-text focus:outline-none focus:border-studio-accent"
          >
            <option value="">{dict.libraryPanel.allArtists}</option>
            {(availableArtists.length > 0
              ? availableArtists
              : Array.from(new Set(tracks.map(t => t.artist).filter(Boolean))).slice(0, 20)
            ).map(a => (
              <option key={a} value={a}>{a}</option>
            ))}
          </select>
          <select
            value={genreFilter}
            onChange={(e) => setGenreFilter(e.target.value)}
            className="flex-1 text-xs px-2 py-1.5 rounded bg-studio-surface-2 border border-studio-border
                       text-studio-text focus:outline-none focus:border-studio-accent"
          >
            <option value="">{dict.libraryPanel.allGenres}</option>
            {(availableGenres.length > 0
              ? availableGenres
              : Array.from(new Set(tracks.map(t => t.genre).filter(Boolean))).slice(0, 15)
            ).map(g => (
              <option key={g} value={g}>{g}</option>
            ))}
          </select>
          {(artistFilter || genreFilter) && (
            <button
              type="button"
              onClick={() => { setArtistFilter(''); setGenreFilter(''); }}
              title="Reset filters"
              className="px-2 py-1.5 text-xs rounded bg-studio-surface-2 border border-studio-border text-studio-text-dim hover:text-studio-text"
            >
              ✕
            </button>
          )}
        </div>
      </div>

      {/* Action Bar - Add All / Add Selected */}
      {tracks.length > 0 && (
        <div className="flex items-center gap-2 px-3 py-1.5 border-b border-studio-border bg-studio-surface-2/50">
          <button
            onClick={handleAddAllResults}
            className="text-xs px-2.5 py-1 rounded bg-studio-accent/15 text-studio-accent hover:bg-studio-accent/25 transition-colors"
            title={dict.libraryPanel.addAllResults.replace('{count}', String(tracks.length))}
          >
            ⊕ {dict.libraryPanel.addAllResults.replace('{count}', String(tracks.length))}
          </button>
          {selectedIds.size > 0 && (
            <>
              <button
                onClick={handleAddSelected}
                className="text-xs px-2.5 py-1 rounded bg-studio-accent text-white hover:bg-studio-accent-hover transition-colors"
                title={dict.libraryPanel.addSelected.replace('{count}', String(selectedIds.size))}
              >
                ✓ {dict.libraryPanel.addSelected.replace('{count}', String(selectedIds.size))}
              </button>
              <button
                onClick={async () => {
                  await fetch(`${API_BASE}/api/library/batch-analyze`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ track_ids: Array.from(selectedIds) }),
                  });
                }}
                className="text-xs px-2.5 py-1 rounded bg-cyan-500/20 text-cyan-700 dark:text-cyan-300 border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors"
                title={dict.libraryPanel.batchAutoTrim}
              >
                ✂️ {dict.libraryPanel.batchAutoTrim}
              </button>
            </>
          )}
          {selectedIds.size > 0 && (
            <button
              onClick={() => setSelectedIds(new Set())}
              className="text-xs px-2 py-1 rounded text-studio-text-dim hover:text-studio-text transition-colors ml-auto"
            >
              Clear selection
            </button>
          )}
        </div>
      )}

      {/* Track List */}
      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className="flex items-center justify-center h-full">
            <div className="flex flex-col items-center gap-2 text-studio-text-dim">
              <div className="w-6 h-6 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
              <span className="text-xs">{dict.libraryPanel.loading}</span>
            </div>
          </div>
        ) : tracks.length === 0 ? (
          <div className="flex items-center justify-center h-full text-studio-text-dim text-sm">
            <div className="text-center">
              <p className="mb-1">{dict.libraryPanel.noTracks}</p>
              <p className="text-xs">{dict.libraryPanel.noTracksHint}</p>
            </div>
          </div>
        ) : (
          <div className="divide-y divide-studio-border/50">
            {/* Table Header */}
            <div className="flex items-center gap-2 px-3 py-1.5 text-[10px] font-bold text-studio-text-dim uppercase tracking-wider">
              {/* Checkbox (select all) */}
              <div className="w-5 shrink-0 flex items-center justify-center">
                <input
                  type="checkbox"
                  checked={tracks.length > 0 && selectedIds.size === tracks.length}
                  onChange={toggleSelectAll}
                  className="w-3 h-3 rounded border-studio-border bg-studio-surface-2 accent-studio-accent cursor-pointer"
                />
              </div>
              <div className="w-6 shrink-0 text-center">#</div>
              <div className="flex-1 min-w-0">{dict.libraryPanel.colTitle}</div>
              <div className="w-28 shrink-0 hidden sm:block">{dict.libraryPanel.colArtist}</div>
              <div className="w-20 shrink-0 hidden md:block">{dict.libraryPanel.colAlbum}</div>
              <div className="w-14 shrink-0 hidden lg:block text-center">{dict.libraryPanel.colGenre}</div>
              <div className="w-14 shrink-0 text-right">{dict.libraryPanel.colTime}</div>
              <div className="w-8 shrink-0" />
            </div>

            {/* Track Rows */}
            {tracks.map((track, index) => (
              <div
                key={track.id}
                onDoubleClick={() => handleAddToQueue(track)}
                draggable
                onDragStart={(e) => {
                  e.dataTransfer.setData('text/plain', track.filepath);
                  e.dataTransfer.effectAllowed = 'copy';
                  // Generate waveform in background when dragged
                  fetch(`${API_BASE}/api/library/tracks/${track.id}/waveform`, { method: 'POST' }).catch(err => console.error('[Library] Waveform generation failed:', err));
                }}
                className={`flex items-center gap-2 px-3 py-1.5 transition-colors group cursor-pointer ${selectedIds.has(track.id) ? 'bg-studio-accent/10' : 'hover:bg-studio-surface-2'
                  }`}
              >
                {/* Checkbox */}
                <div className="w-5 shrink-0 flex items-center justify-center">
                  <input
                    type="checkbox"
                    checked={selectedIds.has(track.id)}
                    onChange={() => toggleSelect(track.id)}
                    onClick={(e) => e.stopPropagation()}
                    className="w-3 h-3 rounded border-studio-border bg-studio-surface-2 accent-studio-accent cursor-pointer"
                  />
                </div>

                {/* Index */}
                <div className="w-6 shrink-0 text-center text-[10px] text-studio-text-dim font-mono">
                  {(page - 1) * pageSize + index + 1}
                </div>

                {/* Title + Filename */}
                <div className="flex-1 min-w-0">
                  <div className="text-xs text-studio-text truncate">
                    {track.title || track.filename}
                  </div>
                  <div className="text-[10px] text-studio-text-dim truncate">
                    {track.filename}
                  </div>
                </div>

                {/* Artist */}
                <div className="w-28 shrink-0 hidden sm:block text-xs text-studio-text-dim truncate">
                  {track.artist || '—'}
                </div>

                {/* Album */}
                <div className="w-20 shrink-0 hidden md:block text-xs text-studio-text-dim truncate">
                  {track.album || '—'}
                </div>

                {/* Genre + BPM / Rotation Tier */}
                <div className="w-24 shrink-0 hidden lg:flex items-center justify-center gap-1 text-[10px] text-studio-text-dim truncate">
                  <span className="truncate">{track.genre || '—'}</span>
                  {track.bpm && track.bpm > 0 ? (
                    <span className="px-1 rounded bg-studio-surface-3 text-studio-text font-mono">
                      {Math.round(track.bpm)}
                    </span>
                  ) : null}
                  {track.rotation_tier && track.rotation_tier !== 'standard' ? (
                    <span className="px-1 rounded bg-studio-accent/20 text-studio-accent uppercase font-semibold">
                      {track.rotation_tier[0]}
                    </span>
                  ) : null}
                </div>

                {/* Duration */}
                <div className="w-14 shrink-0 text-right text-xs text-studio-text-dim font-mono">
                  {formatDuration(track.duration)}
                </div>

                {/* PFL Pre-Listen Button */}
                <button
                  onClick={(e) => handleTogglePfl(e, track)}
                  onDoubleClick={(e) => e.stopPropagation()}
                  className={`w-7 shrink-0 flex items-center justify-center transition-all ${pflTrack?.id === track.id || pflLoadingId === track.id
                    ? 'opacity-100 text-amber-400'
                    : 'sm:opacity-0 sm:group-hover:opacity-100 focus-visible:opacity-100 text-studio-text-dim hover:text-amber-400'
                    }`}
                  title={dict.libraryPanel.preListen}
                >
                  {pflLoadingId === track.id ? '⏳' : pflTrack?.id === track.id ? '⏹' : '🎧'}
                </button>

                {/* Hook Editor Button */}
                <button
                  onClick={(e) => { e.stopPropagation(); setEditingHookTrack(track); }}
                  className="w-7 shrink-0 flex items-center justify-center sm:opacity-0 sm:group-hover:opacity-100 focus-visible:opacity-100
                             text-studio-text-dim hover:text-green-400 transition-all"
                  title={dict.libraryPanel.cuePoints}
                >
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M10.5 6h9.5" />
                    <path d="M10.5 12h9.5" />
                    <path d="M10.5 18h9.5" />
                    <path d="M4 6h1" />
                    <path d="M4 12h1" />
                    <path d="M4 18h1" />
                  </svg>
                </button>

                {/* Save to Playlist Button (+) */}
                <button
                  type="button"
                  data-testid="library-save-to-playlist-btn"
                  onClick={(e) => {
                    e.stopPropagation();
                    setPlaylistDialogTrack({
                      filepath: track.filepath,
                      filename: track.filename,
                      artist: track.artist,
                      title: track.title,
                      duration: track.duration,
                    });
                  }}
                  className="w-8 shrink-0 flex items-center justify-center opacity-0 group-hover:opacity-100
                             text-studio-accent hover:text-studio-accent-hover transition-all"
                  title={dict.libraryPanel.saveToPlaylist || 'Save to Playlist'}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M12 5v14M5 12h14" />
                  </svg>
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Persistent PFL Local Monitor Bar */}
      {(pflTrack || pflLoadingId) && (
        <div
          data-testid="pfl-control-bar"
          className="flex flex-wrap items-center gap-3 px-3 py-2 border-t border-amber-500/40 bg-amber-500/10 text-xs shrink-0"
        >
          <span className="font-semibold text-amber-400 shrink-0">
            🎧 {dict.libraryPanel.pflBadge}
          </span>
          <span className="text-studio-text truncate flex-1 min-w-[120px]">
            {pflLoadingId && !pflTrack ? dict.libraryPanel.pflLoading : `${pflTrack?.artist ? pflTrack.artist + ' — ' : ''}${pflTrack?.title || pflTrack?.filename || ''}`}
          </span>
          {pflTrack && (
            <>
              <input
                type="range"
                min={0}
                max={pflDuration || pflTrack.duration || 1}
                step={0.5}
                value={pflTime}
                onChange={(e) => {
                  const t = parseFloat(e.target.value);
                  setPflTime(t);
                  if (pflAudioRef.current) pflAudioRef.current.currentTime = t;
                }}
                className="w-24 accent-amber-400"
                title={dict.libraryPanel.pflSeek}
              />
              <span className="font-mono text-[10px] text-studio-text-dim shrink-0">
                {formatDuration(pflTime)} / {formatDuration(pflDuration || pflTrack.duration)}
              </span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={pflVolume}
                onChange={(e) => {
                  const v = parseFloat(e.target.value);
                  setPflVolume(v);
                  if (pflAudioRef.current) pflAudioRef.current.volume = v;
                }}
                className="w-16 accent-amber-400"
                title={dict.libraryPanel.pflVolume}
              />
            </>
          )}
          <button
            type="button"
            data-testid="pfl-stop-btn"
            onClick={stopPfl}
            className="px-2.5 py-1 rounded bg-amber-500/20 text-amber-800 dark:text-amber-300 border border-amber-500/40 hover:bg-amber-500/30 font-semibold shrink-0"
          >
            ⏹ {dict.libraryPanel.pflStop}
          </button>
        </div>
      )}

      {/* Pagination Footer */}
      {total > 0 && (
        <div className="flex items-center justify-between px-3 py-2 border-t border-studio-border bg-studio-surface">
          <div className="text-[10px] text-studio-text-dim">
            {t(dict.libraryPanel.showingRange, {
              start: (page - 1) * pageSize + 1,
              end: Math.min(page * pageSize, total),
              total,
            })}
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={handlePrevPage}
              disabled={page <= 1}
              className="btn-icon p-1 text-studio-text-dim hover:text-studio-text disabled:opacity-30 disabled:cursor-not-allowed"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M15 18l-6-6 6-6" />
              </svg>
            </button>
            <span className="text-xs text-studio-text-dim font-mono px-2">
              {page} / {totalPages}
            </span>
            <button
              onClick={handleNextPage}
              disabled={page >= totalPages}
              className="btn-icon p-1 text-studio-text-dim hover:text-studio-text disabled:opacity-30 disabled:cursor-not-allowed"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M9 18l6-6-6-6" />
              </svg>
            </button>
          </div>
        </div>
      )}

      {/* Duplicates Detector Modal */}
      {showDuplicates && (
        <div data-testid="duplicates-modal" className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60 p-4">
          <div className="bg-studio-surface border border-studio-border rounded-lg shadow-2xl w-full max-w-2xl max-h-[80vh] flex flex-col">
            <div className="flex items-center justify-between px-4 py-3 border-b border-studio-border">
              <h3 className="text-sm font-semibold text-studio-text">🧬 {dict.libraryPanel.duplicatesTitle}</h3>
              <button onClick={() => setShowDuplicates(false)} className="text-studio-text-dim hover:text-studio-text text-xs">✕</button>
            </div>
            <div className="flex gap-2 px-4 pt-3 border-b border-studio-border">
              <button
                type="button"
                onClick={() => setDupTab('exact')}
                className={`px-3 py-1.5 text-xs rounded-t ${dupTab === 'exact' ? 'bg-studio-accent text-white' : 'text-studio-text-dim'}`}
              >
                {dict.libraryPanel.exactDuplicates} ({duplicatesData?.exact_groups?.length ?? 0})
              </button>
              <button
                type="button"
                onClick={() => setDupTab('similar')}
                className={`px-3 py-1.5 text-xs rounded-t ${dupTab === 'similar' ? 'bg-studio-accent text-white' : 'text-studio-text-dim'}`}
              >
                {dict.libraryPanel.similarDuplicates} ({duplicatesData?.similar_groups?.length ?? 0})
              </button>
            </div>
            <div className="p-4 overflow-y-auto space-y-3 flex-1">
              {((dupTab === 'exact' ? duplicatesData?.exact_groups : duplicatesData?.similar_groups) || []).length === 0 ? (
                <p className="text-xs text-studio-text-dim text-center py-6">{dict.libraryPanel.noDuplicates}</p>
              ) : (
                ((dupTab === 'exact' ? duplicatesData?.exact_groups : duplicatesData?.similar_groups) || []).map((grp: any, gi: number) => (
                  <div key={gi} className="border border-studio-border rounded-lg p-2.5 space-y-1.5 bg-studio-surface-2/40">
                    {grp.tracks.map((dt: any) => (
                      <div key={dt.id} className="flex items-center justify-between gap-2 text-xs">
                        <div className="min-w-0 flex-1">
                          <div className="text-studio-text truncate">{dt.artist} - {dt.title}</div>
                          <div className="text-[10px] text-studio-text-dim truncate">{dt.filepath}</div>
                        </div>
                        <button
                          type="button"
                          onClick={async () => {
                            const res = await fetch(`${API_BASE}/api/library/tracks/${dt.id}`, { method: 'DELETE' });
                            if (res.ok) {
                              const r2 = await fetch(`${API_BASE}/api/library/duplicates`);
                              if (r2.ok) setDuplicatesData(await r2.json());
                            }
                          }}
                          className="px-2 py-1 rounded text-[11px] text-red-400 hover:bg-red-500/10"
                        >
                          {dict.libraryPanel.deleteTrack}
                        </button>
                      </div>
                    ))}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Hook Editor Modal */}
      {editingHookTrack && (
        <HookEditorPanel
          track={editingHookTrack}
          onClose={() => setEditingHookTrack(null)}
          onSaved={handleHookSaved}
        />
      )}

      {/* Save Track to Playlist Modal */}
      <SavePlaylistModal
        open={!!playlistDialogTrack}
        trackToAdd={playlistDialogTrack}
        onClose={() => setPlaylistDialogTrack(null)}
      />
    </div>
  );
}
