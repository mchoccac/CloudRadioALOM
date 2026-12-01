'use client';

import { useState } from 'react';
import { QueueItem } from '@/lib/types';
import { VoiceTrackerPanel } from './VoiceTrackerPanel';
import { SegueEditorModal } from './SegueEditorModal';
import { HookEditorPanel } from './HookEditorPanel';
import { useToast } from '@/lib/ToastContext';
import { useI18n } from '@/lib/I18nContext';
import { RequirePermission } from '@/lib/RequirePermission';
import { ConfirmDialog } from './ui/ConfirmDialog';
import { ListMusic, Clock, Save, FolderOpen, Shuffle, Trash2, Crosshair, Loader2, Play, SlidersHorizontal, Scissors, X } from 'lucide-react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface Props {
  items: QueueItem[];
  currentIndex: number;
  isPlaying: boolean;
  onRemove: (index: number) => void;
  onReorder: (fromIndex: number, toIndex: number) => void;
  onSelect?: (index: number) => void;
  onSavePlaylist?: () => void;
  onLoadPlaylist?: () => void;
  onShuffle?: () => void;
  onClear?: () => void;
  onDropExternalTrack?: (filepath: string, targetIndex: number) => void;
  onGenerateTeaser?: (startIndex?: number) => void;
  isGeneratingTeaser?: boolean;
}

function formatTime(seconds: number): string {
  if (seconds <= 0) return '00:00';
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
}

