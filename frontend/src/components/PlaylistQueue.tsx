'use client';

import { useState } from 'react';
import { QueueItem } from '@/lib/types';
import { VoiceTrackerPanel } from './VoiceTrackerPanel';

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
  onGenerateTeaser,
  isGeneratingTeaser,
}: Props) {
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [dragOverIndex, setDragOverIndex] = useState<number | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [showMenu, setShowMenu] = useState(false);
  const [activeVtIndex, setActiveVtIndex] = useState<number | null>(null);

  const handleDragStart = (index: number) => {
    setDragIndex(index);
  };

  const handleDragOver = (e: React.DragEvent, index: number) => {
    e.preventDefault();
    if (dragIndex === null || dragIndex === index) return;
    setDragOverIndex(index);
  };

  const handleDrop = (e: React.DragEvent, index: number) => {
    e.preventDefault();
    if (dragIndex !== null && dragIndex !== index) {
      onReorder(dragIndex, index);
    }
    setDragIndex(null);
    setDragOverIndex(null);
  };

  const handleDragEnd = () => {
    setDragIndex(null);
    setDragOverIndex(null);
  };

  const handleVoiceTrackSaved = async (vtId: string) => {
    if (activeVtIndex === null) return;
    try {
      const res = await fetch(`http://localhost:8000/api/queue/${activeVtIndex}/voice_track?voice_track_id=${vtId}`, {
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
      alert("Error assigning voice track to queue");
    }
  };

  return (
    <div className="panel h-full flex flex-col relative">
      {/* Header with toolbar */}
      <div className="panel-header flex items-center justify-between">
        <span>▶️ PLAYLIST</span>
        <div className="flex items-center gap-1">
          <span className="text-xs font-normal text-studio-text-dim mr-1">
            {items.length} tracks
          </span>
          
          {/* Toolbar buttons */}
          <div className="flex items-center gap-1">
            {onSavePlaylist && (
              <button
                onClick={onSavePlaylist}
                className="text-[10px] px-1.5 py-0.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10 transition-colors"
                title="Save playlist"
              >
                💾
              </button>
            )}
            {onLoadPlaylist && (
              <button
                onClick={onLoadPlaylist}
                className="text-[10px] px-1.5 py-0.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10 transition-colors"
                title="Load playlist"
              >
                📂
              </button>
            )}
            {onShuffle && (
              <button
                onClick={onShuffle}
                className="text-[10px] px-1.5 py-0.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10 transition-colors"
                title="Shuffle"
              >
                🔀
              </button>
            )}
            {onClear && items.length > 0 && (
              <button
                onClick={onClear}
                className="text-[10px] px-1.5 py-0.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-danger hover:bg-studio-danger/10 transition-colors"
                title="Clear queue"
              >
                🗑
              </button>
            )}
            {onGenerateTeaser && (
              <button
                onClick={() => onGenerateTeaser(selectedIndex ?? undefined)}
                disabled={isGeneratingTeaser}
                className={`text-[10px] px-1.5 py-0.5 rounded transition-colors ${
                  isGeneratingTeaser
                    ? 'bg-studio-accent/20 text-studio-accent cursor-wait'
                    : 'bg-studio-surface-2 text-studio-text-dim hover:text-studio-accent hover:bg-studio-accent/10'
                }`}
                title="Generate Teaser"
              >
                {isGeneratingTeaser ? '⏳' : '🎯'}
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Queue items */}
      <div className="flex-1 overflow-y-auto">
        {items.length === 0 ? (
          <div className="flex items-center justify-center h-full text-studio-text-dim text-sm">
            <div className="text-center">
              <p className="mb-1">Queue is empty</p>
              <p className="text-xs">Add tracks from the Library tab</p>
            </div>
          </div>
        ) : (
          <div className="divide-y divide-studio-border/50">
            {items.map((item, index) => {
              const isCurrent = index === currentIndex;
              const isDragging = dragIndex === index;
              const isDragOver = dragOverIndex === index;

              return (
                <div
                  key={item.id}
                  draggable
                  onClick={() => setSelectedIndex(index)}
                  onDragStart={() => handleDragStart(index)}
                  onDragOver={(e) => handleDragOver(e, index)}
                  onDrop={(e) => handleDrop(e, index)}
                  onDragEnd={handleDragEnd}
                  onDoubleClick={() => onSelect?.(index)}
                  className={`flex items-center gap-3 px-3 py-2 transition-colors cursor-pointer select-none
                    ${isCurrent ? 'bg-studio-accent/10 border-l-2 border-l-studio-accent' : ''}
                    ${selectedIndex === index && !isCurrent ? 'bg-white/5' : ''}
                    ${isDragging ? 'opacity-50 bg-studio-surface-2' : 'hover:bg-studio-surface-2'}
                    ${isDragOver && dragIndex !== null && dragIndex < index ? 'border-b-2 border-b-studio-accent' : ''}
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

                  {/* Duration */}
                  <div className="text-xs text-studio-text-dim font-mono shrink-0">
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
                      <div className="text-xs px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-400 flex items-center gap-1" title="Voice Track attached">
                        🎤 VT
                      </div>
                      <button
                        onClick={async (e) => {
                          e.stopPropagation();
                          // Remove VT assignment
                          try {
                            const res = await fetch(`http://localhost:8000/api/queue/${index}/voice_track`, {
                              method: 'DELETE',
                              headers: {
                                'Authorization': `Bearer ${localStorage.getItem('alom_access_token')}`
                              }
                            });
                            if (!res.ok) throw new Error('Failed to remove VT');
                          } catch (err) {
                            console.error("Failed to remove voice track:", err);
                          }
                        }}
                        className="text-[10px] px-1 py-0.5 rounded text-studio-text-dim hover:text-red-400 hover:bg-red-400/10 transition-colors"
                        title="Remove Voice Track"
                      >
                        🗑️
                      </button>
                      <button
                        onClick={(e) => { e.stopPropagation(); setActiveVtIndex(index); }}
                        className="text-[10px] px-1 py-0.5 rounded text-studio-text-dim hover:text-indigo-400 hover:bg-indigo-400/10 transition-colors"
                        title="Replace Voice Track"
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
                      title="Add Voice Track"
                    >
                      🎤
                    </button>
                  )}

                  {/* Remove Button */}
                  <button
                    onClick={() => onRemove(index)}
                    className="btn-icon p-1 text-studio-text-dim hover:text-studio-danger shrink-0"
                    title="Remove from queue"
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
    </div>
  );
}
