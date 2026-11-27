'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { HookEditorPanel } from './HookEditorPanel';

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
  const [stats, setStats] = useState<LibraryStats | null>(null);
  const [showStats, setShowStats] = useState(false);



  // Debounce timer for search
  const searchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // ─── Fetch tracks ───────────────────────────────────────────────────

  const fetchTracks = useCallback(async (searchQuery: string, artist: string, genre: string, p: number) => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      params.set('page', String(p));
      params.set('page_size', String(pageSize));
      if (searchQuery.trim()) params.set('query', searchQuery.trim());
      if (artist.trim()) params.set('artist', artist.trim());
      if (genre.trim()) params.set('genre', genre.trim());

      const res = await fetch(`${API_BASE}/api/library/tracks?${params}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: TrackListResponse = await res.json();
      setTracks(data?.tracks ?? []);
      setTotal(data.total);
    } catch (err) {
      console.error('[Library] Failed to fetch tracks:', err);
      setTracks([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [pageSize]);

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
  const [pflTrackId, setPflTrackId] = useState<string | null>(null);
  const [pflAudio, setPflAudio] = useState<HTMLAudioElement | null>(null);

  const handleTogglePfl = async (e: React.MouseEvent, track: MusicTrack) => {
    e.stopPropagation();
    if (pflAudio) {
      pflAudio.pause();
      if (pflAudio.src.startsWith('blob:')) URL.revokeObjectURL(pflAudio.src);
      setPflAudio(null);
      if (pflTrackId === track.id) {
        setPflTrackId(null);
        return;
      }
    }
    try {
      const res = await fetch(`${API_BASE}/api/library/tracks/${track.id}/pfl`);
      if (!res.ok) return;
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      if (track.cue_in_ms && track.cue_in_ms > 0) {
        audio.currentTime = track.cue_in_ms / 1000;
      }
      audio.onended = () => setPflTrackId(null);
      await audio.play();
      setPflAudio(audio);
      setPflTrackId(track.id);
    } catch {
      setPflTrackId(null);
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
  };

  const handleAddAllResults = () => {
    tracks.forEach(track => onAddToQueue(track.filepath));
  };

  const handleAddSelected = () => {
    tracks.forEach(track => {
      if (selectedIds.has(track.id)) {
        onAddToQueue(track.filepath);
      }
    });
    setSelectedIds(new Set());
  };

  // ─── Search debounce ────────────────────────────────────────────────

  useEffect(() => {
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
  }, [fetchTracks, fetchStats]);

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
        <span>📚 MUSIC LIBRARY</span>
        <div className="flex items-center gap-2">
          <span className="text-xs font-normal text-studio-text-dim">
            {total} tracks
          </span>
          <button
            onClick={() => { setShowStats(!showStats); if (!showStats) fetchStats(); }}
            className="text-xs px-2 py-0.5 rounded bg-studio-surface-2 hover:bg-studio-surface-3 text-studio-text-dim hover:text-studio-text transition-colors"
            title="Library Statistics"
          >
            📊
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
              placeholder="Search by artist, title, filename..."
              className="w-full pl-8 pr-2 py-1.5 text-xs rounded bg-studio-surface-2 border border-studio-border
                         text-studio-text placeholder-studio-text-dim/50
                         focus:outline-none focus:border-studio-accent focus:ring-1 focus:ring-studio-accent/30"
            />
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
            <option value="">All Artists</option>
            {Array.from(new Set(tracks.map(t => t.artist).filter(Boolean))).slice(0, 20).map(a => (
              <option key={a} value={a}>{a}</option>
            ))}
          </select>
          <select
            value={genreFilter}
            onChange={(e) => setGenreFilter(e.target.value)}
            className="flex-1 text-xs px-2 py-1.5 rounded bg-studio-surface-2 border border-studio-border
                       text-studio-text focus:outline-none focus:border-studio-accent"
          >
            <option value="">All Genres</option>
            {Array.from(new Set(tracks.map(t => t.genre).filter(Boolean))).slice(0, 15).map(g => (
              <option key={g} value={g}>{g}</option>
            ))}
          </select>
        </div>
      </div>

      {/* Action Bar - Add All / Add Selected */}
      {tracks.length > 0 && (
        <div className="flex items-center gap-2 px-3 py-1.5 border-b border-studio-border bg-studio-surface-2/50">
          <button
            onClick={handleAddAllResults}
            className="text-xs px-2.5 py-1 rounded bg-studio-accent/15 text-studio-accent hover:bg-studio-accent/25 transition-colors"
            title="Add all tracks from current page to playlist"
          >
            ⊕ Add All Results ({tracks.length})
          </button>
          {selectedIds.size > 0 && (
            <>
              <button
                onClick={handleAddSelected}
                className="text-xs px-2.5 py-1 rounded bg-studio-accent text-white hover:bg-studio-accent-hover transition-colors"
                title="Add selected tracks to playlist"
              >
                ✓ Add Selected ({selectedIds.size})
              </button>
              <button
                onClick={async () => {
                  await fetch(`${API_BASE}/api/library/batch-analyze`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ track_ids: Array.from(selectedIds) }),
                  });
                }}
                className="text-xs px-2.5 py-1 rounded bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors"
                title="Run Auto-Trim on selected tracks"
              >
                ✂️ Batch Auto-Trim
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
              <span className="text-xs">Loading tracks...</span>
            </div>
          </div>
        ) : tracks.length === 0 ? (
          <div className="flex items-center justify-center h-full text-studio-text-dim text-sm">
            <div className="text-center">
              <p className="mb-1">No tracks found</p>
              <p className="text-xs">Click "Scan /musica" to import your music library</p>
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
              <div className="flex-1 min-w-0">Title</div>
              <div className="w-28 shrink-0 hidden sm:block">Artist</div>
              <div className="w-20 shrink-0 hidden md:block">Album</div>
              <div className="w-14 shrink-0 hidden lg:block text-center">Genre</div>
              <div className="w-14 shrink-0 text-right">Time</div>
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
                className={`flex items-center gap-2 px-3 py-1.5 transition-colors group cursor-pointer ${
                  selectedIds.has(track.id) ? 'bg-studio-accent/10' : 'hover:bg-studio-surface-2'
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

                {/* Genre */}
                <div className="w-14 shrink-0 hidden lg:block text-[10px] text-studio-text-dim text-center truncate">
                  {track.genre || '—'}
                </div>

                {/* Duration */}
                <div className="w-14 shrink-0 text-right text-xs text-studio-text-dim font-mono">
                  {formatDuration(track.duration)}
                </div>

                {/* PFL Pre-Listen Button */}
                <button
                  onClick={(e) => handleTogglePfl(e, track)}
                  className={`w-7 shrink-0 flex items-center justify-center transition-all ${
                    pflTrackId === track.id
                      ? 'opacity-100 text-amber-400'
                      : 'opacity-0 group-hover:opacity-100 text-studio-text-dim hover:text-amber-400'
                  }`}
                  title="Pre-escucha local (PFL)"
                >
                  {pflTrackId === track.id ? '⏹' : '🎧'}
                </button>

                {/* Hook Editor Button */}
                <button
                  onClick={(e) => { e.stopPropagation(); setEditingHookTrack(track); }}
                  className="w-7 shrink-0 flex items-center justify-center opacity-0 group-hover:opacity-100
                             text-studio-text-dim hover:text-green-400 transition-all"
                  title="Editar puntos de gancho (Hook)"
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

                {/* Add to Queue Button */}
                <button
                  onClick={() => handleAddToQueue(track)}
                  className="w-8 shrink-0 flex items-center justify-center opacity-0 group-hover:opacity-100
                             text-studio-accent hover:text-studio-accent-hover transition-all"
                  title="Add to queue"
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

      {/* Pagination Footer */}
      {total > 0 && (
        <div className="flex items-center justify-between px-3 py-2 border-t border-studio-border bg-studio-surface">
          <div className="text-[10px] text-studio-text-dim">
            Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total}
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

      {/* Hook Editor Modal */}
      {editingHookTrack && (
        <HookEditorPanel
          track={editingHookTrack}
          onClose={() => setEditingHookTrack(null)}
          onSaved={handleHookSaved}
        />
      )}
    </div>
  );
}