export function PlaylistQueue({
  items,
  currentIndex,
  isPlaying,
  onRemove,
  onReorder,
  onSelect,
  onSavePlaylist,
  onLoadPlaylist,
  onShuffle,
  onClear,
  onDropExternalTrack,
  onGenerateTeaser,
  isGeneratingTeaser,
}: Props) {
  const { toast } = useToast();
  const { dict } = useI18n();
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [dragOverIndex, setDragOverIndex] = useState<number | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [segueIndex, setSegueIndex] = useState<number | null>(null);
  const [showMenu, setShowMenu] = useState(false);
  const [activeVtIndex, setActiveVtIndex] = useState<number | null>(null);
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);
  const [queueFilter, setQueueFilter] = useState('');
  const [contextMenu, setContextMenu] = useState<{ index: number; x: number; y: number } | null>(null);
  const [editingHookTrack, setEditingHookTrack] = useState<React.ComponentProps<typeof HookEditorPanel>['track'] | null>(null);

  const handleOpenHookEditor = async (index: number) => {
    const item = items[index];
    if (!item?.filename) return;
    try {
      const res = await fetch(
        `${API_BASE}/api/library/tracks/by-path?filepath=${encodeURIComponent(item.filename)}`
      );
      if (res.ok) {
        const track = await res.json();
        setEditingHookTrack(track);
      } else if (res.status === 404) {
        toast({
          type: 'warning',
          message: dict.playlistQueue.trackNotInLibrary || 'This track is not indexed in the Music Library.',
        });
      } else {
        toast({ type: 'error', message: 'Failed to load track details' });
      }
    } catch {
      toast({ type: 'error', message: 'Failed to load track details' });
    }
  };

  const handleDragStart = (index: number) => {
    setDragIndex(index);
  };

  const handleDragOver = (e: React.DragEvent, index: number) => {
    e.preventDefault();
    if (dragIndex === index) return;
    setDragOverIndex(index);
  };

  const handleDrop = (e: React.DragEvent, index: number) => {
    e.preventDefault();
    if (dragIndex !== null && dragIndex !== index) {
      onReorder(dragIndex, index);
    } else if (dragIndex === null && onDropExternalTrack) {
      const filepath = e.dataTransfer.getData('text/plain');
      if (filepath) {
        onDropExternalTrack(filepath, index);
      }
    }
    setDragIndex(null);
    setDragOverIndex(null);
  };

  const totalRemainingSec = items
    .slice(Math.max(0, currentIndex))
    .reduce((acc, it) => acc + (it.duration || 0), 0);

  const formatTotalDuration = (sec: number) => {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = Math.floor(sec % 60);
    return h > 0
      ? `${h}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`
      : `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  // Cumulative wall-clock ETA per index
  const nowMs = Date.now();
  let cumulativeSec = 0;
  const etaByIndex = items.map((it, idx) => {
    if (idx < currentIndex) return '';
    if (idx === currentIndex) {
      cumulativeSec += it.duration || 0;
      return 'ON AIR';
    }
    const etaStr = new Date(nowMs + cumulativeSec * 1000).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    });
    cumulativeSec += it.duration || 0;
    return etaStr;
  });

  const handleDragEnd = () => {
    setDragIndex(null);
    setDragOverIndex(null);
  };

  const handleVoiceTrackSaved = async (vtId: string) => {
    if (activeVtIndex === null) return;
    try {
      const res = await fetch(`${API_BASE}/api/queue/${activeVtIndex}/voice_track?voice_track_id=${vtId}`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('alom_access_token')}`
        }
      });
      if (!res.ok) throw new Error('Failed to assign');
      window.dispatchEvent(new CustomEvent('voice-track-saved'));
      setActiveVtIndex(null);
    } catch (err) {
      console.error("Failed to assign voice track:", err);
      toast({ type: 'error', message: 'Error assigning voice track to queue' });
    }
  };

  return (
    <div className="panel h-full flex flex-col relative">
      {/* Header with toolbar */}
      <div className="panel-header flex items-center justify-between">
        <span className="flex items-center gap-1.5">
          <ListMusic className="w-3.5 h-3.5 text-studio-accent" strokeWidth={1.75} />
          {dict.playlistQueue.title}
        </span>
        <div className="flex items-center gap-1.5">
          <span className="inline-flex items-center gap-1 text-[11px] font-mono tabular-nums text-studio-text bg-studio-surface px-1.5 py-0.5 rounded border border-studio-border/60" data-testid="queue-total-duration">
            <Clock className="w-3 h-3 text-studio-text-dim" strokeWidth={1.75} />
            {formatTotalDuration(totalRemainingSec)}
          </span>
          <span className="text-[11px] font-normal tabular-nums text-studio-text-dim mr-1">
            {dict.playlistQueue.tracksCount.replace('{count}', String(items.length))}
          </span>

          {/* Toolbar buttons */}
          <div className="flex items-center gap-1">
            {onSavePlaylist && (
              <RequirePermission permission="manage_playlists">
                <button
                  onClick={onSavePlaylist}
                  className="p-1 rounded bg-studio-surface text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10 border border-studio-border/50 transition-colors"
                  title={dict.playlistQueue.savePlaylist}
                >
                  <Save className="w-3.5 h-3.5" strokeWidth={1.75} />
                </button>
              </RequirePermission>
            )}
            {onLoadPlaylist && (
              <RequirePermission permission="edit_queue">
                <button
                  onClick={onLoadPlaylist}
                  className="p-1 rounded bg-studio-surface text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10 border border-studio-border/50 transition-colors"
                  title={dict.playlistQueue.loadPlaylist}
                >
                  <FolderOpen className="w-3.5 h-3.5" strokeWidth={1.75} />
                </button>
              </RequirePermission>
            )}
            {onShuffle && (
              <RequirePermission permission="edit_queue">
                <button
                  onClick={onShuffle}
                  className="p-1 rounded bg-studio-surface text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10 border border-studio-border/50 transition-colors"
                  title={dict.playlistQueue.shuffle}
                >
                  <Shuffle className="w-3.5 h-3.5" strokeWidth={1.75} />
                </button>
              </RequirePermission>
            )}
            {onClear && items.length > 0 && (
              <RequirePermission permission="edit_queue">
                <button
                  onClick={() => setConfirmClearOpen(true)}
                  className="p-1 rounded bg-studio-surface text-studio-text-dim hover:text-studio-danger hover:bg-studio-danger/10 border border-studio-border/50 transition-colors"
                  title={dict.playlistQueue.clearQueue}
                >
                  <Trash2 className="w-3.5 h-3.5" strokeWidth={1.75} />
                </button>
              </RequirePermission>
            )}
            {onGenerateTeaser && (
              <button
                onClick={() => onGenerateTeaser(selectedIndex ?? undefined)}
                disabled={isGeneratingTeaser}
                className={`p-1 rounded border border-studio-border/50 transition-colors ${isGeneratingTeaser
                  ? 'bg-studio-accent/20 text-studio-accent cursor-wait'
                  : 'bg-studio-surface text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10'
                  }`}
                title={dict.playlistQueue.generateTeaser}
              >
                {isGeneratingTeaser ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Crosshair className="w-3.5 h-3.5" strokeWidth={1.75} />}
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Queue Search Filter */}
      {items.length > 0 && (
        <div className="px-3 py-1.5 border-b border-studio-border/50 bg-studio-surface-2/20 shrink-0">
          <input
            type="text"
            value={queueFilter}
            onChange={(e) => setQueueFilter(e.target.value)}
            placeholder="Filter queue..."
            data-testid="queue-search-input"
            className="w-full px-2.5 py-1 text-xs rounded bg-studio-bg border border-studio-border text-studio-text outline-none focus:border-studio-accent"
          />
        </div>
      )}

      {/* Queue items */}
      <div
        className="flex-1 overflow-y-auto"
        tabIndex={0}
        onClick={() => setContextMenu(null)}
        onKeyDown={(e) => {
          if (items.length === 0) return;
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            setSelectedIndex((prev) => (prev === null ? 0 : Math.min(items.length - 1, prev + 1)));
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            setSelectedIndex((prev) => (prev === null ? 0 : Math.max(0, prev - 1)));
          } else if (e.key === 'Enter' && selectedIndex !== null) {
            onSelect?.(selectedIndex);
          } else if (e.key === 'Delete' && selectedIndex !== null) {
            onRemove(selectedIndex);
          }
        }}
      >
        {items.length === 0 ? (
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => handleDrop(e, 0)}
            className="flex items-center justify-center h-full text-studio-text-dim text-sm"
          >
            <div className="text-center">
              <p className="mb-1">{dict.playlistQueue.emptyTitle}</p>
              <p className="text-xs">{dict.playlistQueue.emptySubtitle}</p>
            </div>
          </div>
        ) : (
          <div className="divide-y divide-studio-border/50">
            {items.map((item, index) => {
              if (
                queueFilter.trim() &&
                !`${item.title} ${item.artist} ${item.filename}`.toLowerCase().includes(queueFilter.trim().toLowerCase())
              ) {
                return null;
              }
              const isCurrent = index === currentIndex;
              const isDragging = dragIndex === index;
              const isDragOver = dragOverIndex === index;
              const ftColor = item.color_hex && item.color_hex !== '#FFFFFF' ? item.color_hex : undefined;

              return (
                <div
                  key={item.id}
                  draggable
                  onClick={() => { setSelectedIndex(index); setContextMenu(null); }}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    setSelectedIndex(index);
                    setContextMenu({ index, x: e.clientX, y: e.clientY });
                  }}
                  onDragStart={() => handleDragStart(index)}
                  onDragOver={(e) => handleDragOver(e, index)}
                  onDrop={(e) => handleDrop(e, index)}
                  onDragEnd={handleDragEnd}
                  onDoubleClick={() => onSelect?.(index)}
                  style={ftColor ? { borderLeftWidth: '3px', borderLeftColor: ftColor } : undefined}
                  className={`flex items-center gap-3 px-3 py-1.5 transition-colors cursor-pointer select-none
                    ${isCurrent ? 'bg-studio-surface-2/80 border-l-[3px] border-l-studio-accent' : ''}
                    ${selectedIndex === index && !isCurrent ? 'bg-white/5' : ''}
                    ${isDragging ? 'opacity-50 bg-studio-surface-2' : 'hover:bg-studio-surface-2/60'}
                    ${isDragOver && (dragIndex === null || dragIndex < index) ? 'border-b-2 border-b-studio-accent' : ''}
                    ${isDragOver && dragIndex !== null && dragIndex > index ? 'border-t-2 border-t-studio-accent' : ''}
                  `}
                >
                  {/* Drag Handle */}
                  <div className="text-studio-text-dim cursor-grab active:cursor-grabbing shrink-0">
                    <svg width="12" height="12" viewBox="0 0 12 12" fill="currentColor">
                      <circle cx="4" cy="2" r="1.5" />
                      <circle cx="8" cy="2" r="1.5" />
                      <circle cx="4" cy="6" r="1.5" />
                      <circle cx="8" cy="6" r="1.5" />
                      <circle cx="4" cy="10" r="1.5" />
                      <circle cx="8" cy="10" r="1.5" />
                    </svg>
                  </div>

                  {/* Playing Indicator */}
                  {isCurrent && isPlaying && (
                    <div className="flex gap-[2px] items-end h-4 shrink-0">
                      <div className="w-[3px] bg-studio-accent rounded-full animate-pulse" style={{ height: '60%' }} />
                      <div className="w-[3px] bg-studio-accent rounded-full animate-pulse" style={{ height: '100%', animationDelay: '0.15s' }} />
                      <div className="w-[3px] bg-studio-accent rounded-full animate-pulse" style={{ height: '40%', animationDelay: '0.3s' }} />
                    </div>
                  )}

                  {/* Track Info */}
                  <div className="flex-1 min-w-0">
                    <div className={`text-sm truncate ${isCurrent ? 'text-studio-accent font-medium' : 'text-studio-text'}`}>
                      {item.title || item.filename}
                    </div>
                    {item.artist && (
                      <div className="text-xs text-studio-text-dim truncate">{item.artist}</div>
                    )}
                  </div>

                  {/* Start Time ETA + Duration */}
                  {etaByIndex[index] && (
                    <div className={`text-[10px] font-mono tabular-nums shrink-0 px-1.5 py-0.5 rounded ${isCurrent ? 'bg-studio-accent/15 text-studio-accent font-bold' : 'text-studio-text-dim/80'
                      }`}>
                      {etaByIndex[index]}
                    </div>
                  )}
                  <div className="text-xs text-studio-text-dim font-mono tabular-nums shrink-0">
                    {formatTime(item.duration)}
                  </div>

                  {/* Scheduled Badge */}
                  {item.is_scheduled && (
                    <div className="text-xs px-1.5 py-0.5 rounded bg-studio-info/20 text-studio-info shrink-0">
                      SCHED
                    </div>
                  )}

                  {/* VT Badge + Actions */}
                  {item.voice_track_id && (
                    <div className="flex items-center gap-1 shrink-0">
                      <div className="text-xs px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-400 flex items-center gap-1" title={dict.playlistQueue.vtAttached}>
                        🎤 VT
                      </div>
                      <button
                        onClick={async (e) => {
                          e.stopPropagation();
                          // Remove VT assignment
                          try {
                            const res = await fetch(`${API_BASE}/api/queue/${index}/voice_track`, {
                              method: 'DELETE',
                              headers: {
                                'Authorization': `Bearer ${localStorage.getItem('alom_access_token')}`
                              }
                            });
                            if (!res.ok) throw new Error('Failed to remove VT');
                            window.dispatchEvent(new Event('voice-track-saved'));
                            toast({ type: 'success', message: dict.playlistQueue.vtSyncedToast });
                          } catch (err) {
                            console.error("Failed to remove voice track:", err);
                          }
                        }}
                        className="text-[10px] px-1 py-0.5 rounded text-studio-text-dim hover:text-red-400 hover:bg-red-400/10 transition-colors"
                        title={dict.playlistQueue.removeVt}
                      >
                        🗑️
                      </button>
                      <button
                        onClick={(e) => { e.stopPropagation(); setActiveVtIndex(index); }}
                        className="text-[10px] px-1 py-0.5 rounded text-studio-text-dim hover:text-indigo-400 hover:bg-indigo-400/10 transition-colors"
                        title={dict.playlistQueue.replaceVt}
                      >
                        🔄
                      </button>
                    </div>
                  )}

                  {/* Add VT Button */}
                  {!item.voice_track_id && (
                    <button
                      onClick={(e) => { e.stopPropagation(); setActiveVtIndex(index); }}
                      className="btn-icon p-1 text-studio-text-dim hover:text-indigo-400 shrink-0"
                      title={dict.playlistQueue.addVt}
                    >
                      🎤
                    </button>
                  )}

                  {/* Segue Editor Button */}
                  <button
                    onClick={(e) => { e.stopPropagation(); setSegueIndex(index); }}
                    className="btn-icon p-1 text-studio-text-dim hover:text-studio-accent shrink-0"
                    title={dict.playlistQueue.openSegueEditor}
                  >
                    🎛️
                  </button>

                  {/* Remove Button */}
                  <button
                    onClick={() => onRemove(index)}
                    className="btn-icon p-1 text-studio-text-dim hover:text-studio-danger shrink-0"
                    title={dict.playlistQueue.removeFromQueue}
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M18 6L6 18M6 6l12 12" />
                    </svg>
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Voice Tracker Modal */}
      {activeVtIndex !== null && (
        <div className="absolute inset-0 z-[9999] flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-md shadow-2xl">
            <VoiceTrackerPanel
              onClose={() => setActiveVtIndex(null)}
              onVoiceTrackSaved={handleVoiceTrackSaved}
            />
          </div>
        </div>
      )}

      {/* Visual Segue Editor Modal */}
      {segueIndex !== null && (
        <SegueEditorModal
          queueIndex={segueIndex}
          onClose={() => setSegueIndex(null)}
        />
      )}

      {contextMenu && (
        <div
          className="fixed z-[10000] min-w-[170px] rounded-lg border border-studio-border bg-studio-surface shadow-2xl py-1 text-xs"
          style={{ left: contextMenu.x, top: contextMenu.y }}
          onClick={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            className="w-full flex items-center gap-2 text-left px-3 py-1.5 hover:bg-studio-surface-2 text-studio-text"
            onClick={() => {
              onSelect?.(contextMenu.index);
              setContextMenu(null);
            }}
          >
            <Play className="w-3.5 h-3.5 text-studio-accent" />
            <span>{dict.nowPlaying?.playTitle || 'Play Now'}</span>
          </button>
          <button
            type="button"
            className="w-full flex items-center gap-2 text-left px-3 py-1.5 hover:bg-studio-surface-2 text-studio-text"
            onClick={() => {
              setSegueIndex(contextMenu.index);
              setContextMenu(null);
            }}
          >
            <SlidersHorizontal className="w-3.5 h-3.5 text-studio-text-muted" />
            <span>{dict.playlistQueue.openSegueEditor}</span>
          </button>
          <button
            type="button"
            data-testid="ctx-open-hook-editor"
            className="w-full flex items-center gap-2 text-left px-3 py-1.5 hover:bg-studio-surface-2 text-studio-text"
            onClick={() => {
              const targetIndex = contextMenu.index;
              setContextMenu(null);
              void handleOpenHookEditor(targetIndex);
            }}
          >
            <Scissors className="w-3.5 h-3.5 text-studio-accent" />
            <span>{dict.playlistQueue.openHookEditor || 'Open Hook Editor'}</span>
          </button>
          <button
            type="button"
            className="w-full flex items-center gap-2 text-left px-3 py-1.5 hover:bg-studio-surface-2 text-red-400"
            onClick={() => {
              onRemove(contextMenu.index);
              setContextMenu(null);
            }}
          >
            <X className="w-3.5 h-3.5" />
            <span>{dict.playlistQueue.removeFromQueue}</span>
          </button>
        </div>
      )}

      {editingHookTrack && (
        <HookEditorPanel
          track={editingHookTrack}
          onClose={() => setEditingHookTrack(null)}
          onSaved={() => setEditingHookTrack(null)}
        />
      )}

      <ConfirmDialog
        open={confirmClearOpen}
        title={dict.playlistQueue.clearQueue}
        message={dict.playlistQueue.clearConfirm || 'Are you sure you want to clear the live playback queue?'}
        confirmLabel={dict.common?.confirm || 'Clear'}
        cancelLabel={dict.common?.cancel || 'Cancel'}
        onCancel={() => setConfirmClearOpen(false)}
        onConfirm={() => {
          setConfirmClearOpen(false);
          onClear?.();
        }}
      />
    </div>
  );
}
