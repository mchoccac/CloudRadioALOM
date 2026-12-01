'use client';

import { useState, useEffect } from 'react';
import { SavedPlaylist, PlaylistTrack } from '@/lib/types';
import { usePlaylists } from '@/lib/usePlaylists';
import { useI18n } from '@/lib/I18nContext';
import { useToast } from '@/lib/ToastContext';
import { FolderHeart } from 'lucide-react';

interface Props {
  onLoadToQueue: (playlistId: string) => void;
  onAppendToQueue: (playlistId: string) => void;
  onClose: () => void;
  refreshKey?: number;
}

function formatTime(seconds: number): string {
  if (seconds <= 0) return '00:00';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m ${s.toString().padStart(2, '0')}s`;
}

export function SavedPlaylistsPanel({ onLoadToQueue, onAppendToQueue, onClose, refreshKey }: Props) {
  const { dict, t } = useI18n();
  const { confirm } = useToast();
  const {
    playlists,
    loading,
    fetchPlaylists,
    createPlaylist,
    deletePlaylist,
    getPlaylistTracks,
    removeTrackFromPlaylist,
  } = usePlaylists();

  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [tracks, setTracks] = useState<Record<string, PlaylistTrack[]>>({});
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [showSmart, setShowSmart] = useState(false);
  const [smartName, setSmartName] = useState('');
  const [smartGenres, setSmartGenres] = useState('');
  const [smartCategories, setSmartCategories] = useState('');
  const [smartBpmMin, setSmartBpmMin] = useState('');
  const [smartBpmMax, setSmartBpmMax] = useState('');
  const [smartLimit, setSmartLimit] = useState('50');

  useEffect(() => {
    fetchPlaylists();
  }, [fetchPlaylists, refreshKey]);

  const handleExpand = async (id: string) => {
    if (expandedId === id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(id);
    if (!tracks[id]) {
      // Fetch tracks with file existence check
      const trackList = await getPlaylistTracks(id);
      setTracks(prev => ({ ...prev, [id]: trackList }));
    }
  };


  const handleCreate = async () => {
    if (!newName.trim()) return;
    await createPlaylist(newName.trim(), newDesc.trim());
    setNewName('');
    setNewDesc('');
    setShowCreate(false);
  };

  const handleDelete = async (id: string, name: string) => {
    const confirmed = await confirm({
      title: dict.savedPlaylistsPanel.deleteTitle,
      message: t(dict.savedPlaylistsPanel.deleteConfirm, { name }),
      confirmLabel: dict.common.delete,
      cancelLabel: dict.common.cancel,
      variant: 'danger',
    });
    if (!confirmed) return;
    await deletePlaylist(id);
    if (expandedId === id) setExpandedId(null);
  };

  const handleRemoveTrack = async (playlistId: string, trackId: string) => {
    await removeTrackFromPlaylist(playlistId, trackId);
    // Refresh tracks
    const trackList = await getPlaylistTracks(playlistId);
    setTracks(prev => ({ ...prev, [playlistId]: trackList }));
  };

  return (
    <div className="panel h-full flex flex-col">
      <div className="panel-header flex items-center justify-between">
        <span className="flex items-center gap-1.5">
          <FolderHeart className="w-3.5 h-3.5 text-studio-accent" strokeWidth={1.75} />
          {dict.savedPlaylistsPanel.title}
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            data-testid="new-smart-playlist-btn"
            onClick={() => setShowSmart(!showSmart)}
            className="text-xs px-2 py-1 rounded bg-purple-500/20 text-purple-300 hover:bg-purple-500/30 transition-colors"
          >
            {dict.savedPlaylistsPanel.newSmartBtn}
          </button>
          <button
            onClick={() => setShowCreate(!showCreate)}
            className="text-xs px-2 py-1 rounded bg-studio-accent/20 text-studio-accent hover:bg-studio-accent/30 transition-colors"
          >
            {dict.savedPlaylistsPanel.newBtn}
          </button>
          <button onClick={onClose} className="text-studio-text-dim hover:text-studio-text text-xs">
            ✕
          </button>
        </div>
      </div>

      {/* Smart Playlist form */}
      {showSmart && (
        <div data-testid="smart-playlist-form" className="p-3 border-b border-studio-border bg-studio-surface-2/50 space-y-2 text-xs">
          <div className="font-semibold text-studio-text">{dict.savedPlaylistsPanel.smartTitle}</div>
          <input
            type="text"
            data-testid="smart-name-input"
            placeholder={dict.savedPlaylistsPanel.namePlaceholder}
            value={smartName}
            onChange={(e) => setSmartName(e.target.value)}
            className="w-full px-2 py-1.5 rounded bg-studio-bg border border-studio-border text-studio-text"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              placeholder={dict.savedPlaylistsPanel.smartGenres}
              value={smartGenres}
              onChange={(e) => setSmartGenres(e.target.value)}
              className="px-2 py-1 rounded bg-studio-bg border border-studio-border text-studio-text"
            />
            <input
              type="text"
              placeholder={dict.savedPlaylistsPanel.smartCategories}
              value={smartCategories}
              onChange={(e) => setSmartCategories(e.target.value)}
              className="px-2 py-1 rounded bg-studio-bg border border-studio-border text-studio-text"
            />
            <input
              type="number"
              placeholder={dict.savedPlaylistsPanel.smartBpmMin}
              value={smartBpmMin}
              onChange={(e) => setSmartBpmMin(e.target.value)}
              className="px-2 py-1 rounded bg-studio-bg border border-studio-border text-studio-text"
            />
            <input
              type="number"
              placeholder={dict.savedPlaylistsPanel.smartBpmMax}
              value={smartBpmMax}
              onChange={(e) => setSmartBpmMax(e.target.value)}
              className="px-2 py-1 rounded bg-studio-bg border border-studio-border text-studio-text"
            />
          </div>
          <div className="flex items-center gap-2">
            <input
              type="number"
              placeholder={dict.savedPlaylistsPanel.smartLimit}
              value={smartLimit}
              onChange={(e) => setSmartLimit(e.target.value)}
              className="w-24 px-2 py-1 rounded bg-studio-bg border border-studio-border text-studio-text"
            />
            <button
              type="button"
              data-testid="smart-create-submit"
              onClick={async () => {
                if (!smartName.trim()) return;
                const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
                const res = await fetch(`${apiBase}/api/playlists/smart`, {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    name: smartName.trim(),
                    rules: {
                      genres: smartGenres.split(',').map((s) => s.trim()).filter(Boolean),
                      categories: smartCategories.split(',').map((s) => s.trim()).filter(Boolean),
                      bpm_min: smartBpmMin ? Number(smartBpmMin) : null,
                      bpm_max: smartBpmMax ? Number(smartBpmMax) : null,
                      limit: Number(smartLimit) || 50,
                    },
                  }),
                });
                if (res.ok) {
                  setSmartName('');
                  setShowSmart(false);
                  await fetchPlaylists();
                }
              }}
              className="px-3 py-1 rounded bg-studio-accent text-white hover:bg-studio-accent/80"
            >
              {dict.savedPlaylistsPanel.smartCreate}
            </button>
            <button
              type="button"
              onClick={() => setShowSmart(false)}
              className="px-2 py-1 text-studio-text-dim hover:text-studio-text"
            >
              {dict.savedPlaylistsPanel.cancel}
            </button>
          </div>
        </div>
      )}

      {/* Create form */}
      {showCreate && (
        <div className="p-3 border-b border-studio-border bg-studio-surface-2/50">
          <input
            type="text"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder={dict.savedPlaylistsPanel.namePlaceholder}
            className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1.5 text-sm text-studio-text mb-2"
            onKeyDown={(e) => e.key === 'Enter' && handleCreate()}
            autoFocus
          />
          <input
            type="text"
            value={newDesc}
            onChange={(e) => setNewDesc(e.target.value)}
            placeholder={dict.savedPlaylistsPanel.descPlaceholder}
            className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1.5 text-sm text-studio-text mb-2"
          />
          <div className="flex gap-2">
            <button
              onClick={handleCreate}
              className="text-xs px-3 py-1.5 rounded bg-studio-accent text-white hover:bg-studio-accent/80 transition-colors"
            >
              {dict.savedPlaylistsPanel.create}
            </button>
            <button
              onClick={() => setShowCreate(false)}
              className="text-xs px-3 py-1.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-text transition-colors"
            >
              {dict.savedPlaylistsPanel.cancel}
            </button>
          </div>
        </div>
      )}

      {/* Playlist list */}
      <div className="flex-1 overflow-y-auto">
        {loading && playlists.length === 0 ? (
          <div className="flex items-center justify-center h-full text-studio-text-dim text-sm">
            {dict.savedPlaylistsPanel.loading}
          </div>
        ) : playlists.length === 0 ? (
          <div className="flex items-center justify-center h-full text-studio-text-dim text-sm">
            <div className="text-center">
              <p className="mb-1">{dict.savedPlaylistsPanel.emptyTitle}</p>
              <p className="text-xs">{dict.savedPlaylistsPanel.emptySubtitle}</p>
            </div>
          </div>
        ) : (
          <div className="divide-y divide-studio-border/50">
            {playlists.map((pl) => (
              <div key={pl.id}>
                {/* Playlist header */}
                <div
                  className="flex items-center gap-3 px-3 py-2.5 hover:bg-studio-surface-2 transition-colors cursor-pointer"
                  onClick={() => handleExpand(pl.id)}
                >
                  <div className="text-studio-text-dim shrink-0">
                    {expandedId === pl.id ? '▼' : '▶'}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm text-studio-text truncate font-medium">
                      {pl.is_favorite && '⭐ '}{pl.name}
                    </div>
                    <div className="text-xs text-studio-text-dim">
                      {dict.savedPlaylistsPanel.tracksCount.replace('{count}', String(pl.track_count))} · {formatTime(pl.total_duration)}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onLoadToQueue(pl.id);
                      }}
                      className="text-xs px-2 py-1 rounded bg-studio-accent/20 text-studio-accent hover:bg-studio-accent/30 transition-colors"
                      title={dict.savedPlaylistsPanel.loadTitle}
                    >
                      ▶ {dict.savedPlaylistsPanel.load}
                    </button>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onAppendToQueue(pl.id);
                      }}
                      className="text-xs px-2 py-1 rounded bg-studio-info/20 text-studio-info hover:bg-studio-info/30 transition-colors"
                      title={dict.savedPlaylistsPanel.appendTitle}
                    >
                      ➕ {dict.savedPlaylistsPanel.append}
                    </button>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDelete(pl.id, pl.name);
                      }}
                      className="text-xs px-2 py-1 rounded text-studio-text-dim hover:text-studio-danger hover:bg-studio-danger/10 transition-colors"
                      title={dict.savedPlaylistsPanel.deleteTitle}
                    >
                      🗑
                    </button>
                  </div>
                </div>

                {/* Expanded tracks */}
                {expandedId === pl.id && (
                  <div className="bg-studio-surface-2/30">
                    {tracks[pl.id]?.length === 0 ? (
                      <div className="px-8 py-3 text-xs text-studio-text-dim">{dict.savedPlaylistsPanel.emptyPlaylist}</div>
                    ) : (
                      tracks[pl.id]?.map((track) => (
                        <div
                          key={track.id}
                          className={`flex items-center gap-3 px-8 py-1.5 transition-colors group ${
                            track.file_exists === false
                              ? 'bg-red-900/10 hover:bg-red-900/20 opacity-60'
                              : 'hover:bg-studio-surface-2/50'
                          }`}
                        >
                          {/* File existence indicator */}
                          {track.file_exists === false && (
                            <div className="shrink-0 text-red-500" title={dict.savedPlaylistsPanel.missingFile}>
                              ⚠️
                            </div>
                          )}
                          <div className="flex-1 min-w-0">
                            <div className={`text-xs truncate ${track.file_exists === false ? 'text-red-400 line-through' : 'text-studio-text'}`}>
                              {track.title || track.filename}
                            </div>
                            {track.artist && track.artist !== 'Unknown Artist' && (
                              <div className="text-[10px] text-studio-text-dim truncate">{track.artist}</div>
                            )}
                          </div>
                          <div className="text-[10px] text-studio-text-dim font-mono">
                            {formatTime(track.duration)}
                          </div>
                          <button
                            onClick={() => handleRemoveTrack(pl.id, track.id)}
                            className="text-studio-text-dim hover:text-studio-danger opacity-0 group-hover:opacity-100 transition-all text-xs"
                            title={dict.common.delete}
                          >
                            ✕
                          </button>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
