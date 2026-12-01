'use client';

import { useEffect, useState } from 'react';
import { useI18n } from '@/lib/I18nContext';
import { useToast } from '@/lib/ToastContext';
import { usePlaylists } from '@/lib/usePlaylists';

export interface TrackForPlaylist {
  filepath: string;
  filename: string;
  artist: string;
  title: string;
  duration: number;
}

interface SavePlaylistModalProps {
  open: boolean;
  onClose: () => void;
  trackToAdd?: TrackForPlaylist | null;
  onSaved?: (mode: 'new' | 'existing') => void;
}

export function SavePlaylistModal({
  open,
  onClose,
  trackToAdd,
  onSaved,
}: SavePlaylistModalProps) {
  const { dict, t } = useI18n();
  const { toast } = useToast();
  const playlists = usePlaylists();

  const [saveMode, setSaveMode] = useState<'new' | 'existing'>('new');
  const [savePlaylistName, setSavePlaylistName] = useState('');
  const [selectedPlaylistId, setSelectedPlaylistId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSaveMode('new');
    setSavePlaylistName('');
    setSelectedPlaylistId(null);
    void playlists.fetchPlaylists();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  if (!open) return null;

  const handleConfirm = async (action: 'append' | 'replace') => {
    if (submitting) return;
    setSubmitting(true);
    try {
      if (trackToAdd) {
        if (saveMode === 'new') {
          const trimmed = savePlaylistName.trim();
          if (!trimmed) return;
          const created = await playlists.createPlaylist(trimmed);
          if (!created) return;
          const ok = await playlists.addTrackToPlaylist(created.id, {
            filename: trackToAdd.filepath || trackToAdd.filename,
            artist: trackToAdd.artist,
            title: trackToAdd.title,
            duration: trackToAdd.duration,
          });
          if (ok) {
            await playlists.fetchPlaylists();
            toast({
              type: 'success',
              message: t(
                dict.saveDialog.trackAddedToPlaylist || 'Track added to playlist "{name}"',
                { name: trimmed }
              ),
            });
          }
        } else {
          if (!selectedPlaylistId) return;
          const targetPl = playlists.playlists.find((p) => p.id === selectedPlaylistId);
          const ok = await playlists.addTrackToPlaylist(selectedPlaylistId, {
            filename: trackToAdd.filepath || trackToAdd.filename,
            artist: trackToAdd.artist,
            title: trackToAdd.title,
            duration: trackToAdd.duration,
          });
          if (ok) {
            await playlists.fetchPlaylists();
            toast({
              type: 'success',
              message: t(
                dict.saveDialog.trackAddedToPlaylist || 'Track added to playlist "{name}"',
                { name: targetPl?.name || '' }
              ),
            });
          }
        }
      } else {
        if (saveMode === 'new') {
          const trimmed = savePlaylistName.trim();
          if (!trimmed) return;
          await playlists.saveQueueAsPlaylist(trimmed);
        } else {
          if (!selectedPlaylistId) return;
          if (action === 'append') {
            await playlists.appendQueueToPlaylist(selectedPlaylistId);
          } else {
            await playlists.replaceQueueInPlaylist(selectedPlaylistId);
          }
        }
      }

      onSaved?.(saveMode);
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60"
      onClick={onClose}
    >
      <div
        className="bg-studio-surface border border-studio-border rounded-lg shadow-2xl p-6 w-[420px] max-h-[80vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 className="text-lg font-semibold text-studio-text mb-2">
          💾 {dict.saveDialog.title}
        </h3>
        {trackToAdd && (
          <p className="text-xs text-studio-text-dim mb-3 truncate">
            {trackToAdd.artist ? `${trackToAdd.artist} — ${trackToAdd.title}` : trackToAdd.title || trackToAdd.filename}
          </p>
        )}

        {/* Mode selector */}
        <div className="flex gap-2 mb-4">
          <button
            type="button"
            onClick={() => {
              setSaveMode('new');
              setSelectedPlaylistId(null);
            }}
            className={`flex-1 text-xs font-semibold px-3 py-2 rounded transition-all ${
              saveMode === 'new'
                ? 'bg-studio-accent/20 text-studio-accent border border-studio-accent/40'
                : 'bg-studio-surface-2 text-studio-text-dim hover:text-studio-text border border-transparent'
            }`}
          >
            ✨ {dict.saveDialog.createNew}
          </button>
          <button
            type="button"
            onClick={() => {
              setSaveMode('existing');
              setSavePlaylistName('');
            }}
            className={`flex-1 text-xs font-semibold px-3 py-2 rounded transition-all ${
              saveMode === 'existing'
                ? 'bg-studio-accent/20 text-studio-accent border border-studio-accent/40'
                : 'bg-studio-surface-2 text-studio-text-dim hover:text-studio-text border border-transparent'
            }`}
          >
            📋 {dict.saveDialog.addToExisting}
          </button>
        </div>

        {/* New playlist form */}
        {saveMode === 'new' && (
          <div className="mb-4">
            <input
              type="text"
              value={savePlaylistName}
              onChange={(e) => setSavePlaylistName(e.target.value)}
              placeholder={dict.saveDialog.namePlaceholder}
              className="w-full bg-studio-bg border border-studio-border rounded px-3 py-2 text-sm text-studio-text"
              onKeyDown={(e) => e.key === 'Enter' && void handleConfirm('append')}
              autoFocus
            />
          </div>
        )}

        {/* Existing playlists list */}
        {saveMode === 'existing' && (
          <div className="flex-1 overflow-y-auto mb-4 max-h-[300px] space-y-1">
            {playlists.loading ? (
              <div className="text-center text-studio-text-dim text-sm py-4">
                {dict.saveDialog.loadingPlaylists}
              </div>
            ) : playlists.playlists.length === 0 ? (
              <div className="text-center text-studio-text-dim text-sm py-4">
                {dict.saveDialog.noPlaylists}
              </div>
            ) : (
              playlists.playlists.map((pl) => (
                <button
                  key={pl.id}
                  type="button"
                  onClick={() => setSelectedPlaylistId(pl.id)}
                  className={`w-full flex items-center gap-3 px-3 py-2.5 rounded text-left transition-all ${
                    selectedPlaylistId === pl.id
                      ? 'bg-studio-accent/15 border border-studio-accent/40'
                      : 'bg-studio-surface-2/50 border border-transparent hover:bg-studio-surface-2'
                  }`}
                >
                  <div
                    className={`w-4 h-4 rounded-full border-2 flex items-center justify-center shrink-0 ${
                      selectedPlaylistId === pl.id
                        ? 'border-studio-accent'
                        : 'border-studio-text-dim/30'
                    }`}
                  >
                    {selectedPlaylistId === pl.id && (
                      <div className="w-2 h-2 rounded-full bg-studio-accent" />
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm text-studio-text truncate">
                      {pl.is_favorite && '⭐ '}
                      {pl.name}
                    </div>
                    <div className="text-[10px] text-studio-text-dim">
                      {dict.saveDialog.tracksCount.replace('{count}', String(pl.track_count))}
                    </div>
                  </div>
                </button>
              ))
            )}
          </div>
        )}

        {/* Action buttons */}
        <div className="flex justify-end gap-3 pt-3 border-t border-studio-border">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-sm text-studio-text-dim hover:text-studio-text transition-colors"
          >
            {dict.saveDialog.cancel}
          </button>
          {saveMode === 'new' ? (
            <button
              type="button"
              onClick={() => void handleConfirm('append')}
              disabled={!savePlaylistName.trim() || submitting}
              className="px-4 py-2 text-sm bg-studio-accent text-white rounded hover:bg-studio-accent/80 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
            >
              ✨ {dict.saveDialog.createAndSave}
            </button>
          ) : (
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => void handleConfirm('append')}
                disabled={!selectedPlaylistId || submitting}
                className="px-4 py-2 text-sm bg-studio-info/20 text-studio-info rounded hover:bg-studio-info/30 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              >
                📋 {dict.saveDialog.append}
              </button>
              {!trackToAdd && (
                <button
                  type="button"
                  onClick={() => void handleConfirm('replace')}
                  disabled={!selectedPlaylistId || submitting}
                  className="px-4 py-2 text-sm bg-studio-warning/20 text-studio-warning rounded hover:bg-studio-warning/30 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  🔄 {dict.saveDialog.replace}
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
