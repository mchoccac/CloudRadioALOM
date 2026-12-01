'use client';

import { useState, useEffect, useCallback } from 'react';
import { useRadioWebSocket } from '../lib/useRadioWebSocket';
import { useAudioStream } from '../lib/useAudioStream';
import { usePlaylists } from '../lib/usePlaylists';
import { useStudioController } from '../lib/useStudioController';
import { useAuth } from '../lib/AuthContext';
import { useI18n } from '../lib/I18nContext';
import { useSettings } from '../lib/SettingsContext';
import { useToast } from '../lib/ToastContext';
import { RequirePermission } from '../lib/RequirePermission';
import { StudioUtilityBar } from '../components/StudioUtilityBar';
import { StationSwitcher } from '../components/StationSwitcher';
import { GettingStartedTour } from '../components/GettingStartedTour';

import { NowPlaying } from '../components/NowPlaying';
import { PlaylistQueue } from '../components/PlaylistQueue';
import { CartWall } from '../components/CartWall';
import { VoiceTrackManager } from '../components/VoiceTrackManager';
import { TeaserPanel } from '../components/TeaserPanel';
import { AuxPlayersPanel } from '../components/AuxPlayersPanel';
import { SongRequestsPanel } from '../components/SongRequestsPanel';
import { SchedulerPanel } from '../components/SchedulerPanel';
import { VolumeControl } from '../components/VolumeControl';
import { ConnectionIndicator } from '../components/ConnectionIndicator';
import { MusicLibraryPanel } from '../components/MusicLibraryPanel';
import { SavedPlaylistsPanel } from '../components/SavedPlaylistsPanel';
import { ResizablePanel } from '../components/layout/ResizablePanel';
import { Popover } from '../components/ui/Popover';
import { Drawer } from '../components/ui/Drawer';
import { CrossfadePanel } from '../components/settings/CrossfadePanel';
import { MicrophonePanel } from '../components/settings/MicrophonePanel';
import { LibrarySettingsPanel } from '../components/settings/LibrarySettingsPanel';
import { SilenceDetectorPanel } from '../components/settings/SilenceDetectorPanel';
import { FxPanel } from '../components/settings/FxPanel';
import AutoDjPanel from '../components/settings/AutoDjPanel';
import AdSchedulerPanel from '../components/settings/AdSchedulerPanel';
import BroadcastPanel from '../components/settings/BroadcastPanel';
import { ReportsAndAuditPanel } from '../components/settings/ReportsAndAuditPanel';
import { StreamArchivePanel } from '../components/settings/StreamArchivePanel';
import { MicrophoneButton } from '../components/MicrophoneButton';
import { WaveformSettingsPanel } from '../components/settings/WaveformSettingsPanel';
import { TimeTempPanel } from '../components/settings/TimeTempPanel';
import RssFeedsSettingsPanel from '../components/settings/RssFeedsSettingsPanel';
import NetworkRelayPanel from '../components/settings/NetworkRelayPanel';
import { ControllerSettingsPanel } from '../components/settings/ControllerSettingsPanel';
import { TroubleshootingPanel } from '../components/settings/TroubleshootingPanel';
import { LockScreen } from '../components/LockScreen';
import { LoginScreen } from '../components/LoginScreen';
import { AdminPanel } from '../components/AdminPanel';
import {
  Settings as SettingsIcon,
  Radio as RadioIcon,
  ListMusic,
  Library,
  FolderHeart,
  LogOut,
  Lock,
  Shield,
  Sliders,
  Mic,
  VolumeX,
  AudioWaveform,
  RadioTower,
  Globe,
  Disc,
  Bot,
  Megaphone,
  Clock,
  Rss,
  Database,
  Gamepad2,
  BarChart3,
  Wrench,
  CalendarClock,
  Headphones,
  Inbox,
  Flame,
  Columns2,
} from 'lucide-react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type CenterTab = 'playlist' | 'library' | 'saved';
type RightTab = 'scheduler' | 'voicetrack' | 'teaser' | 'aux' | 'requests';

