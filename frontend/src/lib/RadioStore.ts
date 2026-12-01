'use client';

import { useSyncExternalStore } from 'react';
import { EMPTY_STATUS, TrackStatus } from './types';

type Listener = () => void;

class RadioExternalStore {
  private status: TrackStatus = EMPTY_STATUS;
  private structuralKey = '';
  private tickListeners = new Set<Listener>();
  private structuralListeners = new Set<Listener>();

  getStatus = (): TrackStatus => this.status;

  private computeStructuralKey(s: TrackStatus): string {
    return JSON.stringify({
      state: s.state,
      is_playing: s.is_playing,
      is_paused: s.is_paused,
      track_name: s.track_name,
      title: s.title,
      artist: s.artist,
      duration: s.duration,
      volume: s.volume,
      engine_state: s.engine_state,
      relay_mode: s.relay_mode,
      relay_status: s.relay_status,
      broadcast_enabled: s.broadcast_enabled,
      current_index: s.current_index,
      queue_position: s.queue_position,
      queue_length: s.queue_length,
      next_track: s.next_track,
      mic_active: s.mic_active,
      queue: s.queue,
    });
  }

  setStatus(next: TrackStatus) {
    this.status = next;
    // Always notify high-frequency 10Hz subscribers (position / VU)
    this.tickListeners.forEach((fn) => fn());

    // Only notify structural subscribers when queue/track/state actually changed
    const nextKey = this.computeStructuralKey(next);
    if (nextKey !== this.structuralKey) {
      this.structuralKey = nextKey;
      this.structuralListeners.forEach((fn) => fn());
    }
  }

  subscribeTick = (listener: Listener) => {
    this.tickListeners.add(listener);
    return () => {
      this.tickListeners.delete(listener);
    };
  };

  subscribeStructural = (listener: Listener) => {
    this.structuralListeners.add(listener);
    return () => {
      this.structuralListeners.delete(listener);
    };
  };
}

export const radioStore = new RadioExternalStore();

/** Subscribe to 10Hz updates (position, vu_level) — use only in NowPlaying / meters. */
export function useRadioTickStatus(): TrackStatus {
  return useSyncExternalStore(
    radioStore.subscribeTick,
    radioStore.getStatus,
    () => EMPTY_STATUS
  );
}

/** Subscribe only to structural changes (track change, queue, play/pause, relay). */
export function useRadioStructuralStatus(): TrackStatus {
  return useSyncExternalStore(
    radioStore.subscribeStructural,
    radioStore.getStatus,
    () => EMPTY_STATUS
  );
}
