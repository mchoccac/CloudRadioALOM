/**
 * Hook for saved playlists API (PostgreSQL).
 * Provides CRUD operations for persistent playlists.
 */

'use client';

import { useState, useCallback } from 'react';
import { SavedPlaylist, PlaylistTrack, QueueItem } from './types';

const API_BASE = 'http://localhost:8000/api/playlists';

export interface LoadPlaylistResult {
  loaded: number;
  failed: number;
  total: number;
  failedTracks: Array<{filename: string; title: string; reason: string}>;
}

interface UsePlaylistsReturn {
  playlists: SavedPlaylist[];
  loading: boolean;
  error: string | null;
  fetchPlaylists: () => Promise<void>;
  createPlaylist: (name: string, description?: string) => Promise<SavedPlaylist | null>;
  deletePlaylist: (id: string) => Promise<boolean>;
  getPlaylistTracks: (id: string) => Promise<PlaylistTrack[]>;
  addTrackToPlaylist: (playlistId: string, track: { filename: string; artist?: string; title?: string; duration?: number }) => Promise<boolean>;
  removeTrackFromPlaylist: (playlistId: string, trackId: string) => Promise<boolean>;
  loadPlaylistToQueue: (playlistId: string, clearExisting?: boolean) => Promise<LoadPlaylistResult>;
  saveQueueAsPlaylist: (name: string, description?: string) => Promise<SavedPlaylist | null>;
  appendQueueToPlaylist: (playlistId: string) => Promise<SavedPlaylist | null>;
  replaceQueueInPlaylist: (playlistId: string) => Promise<SavedPlaylist | null>;
}

export function usePlaylists(): UsePlaylistsReturn {
  const [playlists, setPlaylists] = useState<SavedPlaylist[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchPlaylists = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(API_BASE);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setPlaylists(data.playlists || []);
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error fetching:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  const createPlaylist = useCallback(async (name: string, description = ''): Promise<SavedPlaylist | null> => {
    try {
      const params = new URLSearchParams({ name, description });
      const res = await fetch(`${API_BASE}?${params}`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const playlist = await res.json();
      await fetchPlaylists(); // Refresh list
      return playlist;
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error creating:', err);
      return null;
    }
  }, [fetchPlaylists]);

  const deletePlaylist = useCallback(async (id: string): Promise<boolean> => {
    try {
      const res = await fetch(`${API_BASE}/${id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await fetchPlaylists(); // Refresh list
      return true;
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error deleting:', err);
      return false;
    }
  }, [fetchPlaylists]);

  const getPlaylistTracks = useCallback(async (id: string, checkFiles = true): Promise<PlaylistTrack[]> => {
    try {
      const params = checkFiles ? '?check_files=true' : '';
      const res = await fetch(`${API_BASE}/${id}/tracks${params}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      return data.tracks || [];
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error fetching tracks:', err);
      return [];
    }
  }, []);

  const addTrackToPlaylist = useCallback(async (
    playlistId: string,
    track: { filename: string; artist?: string; title?: string; duration?: number; voice_track_id?: string }
  ): Promise<boolean> => {
    try {
      const params = new URLSearchParams({
        filename: track.filename,
        artist: track.artist || 'Unknown Artist',
        title: track.title || 'Unknown Title',
        duration: String(track.duration || 0),
      });
      if (track.voice_track_id) {
        params.append('voice_track_id', track.voice_track_id);
      }
      const res = await fetch(`${API_BASE}/${playlistId}/tracks?${params}`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return true;
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error adding track:', err);
      return false;
    }
  }, []);

  const removeTrackFromPlaylist = useCallback(async (playlistId: string, trackId: string): Promise<boolean> => {
    try {
      const res = await fetch(`${API_BASE}/${playlistId}/tracks/${trackId}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return true;
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error removing track:', err);
      return false;
    }
  }, []);

  const loadPlaylistToQueue = useCallback(async (playlistId: string, clearExisting = true): Promise<{loaded: number; failed: number; total: number; failedTracks: Array<{filename: string; title: string; reason: string}>}> => {
    try {
      const params = new URLSearchParams({ clear_existing: String(clearExisting) });
      const res = await fetch(`${API_BASE}/${playlistId}/load-to-queue?${params}`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      // 🔥 Forzar recarga del VoiceTrackManager (los VTs ya tienen assigned_artist/title en DB)
      window.dispatchEvent(new CustomEvent('voice-track-saved'));
      return {
        loaded: data.loaded || 0,
        failed: data.failed || 0,
        total: data.total || 0,
        failedTracks: data.failed_tracks || [],
      };
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error loading to queue:', err);
      return { loaded: 0, failed: 0, total: 0, failedTracks: [] };
    }
  }, []);

  const saveQueueAsPlaylist = useCallback(async (name: string, description = ''): Promise<SavedPlaylist | null> => {
    try {
      const params = new URLSearchParams({ name, description });
      const res = await fetch(`${API_BASE}/save-queue?${params}`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const playlist = await res.json();
      await fetchPlaylists(); // Refresh list
      return playlist;
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error saving queue:', err);
      return null;
    }
  }, [fetchPlaylists]);

  const appendQueueToPlaylist = useCallback(async (playlistId: string): Promise<SavedPlaylist | null> => {
    try {
      const res = await fetch(`${API_BASE}/${playlistId}/append-queue`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const playlist = await res.json();
      await fetchPlaylists(); // Refresh list
      return playlist;
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error appending queue:', err);
      return null;
    }
  }, [fetchPlaylists]);

  const replaceQueueInPlaylist = useCallback(async (playlistId: string): Promise<SavedPlaylist | null> => {
    try {
      const res = await fetch(`${API_BASE}/${playlistId}/replace-with-queue`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const playlist = await res.json();
      await fetchPlaylists(); // Refresh list
      return playlist;
    } catch (err: any) {
      setError(err.message);
      console.error('[Playlists] Error replacing playlist:', err);
      return null;
    }
  }, [fetchPlaylists]);

  return {
    playlists,
    loading,
    error,
    fetchPlaylists,
    createPlaylist,
    deletePlaylist,
    getPlaylistTracks,
    addTrackToPlaylist,
    removeTrackFromPlaylist,
    loadPlaylistToQueue,
    saveQueueAsPlaylist,
    appendQueueToPlaylist,
    replaceQueueInPlaylist,
  };
}