export default function Home() {
  const [rightTab, setRightTab] = useState<RightTab>('scheduler');
  const { dict, t } = useI18n();
  const { setTourCompleted } = useSettings();
  const { toast } = useToast();
  const [tourOpen, setTourOpen] = useState(false);

  const radio = useRadioWebSocket();
  const audioStream = useAudioStream();
  const playlists = usePlaylists();

  const handleControllerAction = useCallback((action: string) => {
    if (action === 'play_pause') {
      if (radio.status.state === 'playing') {
        radio.send({ action: 'pause' });
      } else {
        radio.send({ action: 'play' });
      }
    } else if (action === 'next') {
      radio.send({ action: 'next' });
    } else if (action === 'stop') {
      radio.send({ action: 'stop' });
    } else if (action === 'mic_toggle') {
      radio.send({ action: radio.status.mic_active ? 'mic_off' : 'mic_on' });
    } else if (action.startsWith('cart_')) {
      const slot = parseInt(action.replace('cart_', ''), 10);
      if (!Number.isNaN(slot)) {
        fetch(`${API_BASE}/api/cartwall/play/${slot - 1}`, { method: 'POST' }).catch(() => { });
      }
    }
  }, [radio]);

  useStudioController(handleControllerAction);

  // Client-only clock to avoid hydration mismatch
  const [time, setTime] = useState<string>('');

  useEffect(() => {
    const updateTime = () => setTime(
      new Date().toLocaleTimeString('en-US', { hour12: false })
    );
    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, []);

  // Center panel tab state & Workspace Split mode (persisted in localStorage)
  const [centerTab, setCenterTab] = useState<CenterTab>('playlist');
  const [splitWorkspace, setSplitWorkspace] = useState<boolean>(() => {
    if (typeof window !== 'undefined') {
      return localStorage.getItem('alom_split_workspace') === '1';
    }
    return false;
  });

  useEffect(() => {
    if (typeof window !== 'undefined') {
      localStorage.setItem('alom_split_workspace', splitWorkspace ? '1' : '0');
    }
  }, [splitWorkspace]);

  // Collapse state for side panels
  const [cartwallCollapsed, setCartwallCollapsed] = useState(false);
  const [schedulerCollapsed, setSchedulerCollapsed] = useState(false);

  // Load UI settings on mount
  useEffect(() => {
    fetch(`${API_BASE}/api/settings/ui`)
      .then(res => res.json())
      .then(data => {
        setCartwallCollapsed(data.cartwall_collapsed ?? false);
        setSchedulerCollapsed(data.scheduler_collapsed ?? false);
      })
      .catch(() => { });
  }, []);

  const handleToggleCartwall = useCallback(() => {
    const newVal = !cartwallCollapsed;
    setCartwallCollapsed(newVal);
    fetch(`${API_BASE}/api/settings/ui`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cartwall_collapsed: newVal }),
    }).catch(() => { });
  }, [cartwallCollapsed]);

  const handleToggleScheduler = useCallback(() => {
    const newVal = !schedulerCollapsed;
    setSchedulerCollapsed(newVal);
    fetch(`${API_BASE}/api/settings/ui`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scheduler_collapsed: newVal }),
    }).catch(() => { });
  }, [schedulerCollapsed]);

  // Settings drawer state
  const [settingsDrawerOpen, setSettingsDrawerOpen] = useState(false);
  const [settingsPanel, setSettingsPanel] = useState<'crossfade' | 'microphone' | 'library' | 'silence' | 'fx' | 'waveform' | 'autodj' | 'ads' | 'reports' | 'archive' | 'broadcast' | 'timetemp' | 'rss' | 'relay' | 'controllers' | 'troubleshooting'>('crossfade');

  // Admin panel drawer state
  const [adminDrawerOpen, setAdminDrawerOpen] = useState(false);

  // Save playlist dialog
  const [showSaveDialog, setShowSaveDialog] = useState(false);
  const [savedPlaylistsRefreshKey, setSavedPlaylistsRefreshKey] = useState(0);
  const [saveMode, setSaveMode] = useState<'new' | 'existing'>('new');
  const [savePlaylistName, setSavePlaylistName] = useState('');
  const [selectedPlaylistId, setSelectedPlaylistId] = useState<string | null>(null);

  const handleSavePlaylist = useCallback(async () => {
    // Fetch playlists first so the dialog shows them
    await playlists.fetchPlaylists();
    setShowSaveDialog(true);
    setSaveMode('new');
    setSavePlaylistName('');
    setSelectedPlaylistId(null);
  }, [playlists]);

  const handleConfirmSave = useCallback(async (action: 'append' | 'replace') => {
    if (saveMode === 'new') {
      if (!savePlaylistName.trim()) return;
      await playlists.saveQueueAsPlaylist(savePlaylistName.trim());
    } else {
      if (!selectedPlaylistId) return;
      if (action === 'append') {
        await playlists.appendQueueToPlaylist(selectedPlaylistId);
      } else {
        await playlists.replaceQueueInPlaylist(selectedPlaylistId);
      }
    }
    setShowSaveDialog(false);
    setSavePlaylistName('');
    setSelectedPlaylistId(null);
    setSavedPlaylistsRefreshKey(k => k + 1);
    setCenterTab('saved');
  }, [saveMode, savePlaylistName, selectedPlaylistId, playlists]);

  const handleLoadPlaylist = useCallback(() => {
    setCenterTab('saved');
  }, []);

  const handleLoadToQueue = useCallback(async (playlistId: string) => {
    const result = await playlists.loadPlaylistToQueue(playlistId, true);
    if (result.loaded > 0) {
      setCenterTab('playlist');
    }
    if (result.failed > 0) {
      const failedNames = result.failedTracks.map(t => `  • ${t.title || t.filename} (${t.reason})`).join('\n');
      const msg = t(dict.toasts.playlistPartialBody, {
        loaded: result.loaded,
        total: result.total,
        failed: result.failed,
        names: failedNames,
      });
      toast({ type: 'warning', title: dict.toasts.playlistPartialTitle, message: msg, durationMs: 9000 });
    }
  }, [playlists, toast, dict, t]);

  const handleAppendToQueue = useCallback(async (playlistId: string) => {
    const result = await playlists.loadPlaylistToQueue(playlistId, false);
    if (result.loaded > 0) {
      setCenterTab('playlist');
    }
    if (result.failed > 0) {
      const failedNames = result.failedTracks.map(t => `  • ${t.title || t.filename} (${t.reason})`).join('\n');
      const msg = t(dict.toasts.playlistPartialBody, {
        loaded: result.loaded,
        total: result.total,
        failed: result.failed,
        names: failedNames,
      });
      toast({ type: 'warning', title: dict.toasts.playlistPartialTitle, message: msg, durationMs: 9000 });
    }
  }, [playlists, toast, dict, t]);

  const handleShuffle = useCallback(() => {
    fetch(`${API_BASE}/api/queue/shuffle`, { method: 'POST' })
      .catch(err => console.error('Error shuffling queue:', err));
  }, []);

  const handleClear = useCallback(() => {
    fetch(`${API_BASE}/api/queue/clear`, { method: 'POST' })
      .catch(err => console.error('Error clearing queue:', err));
  }, []);

  const [isGeneratingTeaser, setIsGeneratingTeaser] = useState(false);
  const [forceShowLogin, setForceShowLogin] = useState(false);
  const { user, lock, logout, authenticated, authRequired, loading, hasPermission } = useAuth();

  const handleGenerateTeaser = useCallback(async (startIndex?: number) => {
    if (isGeneratingTeaser) return;
    setIsGeneratingTeaser(true);
    try {
      let url = `${API_BASE}/api/auto-dj/generate-teaser`;
      if (typeof startIndex === 'number') {
        url += `?start_index=${startIndex}`;
      }
      const res = await fetch(url, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('alom_access_token')}`
        }
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Failed to generate teaser');
      }
      const data = await res.json();
      console.log('Teaser generated:', data);
    } catch (err) {
      console.error('Error generating teaser:', err);
      toast({ type: 'error', message: t(dict.toasts.teaserError, { error: err instanceof Error ? err.message : 'Unknown error' }) });
    } finally {
      setIsGeneratingTeaser(false);
    }
  }, [isGeneratingTeaser, toast]);

  // While auth status is loading, show nothing (prevents flash of content)
  if (loading) {
    return <div className="h-screen w-screen bg-studio-bg" />;
  }

  // If auth is required and user is not authenticated, show only the login screen
  if (authRequired && !authenticated) {
    return (
      <div className="h-screen w-screen bg-studio-bg">
        <LoginScreen forceShow={true} />
      </div>
    );
  }

  return (
    <div className="h-screen w-screen flex flex-col bg-studio-bg text-studio-text overflow-hidden">
      {/* Login Screen overlay */}
      <LoginScreen forceShow={forceShowLogin} />

      {/* Lock Screen overlay */}
      <LockScreen />

      {/* Guided Getting Started Tour */}
      <GettingStartedTour
        open={tourOpen}
        onPrepareStep={(stepIndex) => {
          if (stepIndex === 1) setCenterTab('playlist');
          if (stepIndex === 2) setCartwallCollapsed(false);
          if (stepIndex === 3) setCenterTab('library');
          if (stepIndex === 4) setSchedulerCollapsed(false);
        }}
        onClose={(completed) => {
          setTourOpen(false);
          if (completed) setTourCompleted(true);
        }}
      />

      {/* Top Bar */}
      <header className="h-12 flex items-center justify-between px-4 bg-studio-surface border-b border-studio-border shrink-0 z-[100]">
        <div className="flex items-center gap-3">
          <div className="flex items-center justify-center w-7 h-7 rounded-md bg-studio-surface-2 border border-studio-border">
            <RadioIcon className="w-4 h-4 text-studio-accent" strokeWidth={1.75} />
          </div>
          <h1 className="text-sm font-bold text-studio-text tracking-wider uppercase">
            Cloud <span className="text-studio-accent">Radio ALOM</span>
          </h1>
          {radio.status.broadcast_enabled && (
            <div className="px-2 py-0.5 bg-red-500/15 text-red-400 border border-red-500/30 rounded text-[10px] font-bold tracking-widest">
              {dict.header.onAir}
            </div>
          )}
          <div className="ml-1 pl-3 border-l border-studio-border">
            <ConnectionIndicator connected={radio.connected} />
          </div>
          <StationSwitcher />
        </div>

        <div className="flex items-center gap-2.5">
          <StudioUtilityBar
            onOpenTour={() => setTourOpen(true)}
            panelsCollapsed={cartwallCollapsed && schedulerCollapsed}
            onTogglePanels={() => {
              const next = !(cartwallCollapsed && schedulerCollapsed);
              setCartwallCollapsed(next);
              setSchedulerCollapsed(next);
            }}
          />
          <VolumeControl
            volume={radio.status.volume}
            onChange={radio.setVolume}
          />
          {time && (
            <div className="text-sm text-studio-text font-mono font-semibold tabular-nums tracking-wider bg-studio-surface-2/80 px-2.5 py-1 rounded-md border border-studio-border">
              {time}
            </div>
          )}

          {/* Admin Panel Button */}
          {authenticated && (hasPermission('manage_users') || hasPermission('edit_settings')) && (
            <button
              onClick={() => setAdminDrawerOpen(true)}
              className="w-8 h-8 flex items-center justify-center text-studio-text-dim hover:text-studio-text transition-colors rounded-md hover:bg-studio-surface-2"
              title={dict.header.adminPanel}
            >
              <Shield className="w-4 h-4" strokeWidth={1.75} />
            </button>
          )}

          {/* Settings Button (opens grouped Settings Drawer) */}
          <button
            data-tour="settings-menu"
            onClick={() => setSettingsDrawerOpen(true)}
            className="w-8 h-8 flex items-center justify-center text-studio-text-dim hover:text-studio-text transition-colors rounded-md hover:bg-studio-surface-2"
            title={dict.header.settings}
          >
            <SettingsIcon className="w-4 h-4" strokeWidth={1.75} />
          </button>

          {/* Login / Lock / Logout buttons */}
          {authenticated ? (
            <>
              <button
                onClick={lock}
                className="w-8 h-8 flex items-center justify-center text-studio-text-dim hover:text-amber-400 transition-colors rounded-md hover:bg-studio-surface-2"
                title={dict.header.lockScreen}
              >
                <Lock className="w-4 h-4" strokeWidth={1.75} />
              </button>
              <button
                onClick={logout}
                className="w-8 h-8 flex items-center justify-center text-studio-text-dim hover:text-red-400 transition-colors rounded-md hover:bg-studio-surface-2"
                title={dict.header.logout}
              >
                <LogOut className="w-4 h-4" strokeWidth={1.75} />
              </button>
            </>
          ) : (
            <button
              onClick={() => setForceShowLogin(true)}
              className="px-2.5 py-1 text-xs text-studio-text-dim hover:text-emerald-400 transition-colors rounded-md hover:bg-studio-surface-2 font-medium"
              title={dict.header.logIn}
            >
              {dict.header.logIn}
            </button>
          )}
        </div>
      </header>

      {/* Main Content - 3 Panel Layout */}
      <div className="flex-1 flex p-2.5 min-h-0">
        {/* Left Panel - Dedicated Cart Wall */}
        <ResizablePanel
          defaultWidth={320} minWidth={240} maxWidth={600} side="right"
          collapsed={cartwallCollapsed}
          onToggleCollapse={handleToggleCartwall}
          storageKey="alom_panel_left_w"
        >
          <div className="flex flex-col h-full overflow-hidden">
            <CartWall onPlay={radio.cartPlay} />
          </div>
        </ResizablePanel>

        {/* Center Panel - Now Playing + Playlist/Library/Saved tabs */}
        <main className="flex-1 flex flex-col gap-2.5 min-w-0 px-2.5">
          <NowPlaying
            status={radio.status}
            onSeek={radio.seek}
            onPlay={radio.play}
            onPause={radio.pause}
            onStop={() => radio.stop(2000)}
            onNext={() => radio.next(2000)}
            onPrev={radio.prev}
            onResumeAudio={audioStream.resumeAudio}
            send={radio.send}
          />
          <div className="flex-1 min-h-0 flex flex-col">
            {/* Tab Switcher */}
            <div className="flex items-center gap-1.5 px-1 shrink-0 mb-1.5">
              <button
                onClick={() => { setSplitWorkspace(false); setCenterTab('playlist'); }}
                className={`flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-md transition-colors ${!splitWorkspace && centerTab === 'playlist'
                  ? 'bg-studio-surface text-studio-accent border border-studio-border'
                  : 'bg-transparent text-studio-text-dim hover:text-studio-text hover:bg-studio-surface/60 border border-transparent'
                  }`}
              >
                <ListMusic className="w-3.5 h-3.5" strokeWidth={1.75} /> {dict.playlist}
              </button>
              <button
                onClick={() => { setSplitWorkspace(false); setCenterTab('library'); }}
                className={`flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-md transition-colors ${!splitWorkspace && centerTab === 'library'
                  ? 'bg-studio-surface text-studio-accent border border-studio-border'
                  : 'bg-transparent text-studio-text-dim hover:text-studio-text hover:bg-studio-surface/60 border border-transparent'
                  }`}
              >
                <Library className="w-3.5 h-3.5" strokeWidth={1.75} /> {dict.library}
              </button>
              <button
                onClick={() => { setSplitWorkspace(false); setCenterTab('saved'); }}
                className={`flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-md transition-colors ${!splitWorkspace && centerTab === 'saved'
                  ? 'bg-studio-surface text-studio-accent border border-studio-border'
                  : 'bg-transparent text-studio-text-dim hover:text-studio-text hover:bg-studio-surface/60 border border-transparent'
                  }`}
              >
                <FolderHeart className="w-3.5 h-3.5" strokeWidth={1.75} /> {dict.saved}
              </button>
              <button
                type="button"
                data-testid="workspace-split-btn"
                onClick={() => setSplitWorkspace((v) => !v)}
                className={`ml-auto flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1.5 rounded-md transition-colors ${splitWorkspace
                  ? 'bg-studio-surface text-amber-400 border border-amber-500/40'
                  : 'bg-transparent text-studio-text-dim hover:text-studio-text hover:bg-studio-surface/60 border border-studio-border/60'
                  }`}
                title="Split View: Queue + Library"
              >
                <Columns2 className="w-3.5 h-3.5" strokeWidth={1.75} /> Split
              </button>
            </div>

            {/* Tab Content - supports single-tab or side-by-side Split Workspace */}
            <div className={splitWorkspace ? 'flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-2 gap-3' : 'flex-1 min-h-0 flex flex-col'}>
              <div
                data-tour="playlist-queue"
                className={`${splitWorkspace ? 'min-h-0 h-full' : `flex-1 min-h-0 ${centerTab !== 'playlist' ? 'hidden' : ''}`}`}
              >
                <PlaylistQueue
                  items={radio.status.queue}
                  currentIndex={radio.status.current_index}
                  isPlaying={radio.status.is_playing}
                  onRemove={radio.removeFromQueue}
                  onReorder={radio.reorderQueue}
                  onDropExternalTrack={(filepath, targetIdx) => {
                    const prevLen = radio.status.queue.length;
                    radio.addToQueue(filepath);
                    if (targetIdx < prevLen) {
                      setTimeout(() => radio.reorderQueue(prevLen, targetIdx), 250);
                    }
                  }}
                  onSelect={radio.jumpToQueue}
                  onSavePlaylist={handleSavePlaylist}
                  onLoadPlaylist={handleLoadPlaylist}
                  onShuffle={handleShuffle}
                  onClear={handleClear}
                  onGenerateTeaser={handleGenerateTeaser}
                  isGeneratingTeaser={isGeneratingTeaser}
                />
              </div>
              <div
                data-tour="music-library"
                className={`${splitWorkspace ? 'min-h-0 h-full' : `flex-1 min-h-0 ${centerTab !== 'library' ? 'hidden' : ''}`}`}
              >
                <MusicLibraryPanel onAddToQueue={radio.addToQueue} />
              </div>
              <div className={`flex-1 min-h-0 ${splitWorkspace || centerTab !== 'saved' ? 'hidden' : ''}`}>
                <SavedPlaylistsPanel
                  key={savedPlaylistsRefreshKey}
                  refreshKey={savedPlaylistsRefreshKey}
                  onLoadToQueue={handleLoadToQueue}
                  onAppendToQueue={handleAppendToQueue}
                  onClose={() => { setSplitWorkspace(false); setCenterTab('playlist'); }}
                />
              </div>
            </div>
          </div>
        </main>

        {/* Right Panel - Scheduler + Production Tabs */}
        <ResizablePanel
          defaultWidth={330} minWidth={260} maxWidth={600} side="left"
          collapsed={schedulerCollapsed}
          onToggleCollapse={handleToggleScheduler}
          storageKey="alom_panel_right_w"
        >
          <div className="flex flex-col h-full overflow-hidden">
            {/* Right Panel Tab Bar */}
            <div className="flex items-center gap-1 px-1.5 py-1.5 shrink-0 border-b border-studio-border bg-studio-surface overflow-x-auto">
              <button
                type="button"
                onClick={() => setRightTab('scheduler')}
                className={`flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-md transition-colors shrink-0 ${rightTab === 'scheduler'
                  ? 'bg-studio-surface-2 text-studio-accent border border-studio-border'
                  : 'text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2/50 border border-transparent'
                  }`}
              >
                <CalendarClock className="w-3.5 h-3.5" strokeWidth={1.75} />
                <span>Sched</span>
              </button>
              <button
                type="button"
                onClick={() => setRightTab('voicetrack')}
                className={`flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-md transition-colors shrink-0 ${rightTab === 'voicetrack'
                  ? 'bg-studio-surface-2 text-studio-accent border border-studio-border'
                  : 'text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2/50 border border-transparent'
                  }`}
              >
                <Mic className="w-3.5 h-3.5" strokeWidth={1.75} />
                <span>{dict.voiceTracks}</span>
              </button>
              <button
                type="button"
                onClick={() => setRightTab('teaser')}
                className={`flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-md transition-colors shrink-0 ${rightTab === 'teaser'
                  ? 'bg-studio-surface-2 text-amber-400 border border-studio-border'
                  : 'text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2/50 border border-transparent'
                  }`}
              >
                <Flame className="w-3.5 h-3.5" strokeWidth={1.75} />
                <span>{dict.teaser}</span>
              </button>
              <button
                type="button"
                data-testid="left-tab-aux"
                onClick={() => setRightTab('aux')}
                className={`flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-md transition-colors shrink-0 ${rightTab === 'aux'
                  ? 'bg-studio-surface-2 text-emerald-400 border border-studio-border'
                  : 'text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2/50 border border-transparent'
                  }`}
              >
                <Headphones className="w-3.5 h-3.5" strokeWidth={1.75} />
                <span>AUX</span>
              </button>
              <button
                type="button"
                data-testid="left-tab-requests"
                onClick={() => setRightTab('requests')}
                className={`flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-md transition-colors shrink-0 ${rightTab === 'requests'
                  ? 'bg-studio-surface-2 text-studio-accent border border-studio-border'
                  : 'text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2/50 border border-transparent'
                  }`}
              >
                <Inbox className="w-3.5 h-3.5" strokeWidth={1.75} />
                <span>Req</span>
              </button>
            </div>

            <div className={`flex-1 min-h-0 ${rightTab !== 'scheduler' ? 'hidden' : ''}`}>
              <SchedulerPanel />
            </div>
            <div className={`flex-1 min-h-0 ${rightTab !== 'voicetrack' ? 'hidden' : ''}`}>
              <VoiceTrackManager
                queue={radio.status.queue}
                hideHeader
              />
            </div>
            <div className={`flex-1 min-h-0 ${rightTab !== 'teaser' ? 'hidden' : ''}`}>
              <TeaserPanel hideHeader />
            </div>
            <div className={`flex-1 min-h-0 ${rightTab !== 'aux' ? 'hidden' : ''}`}>
              <AuxPlayersPanel />
            </div>
            <div className={`flex-1 min-h-0 ${rightTab !== 'requests' ? 'hidden' : ''}`}>
              <SongRequestsPanel />
            </div>
          </div>
        </ResizablePanel>
      </div>
      <Drawer
        open={settingsDrawerOpen}
        onClose={() => setSettingsDrawerOpen(false)}
        title={dict.drawerTitles[settingsPanel]}
        width={760}
      >
        <div className="flex h-full min-h-0">
          {/* Grouped Settings Sidebar */}
          <aside className="w-52 shrink-0 border-r border-studio-border bg-studio-bg/50 p-2.5 overflow-y-auto space-y-4">
            {[
              {
                heading: 'Audio & DSP',
                items: [
                  hasPermission('edit_settings') && { id: 'crossfade' as const, label: dict.settingsMenu.crossfades, icon: Sliders },
                  hasPermission('edit_settings') && { id: 'microphone' as const, label: dict.settingsMenu.microphone, icon: Mic },
                  hasPermission('edit_dsp') && { id: 'fx' as const, label: dict.settingsMenu.fx, icon: Sliders },
                  hasPermission('edit_settings') && { id: 'silence' as const, label: dict.settingsMenu.silenceDetector, icon: VolumeX },
                  { id: 'waveform' as const, label: dict.settingsMenu.waveform, icon: AudioWaveform },
                ],
              },
              {
                heading: 'Broadcast',
                items: [
                  hasPermission('edit_settings') && { id: 'broadcast' as const, label: dict.settingsMenu.icecastBroadcast, icon: RadioTower },
                  hasPermission('edit_settings') && { id: 'relay' as const, label: dict.settingsMenu.networkRelay, icon: Globe },
                  hasPermission('edit_settings') && { id: 'archive' as const, label: dict.settingsMenu.streamRecordings, icon: Disc },
                ],
              },
              {
                heading: 'Automation',
                items: [
                  hasPermission('manage_scheduler') && { id: 'autodj' as const, label: dict.settingsMenu.autoDj, icon: Bot },
                  hasPermission('manage_scheduler') && { id: 'ads' as const, label: dict.settingsMenu.adScheduler, icon: Megaphone },
                  hasPermission('edit_settings') && { id: 'timetemp' as const, label: dict.settingsMenu.timeTemp, icon: Clock },
                  hasPermission('manage_scheduler') && { id: 'rss' as const, label: dict.settingsMenu.rssFeeds, icon: Rss },
                ],
              },
              {
                heading: 'Library',
                items: [
                  hasPermission('manage_library') && { id: 'library' as const, label: dict.settingsMenu.library, icon: Database },
                ],
              },
              {
                heading: 'System',
                items: [
                  hasPermission('edit_settings') && { id: 'controllers' as const, label: dict.settingsMenu.controllers, icon: Gamepad2 },
                  hasPermission('edit_settings') && { id: 'reports' as const, label: dict.settingsMenu.reportsAudit, icon: BarChart3 },
                  hasPermission('edit_settings') && { id: 'troubleshooting' as const, label: dict.settingsMenu.troubleshooting, icon: Wrench },
                ],
              },
            ].map((group) => {
              const visibleItems = group.items.filter(Boolean) as {
                id: typeof settingsPanel;
                label: string;
                icon: typeof Sliders;
              }[];
              if (visibleItems.length === 0) return null;
              return (
                <div key={group.heading}>
                  <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-studio-text-dim/70">
                    {group.heading}
                  </div>
                  <div className="space-y-0.5">
                    {visibleItems.map((item) => {
                      const Icon = item.icon;
                      const active = settingsPanel === item.id;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => setSettingsPanel(item.id)}
                          className={`w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-xs transition-colors text-left ${active
                            ? 'bg-studio-surface-2 text-studio-accent font-medium border border-studio-border'
                            : 'text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2/50 border border-transparent'
                            }`}
                        >
                          <Icon className="w-3.5 h-3.5 shrink-0" strokeWidth={1.75} />
                          <span className="truncate">{item.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
            {(hasPermission('manage_users') || hasPermission('edit_settings')) && (
              <div className="pt-2 border-t border-studio-border">
                <button
                  type="button"
                  onClick={() => {
                    setSettingsDrawerOpen(false);
                    setAdminDrawerOpen(true);
                  }}
                  className="w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-xs text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2/50 transition-colors"
                >
                  <Shield className="w-3.5 h-3.5 shrink-0" strokeWidth={1.75} />
                  <span className="truncate">{dict.settingsMenu.administration}</span>
                </button>
              </div>
            )}
          </aside>

          {/* Active Settings Content */}
          <div className="flex-1 overflow-y-auto min-w-0">
            {settingsPanel === 'crossfade' && (
              <CrossfadePanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'microphone' && (
              <MicrophonePanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'library' && (
              <LibrarySettingsPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'silence' && (
              <SilenceDetectorPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'fx' && (
              <FxPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'waveform' && (
              <WaveformSettingsPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'autodj' && (
              <AutoDjPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'ads' && (
              <AdSchedulerPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'reports' && (
              <ReportsAndAuditPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'archive' && (
              <StreamArchivePanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'broadcast' && (
              <BroadcastPanel />
            )}
            {settingsPanel === 'timetemp' && (
              <TimeTempPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'rss' && (
              <RssFeedsSettingsPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'troubleshooting' && (
              <TroubleshootingPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'relay' && (
              <NetworkRelayPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
            {settingsPanel === 'controllers' && (
              <ControllerSettingsPanel onClose={() => setSettingsDrawerOpen(false)} />
            )}
          </div>
        </div>
      </Drawer>

      {/* Admin Panel Drawer */}
      <AdminPanel
        open={adminDrawerOpen}
        onClose={() => setAdminDrawerOpen(false)}
      />

      {/* Save Playlist Dialog - Enhanced with existing playlists */}
      {showSaveDialog && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60">
          <div className="bg-studio-surface border border-studio-border rounded-lg shadow-2xl p-6 w-[420px] max-h-[80vh] flex flex-col">
            <h3 className="text-lg font-semibold text-studio-text mb-4">💾 {dict.saveDialog.title}</h3>

            {/* Mode selector */}
            <div className="flex gap-2 mb-4">
              <button
                onClick={() => { setSaveMode('new'); setSelectedPlaylistId(null); }}
                className={`flex-1 text-xs font-semibold px-3 py-2 rounded transition-all ${saveMode === 'new'
                  ? 'bg-studio-accent/20 text-studio-accent border border-studio-accent/40'
                  : 'bg-studio-surface-2 text-studio-text-dim hover:text-studio-text border border-transparent'
                  }`}
              >
                ✨ {dict.saveDialog.createNew}
              </button>
              <button
                onClick={() => { setSaveMode('existing'); setSavePlaylistName(''); }}
                className={`flex-1 text-xs font-semibold px-3 py-2 rounded transition-all ${saveMode === 'existing'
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
                  onKeyDown={(e) => e.key === 'Enter' && handleConfirmSave('append')}
                  autoFocus
                />
              </div>
            )}

            {/* Existing playlists list */}
            {saveMode === 'existing' && (
              <div className="flex-1 overflow-y-auto mb-4 max-h-[300px] space-y-1">
                {playlists.loading ? (
                  <div className="text-center text-studio-text-dim text-sm py-4">{dict.saveDialog.loadingPlaylists}</div>
                ) : playlists.playlists.length === 0 ? (
                  <div className="text-center text-studio-text-dim text-sm py-4">
                    {dict.saveDialog.noPlaylists}
                  </div>
                ) : (
                  playlists.playlists.map((pl) => (
                    <button
                      key={pl.id}
                      onClick={() => setSelectedPlaylistId(pl.id)}
                      className={`w-full flex items-center gap-3 px-3 py-2.5 rounded text-left transition-all ${selectedPlaylistId === pl.id
                        ? 'bg-studio-accent/15 border border-studio-accent/40'
                        : 'bg-studio-surface-2/50 border border-transparent hover:bg-studio-surface-2'
                        }`}
                    >
                      <div className={`w-4 h-4 rounded-full border-2 flex items-center justify-center shrink-0 ${selectedPlaylistId === pl.id
                        ? 'border-studio-accent'
                        : 'border-studio-text-dim/30'
                        }`}>
                        {selectedPlaylistId === pl.id && (
                          <div className="w-2 h-2 rounded-full bg-studio-accent" />
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="text-sm text-studio-text truncate">
                          {pl.is_favorite && '⭐ '}{pl.name}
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
                onClick={() => setShowSaveDialog(false)}
                className="px-4 py-2 text-sm text-studio-text-dim hover:text-studio-text transition-colors"
              >
                {dict.saveDialog.cancel}
              </button>
              {saveMode === 'new' ? (
                <button
                  onClick={() => handleConfirmSave('append')}
                  disabled={!savePlaylistName.trim()}
                  className="px-4 py-2 text-sm bg-studio-accent text-white rounded hover:bg-studio-accent/80 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  ✨ {dict.saveDialog.createAndSave}
                </button>
              ) : (
                <div className="flex gap-2">
                  <button
                    onClick={() => handleConfirmSave('append')}
                    disabled={!selectedPlaylistId}
                    className="px-4 py-2 text-sm bg-studio-info/20 text-studio-info rounded hover:bg-studio-info/30 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    📋 {dict.saveDialog.append}
                  </button>
                  <button
                    onClick={() => handleConfirmSave('replace')}
                    disabled={!selectedPlaylistId}
                    className="px-4 py-2 text-sm bg-studio-warning/20 text-studio-warning rounded hover:bg-studio-warning/30 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    🔄 {dict.saveDialog.replace}
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
