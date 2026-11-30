/**
 * Cloud Radio ALOM - TypeScript type definitions
 */

/** Current playback status from WebSocket (10Hz) */
export interface TrackStatus {
  track_name: string;
  artist: string;
  title: string;
  duration: number;
  position: number;
  volume: number;
  is_playing: boolean;
  is_paused: boolean;
  state: string;
  engine_state: string;
  relay_mode: string;
  relay_status: string;
  broadcast_enabled?: boolean;
  vu_level: number;
  vu_left?: number;
  vu_right?: number;
  clip_detected?: boolean;
  momentary_lufs?: number;
  active_carts?: string[];
  queue_position: number;
  queue_length: number;
  current_index: number;
  next_track: string;
  queue: QueueItem[];
  timestamp: number;
}

/** A track in the playlist queue */
export interface QueueItem {
  id: string;
  filename: string;
  artist: string;
  title: string;
  duration: number;
  is_scheduled: boolean;
  voice_track_id?: string;
  file_type?: string;
  color_hex?: string;
  intro_ms?: number;
}

/** A cart wall cell */
export interface CartCell {
  id: string;
  name: string;
  filename: string;
  color: string;
  key: string;
}

/** A scheduled event (from backend API) */
export interface SchedulerEvent {
  id: string;
  name: string;
  action: string;
  filename?: string;
  hour: number;
  minute: number;
  second: number;
  days_of_week: string;
  scheduled_at?: string;  // ISO datetime for one-time events
  end_date?: string;      // ISO date
  intro_file?: string;
  outro_file?: string;
  repeat_interval_min?: number;
  repeat_count?: number;
  enabled: boolean;
  overlay: boolean;
  insert_position: string;
  run_immediately: boolean;
  pause_playlist: boolean;
  playlist_volume?: number;
  shuffle_before_insert: boolean;
  do_not_run_if_stopped: boolean;
  expiration_date?: string;
  expiration_action: string;
  trigger_type: string;       // "time" | "dtmf"
  dtmf_enabled: boolean;
  dtmf_sequence: string;
  dtmf_only: boolean;
  sort_order?: number;
  created_at: string;
  updated_at: string;
}

/** Audio file info from backend */
export interface AudioFile {
  filename: string;
  name: string;
  extension: string;
  size: number;
}

/** WebSocket message types */
export type WsAction =
  | 'play'
  | 'pause'
  | 'stop'
  | 'next'
  | 'prev'
  | 'set_volume'
  | 'add_to_queue'
  | 'remove_from_queue'
  | 'reorder_queue'
  | 'jump_to_queue'
  | 'seek'
  | 'cart_play'
  | 'cart_stop'
  | 'mic_on'
  | 'mic_off'
  | 'ping';

export interface WsMessage {
  action: WsAction;
  [key: string]: unknown;
}

/** A saved playlist (from PostgreSQL) */
export interface SavedPlaylist {
  id: string;
  name: string;
  description: string;
  is_favorite: boolean;
  is_smart?: boolean;
  rules?: Record<string, any> | null;
  track_count: number;
  total_duration: number;
  created_at: string;
  updated_at: string;
}

/** A track within a saved playlist */
export interface PlaylistTrack {
  id: string;
  playlist_id: string;
  position: number;
  filename: string;
  artist: string;
  title: string;
  duration: number;
  file_exists?: boolean;
}

/** Default empty status */
export const EMPTY_STATUS: TrackStatus = {
  track_name: 'No Track Loaded',
  artist: '',
  title: '',
  duration: 0,
  position: 0,
  volume: 0.8,
  is_playing: false,
  is_paused: false,
  state: 'stopped',
  engine_state: 'LOCAL_MODE',
  relay_mode: 'NONE',
  relay_status: 'INACTIVE',
  vu_level: -60,
  queue_position: 0,
  queue_length: 0,
  current_index: -1,
  next_track: '',
  queue: [],
  timestamp: Date.now(),
};

/** Auto-DJ Settings Payload */
export interface AutoDJSettings {
  enabled: boolean;
  clock: string[];
  min_queue_size: number;
}

/** Auto-DJ Status Response */
export interface AutoDJStatus {
  enabled: boolean;
  clock: string[];
  current_clock_index: number;
  current_category: string;
  min_queue_size: number;
  current_queue_len: number;
}

/** A registered RSS feed (from backend /api/rss) */
export interface RssFeed {
  id: string;
  name: string;
  url: string;
  target_event_id: string | null;
  enabled: boolean;
  check_interval_minutes: number;
  last_fetched_item_guid: string | null;
  last_fetch_status: 'success' | 'error' | null;
  last_fetch_error: string | null;
  last_fetch_at: string | null;
  file_type: 'News' | 'Podcast';
  current_filepath: string | null;
  created_at: string;
  updated_at: string;
}

/** Form data for creating/editing an RSS feed */
export interface RssFeedFormData {
  name: string;
  url: string;
  target_event_id: string | null;
  enabled: boolean;
  check_interval_minutes: number;
  file_type: 'News' | 'Podcast';
}

/** Response from POST /api/rss/{id}/check-now */
export interface RssFeedCheckResponse {
  feed_id: string;
  feed_name: string;
  status: string;
  message: string;
  new_episode: boolean;
  downloaded_file: string | null;
}
