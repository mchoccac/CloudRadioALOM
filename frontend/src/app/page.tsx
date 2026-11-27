'use client';

import { useState, useEffect, useCallback } from 'react';
import { useRadioWebSocket } from '../lib/useRadioWebSocket';
import { useAudioStream } from '../lib/useAudioStream';
import { usePlaylists } from '../lib/usePlaylists';
import { useAuth } from '../lib/AuthContext';
import { RequirePermission } from '../lib/RequirePermission';

import { NowPlaying } from '../components/NowPlaying';
import { PlaylistQueue } from '../components/PlaylistQueue';
import { CartWall } from '../components/CartWall';
import { VoiceTrackManager } from '../components/VoiceTrackManager';
import { TeaserPanel } from '../components/TeaserPanel';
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
import { TroubleshootingPanel } from '../components/settings/TroubleshootingPanel';
import { LockScreen } from '../components/LockScreen';
import { LoginScreen } from '../components/LoginScreen';
import { AdminPanel } from '../components/AdminPanel';
import { Settings as SettingsIcon, Radio as RadioIcon, ListMusic, Library, FolderHeart, Activity, LogOut, Lock, Shield } from 'lucide-react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type CenterTab = 'playlist' | 'library' | 'saved';
type LeftTab = 'voicetrack' | 'teaser';

export default function Home() {
  const [leftTab, setLeftTab] = useState<LeftTab>('voicetrack');

  const radio = useRadioWebSocket();
  const audioStream = useAudioStream();
  const playlists = usePlaylists();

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

  // Center panel tab state
  const [centerTab, setCenterTab] = useState<CenterTab>('playlist');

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
      .catch(() => {});
  }, []);

  const handleToggleCartwall = useCallback(() => {
    const newVal = !cartwallCollapsed;
    setCartwallCollapsed(newVal);
    fetch(`${API_BASE}/api/settings/ui`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cartwall_collapsed: newVal }),
    }).catch(() => {});
  }, [cartwallCollapsed]);

  const handleToggleScheduler = useCallback(() => {
    const newVal = !schedulerCollapsed;
    setSchedulerCollapsed(newVal);
    fetch(`${API_BASE}/api/settings/ui`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scheduler_collapsed: newVal }),
    }).catch(() => {});
  }, [schedulerCollapsed]);

  // Settings drawer state
  const [settingsDrawerOpen, setSettingsDrawerOpen] = useState(false);
  const [settingsPanel, setSettingsPanel] = useState<'crossfade' | 'microphone' | 'library' | 'silence' | 'fx' | 'waveform' | 'autodj' | 'ads' | 'reports' | 'archive' | 'broadcast' | 'timetemp' | 'rss' | 'relay' | 'troubleshooting'>('crossfade');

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
      const msg = `✅ Loaded ${result.loaded}/${result.total} tracks.\n❌ ${result.failed} track(s) could not be loaded:\n${failedNames}\n\nTip: Expand the playlist to see which files are missing (⚠️ indicator).`;
      alert(msg);
    }
  }, [playlists]);

  const handleAppendToQueue = useCallback(async (playlistId: string) => {
    const result = await playlists.loadPlaylistToQueue(playlistId, false);
    if (result.loaded > 0) {
      setCenterTab('playlist');
    }
    if (result.failed > 0) {
      const failedNames = result.failedTracks.map(t => `  • ${t.title || t.filename} (${t.reason})`).join('\n');
      const msg = `✅ Loaded ${result.loaded}/${result.total} tracks.\n❌ ${result.failed} track(s) could not be loaded:\n${failedNames}\n\nTip: Expand the playlist to see which files are missing (⚠️ indicator).`;
      alert(msg);
    }
  }, [playlists]);

  const handleShuffle = useCallback(() => {
    const queue = radio.status.queue;
    if (queue.length < 2) return;
    
    const indices = Array.from({ length: queue.length }, (_, i) => i);
    for (let i = indices.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [indices[i], indices[j]] = [indices[j], indices[i]];
    }
    
    for (let i = indices.length - 1; i > 0; i--) {
      if (indices[i] !== i) {
        radio.reorderQueue(indices[i], i);
        const idx = indices.indexOf(i);
        if (idx !== -1) {
          [indices[i], indices[idx]] = [indices[idx], indices[i]];
        }
      }
    }
  }, [radio]);

  const handleClear = useCallback(() => {
    fetch(`${API_BASE}/api/queue/clear`, { method: 'POST' })
      .catch(err => console.error('Error clearing queue:', err));
  }, []);

  const [isGeneratingTeaser, setIsGeneratingTeaser] = useState(false);
  const [forceShowLogin, setForceShowLogin] = useState(false);
  const { user, lock, logout, authenticated, authRequired, loading } = useAuth();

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
      alert('Error generating teaser: ' + (err instanceof Error ? err.message : 'Unknown error'));
    } finally {
      setIsGeneratingTeaser(false);
    }
  }, [isGeneratingTeaser]);

  // While auth status is loading, show nothing (prevents flash of content)
  if (loading) {
    return <div className="h-screen w-screen bg-black" />;
  }

  // If auth is required and user is not authenticated, show only the login screen
  if (authRequired && !authenticated) {
    return (
      <div className="h-screen w-screen bg-black">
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
      {/* Top Bar */}
      <header className="flex items-center justify-between px-6 py-3 bg-[#080A0E] border-b border-studio-border shrink-0 shadow-lg z-[100]">
        <div className="flex items-center gap-4">
          <div className="flex items-center justify-center w-8 h-8 rounded bg-gradient-to-br from-studio-accent to-studio-info shadow-[0_0_15px_rgba(6,182,212,0.3)]">
            <RadioIcon className="w-5 h-5 text-white" />
          </div>
          <h1 className="text-xl font-black text-transparent bg-clip-text bg-gradient-to-r from-white to-gray-400 tracking-wider">
            CLOUD <span className="text-studio-accent">RADIO ALOM</span>
          </h1>
          {radio.status.broadcast_enabled && (
            <div className="ml-2 px-2 py-0.5 bg-red-500/20 text-red-500 border border-red-500/30 rounded text-[10px] font-bold tracking-widest animate-pulse">
              ON AIR
            </div>
          )}
          <div className="ml-4 pl-4 border-l border-studio-border">
            <ConnectionIndicator connected={radio.connected} />
          </div>
        </div>
        
        <div className="flex items-center gap-6">
          <VolumeControl
            volume={radio.status.volume}
            onChange={radio.setVolume}
          />
          {time && (
            <div className="text-xl text-studio-accent font-mono font-medium tracking-widest bg-black/50 px-3 py-1 rounded border border-studio-border shadow-inner">
              {time}
            </div>
          )}
          
          {/* Admin Panel Button (only for users with manage_users or edit_settings) */}
          {authenticated && (
            <button
              onClick={() => setAdminDrawerOpen(true)}
              className="text-studio-text-dim hover:text-cyan-400 transition-colors p-3 rounded-full hover:bg-studio-surface-2"
              title="Admin Panel"
            >
              <Shield className="w-5 h-5" />
            </button>
          )}

          {/* Settings Gear Button with Popover */}
          <Popover
            trigger={
              <button
                className="text-studio-text-dim hover:text-white transition-colors p-3 rounded-full hover:bg-studio-surface-2"
                title="Settings"
              >
                <SettingsIcon className="w-7 h-7" />
              </button>
            }
            items={[
              {
                label: 'Administration...',
                icon: '🛡️',
                onClick: () => {
                  setAdminDrawerOpen(true);
                },
              },
              {
                label: 'Auto-DJ...',
                icon: '🤖',
                onClick: () => {
                  setSettingsPanel('autodj');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Ad Scheduler...',
                icon: '📢',
                onClick: () => {
                  setSettingsPanel('ads');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Crossfades...',
                icon: '↔',
                onClick: () => {
                  setSettingsPanel('crossfade');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Microphone...',
                icon: '🎙️',
                onClick: () => {
                  setSettingsPanel('microphone');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Library...',
                icon: '📚',
                onClick: () => {
                  setSettingsPanel('library');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Silence Detector...',
                icon: '🔇',
                onClick: () => {
                  setSettingsPanel('silence');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'FX...',
                icon: '🎛️',
                onClick: () => {
                  setSettingsPanel('fx');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Waveform...',
                icon: '🌊',
                onClick: () => {
                  setSettingsPanel('waveform');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Reports & Audit...',
                icon: '📊',
                onClick: () => {
                  setSettingsPanel('reports');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Stream Recordings...',
                icon: '⏺️',
                onClick: () => {
                  setSettingsPanel('archive');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Network Relay...',
                icon: '🌍',
                onClick: () => {
                  setSettingsPanel('relay');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Icecast Broadcast...',
                icon: '📻',
                onClick: () => {
                  setSettingsPanel('broadcast');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Time & Temp...',
                icon: '🗣️',
                onClick: () => {
                  setSettingsPanel('timetemp');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'RSS Feeds...',
                icon: '📡',
                onClick: () => {
                  setSettingsPanel('rss');
                  setSettingsDrawerOpen(true);
                },
              },
              {
                label: 'Troubleshooting...',
                icon: '🔧',
                onClick: () => {
                  setSettingsPanel('troubleshooting');
                  setSettingsDrawerOpen(true);
                },
              },
            ]}
          />

          {/* Login / Lock / Logout buttons */}
          {authenticated ? (
            <>
              <button
                onClick={lock}
                className="text-studio-text-dim hover:text-yellow-400 transition-colors p-3 rounded-full hover:bg-studio-surface-2"
                title="Lock Screen"
              >
                <Lock className="w-5 h-5" />
              </button>
              <button
                onClick={logout}
                className="text-studio-text-dim hover:text-red-400 transition-colors p-3 rounded-full hover:bg-studio-surface-2"
                title="Logout"
              >
                <LogOut className="w-5 h-5" />
              </button>
            </>
          ) : (
            <button
              onClick={() => setForceShowLogin(true)}
              className="text-studio-text-dim hover:text-green-400 transition-colors p-3 rounded-full hover:bg-studio-surface-2 font-medium"
              title="Log In"
            >
              Log In
            </button>
          )}
        </div>
      </header>

      {/* Main Content - 3 Panel Layout */}
      <div className="flex-1 flex p-3 min-h-0">
        {/* Left Panel - Cart Wall + Voice Tracks | Teaser tabs */}
        <ResizablePanel
          defaultWidth={320} minWidth={240} maxWidth={600} side="right"
          collapsed={cartwallCollapsed}
          onToggleCollapse={handleToggleCartwall}
        >
          <div className="flex flex-col h-full overflow-hidden">
            <CartWall onPlay={radio.cartPlay} />
            {/* Tab Switcher */}
            <div className="flex items-center gap-2 px-3 pt-2 shrink-0 border-t border-studio-border">
              <button
                onClick={() => setLeftTab('voicetrack')}
                className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
                  leftTab === 'voicetrack'
                    ? 'bg-studio-surface text-indigo-400 shadow-[inset_0_-2px_0_#818CF8]'
                    : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
                }`}
              >
                🎤 VOICE TRACKS
              </button>
              <button
                onClick={() => setLeftTab('teaser')}
                className={`flex items-center gap-2 text-[11px] font-semibold px-3 py-1.5 rounded-t-lg transition-all ${
                  leftTab === 'teaser'
                    ? 'bg-studio-surface text-amber-400 shadow-[inset_0_-2px_0_#FBBF24]'
                    : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
                }`}
              >
                🔥 TEASER
              </button>
            </div>
            {/* Tab Content */}
            <div className={`flex-1 min-h-0 ${leftTab !== 'voicetrack' ? 'hidden' : ''}`}>
              <VoiceTrackManager
                key={String(radio.status.queue.length) + '-' + String(radio.status.current_index ?? 0)}
                queue={radio.status.queue}
                hideHeader
              />
            </div>
            <div className={`flex-1 min-h-0 ${leftTab !== 'teaser' ? 'hidden' : ''}`}>
              <TeaserPanel hideHeader />
            </div>
          </div>
        </ResizablePanel>

        {/* Center Panel - Now Playing + Playlist/Library/Saved tabs */}
        <main className="flex-1 flex flex-col gap-3 min-w-0 px-3">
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
            <div className="flex items-center gap-2 px-1 shrink-0 mb-2">
              <button
                onClick={() => setCenterTab('playlist')}
                className={`flex items-center gap-2 text-xs font-semibold px-4 py-2 rounded-t-lg transition-all ${
                  centerTab === 'playlist'
                    ? 'bg-studio-surface text-studio-accent shadow-[inset_0_-2px_0_#06B6D4]'
                    : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
                }`}
              >
                <ListMusic className="w-4 h-4" /> PLAYLIST
              </button>
              <button
                onClick={() => setCenterTab('library')}
                className={`flex items-center gap-2 text-xs font-semibold px-4 py-2 rounded-t-lg transition-all ${
                  centerTab === 'library'
                    ? 'bg-studio-surface text-studio-accent shadow-[inset_0_-2px_0_#06B6D4]'
                    : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
                }`}
              >
                <Library className="w-4 h-4" /> LIBRARY
              </button>
              <button
                onClick={() => setCenterTab('saved')}
                className={`flex items-center gap-2 text-xs font-semibold px-4 py-2 rounded-t-lg transition-all ${
                  centerTab === 'saved'
                    ? 'bg-studio-surface text-studio-accent shadow-[inset_0_-2px_0_#06B6D4]'
                    : 'bg-studio-surface-2/50 text-studio-text-dim hover:text-white hover:bg-studio-surface'
                }`}
              >
                <FolderHeart className="w-4 h-4" /> SAVED
              </button>
            </div>

            {/* Tab Content - all always mounted, hidden with CSS to preserve state */}
            <div className={`flex-1 min-h-0 ${centerTab !== 'playlist' ? 'hidden' : ''}`}>
              <PlaylistQueue
                items={radio.status.queue}
                currentIndex={radio.status.current_index}
                isPlaying={radio.status.is_playing}
                onRemove={radio.removeFromQueue}
                onReorder={radio.reorderQueue}
                onSelect={radio.jumpToQueue}
                onSavePlaylist={handleSavePlaylist}
                onLoadPlaylist={handleLoadPlaylist}
                onShuffle={handleShuffle}
                onClear={handleClear}
                onGenerateTeaser={handleGenerateTeaser}
                isGeneratingTeaser={isGeneratingTeaser}
              />
            </div>
            <div className={`flex-1 min-h-0 ${centerTab !== 'library' ? 'hidden' : ''}`}>
              <MusicLibraryPanel onAddToQueue={radio.addToQueue} />
            </div>
            <div className={`flex-1 min-h-0 ${centerTab !== 'saved' ? 'hidden' : ''}`}>
              <SavedPlaylistsPanel
                key={savedPlaylistsRefreshKey}
                refreshKey={savedPlaylistsRefreshKey}
                onLoadToQueue={handleLoadToQueue}
                onAppendToQueue={handleAppendToQueue}
                onClose={() => setCenterTab('playlist')}
              />
            </div>
          </div>
        </main>

        {/* Right Panel - Scheduler */}
        <ResizablePanel
          defaultWidth={320} minWidth={240} maxWidth={600} side="left"
          collapsed={schedulerCollapsed}
          onToggleCollapse={handleToggleScheduler}
        >
          <SchedulerPanel />
        </ResizablePanel>
      </div>
      <Drawer
        open={settingsDrawerOpen}
        onClose={() => setSettingsDrawerOpen(false)}
        title={settingsPanel === 'crossfade' ? 'Crossfade Settings' : settingsPanel === 'microphone' ? 'Microphone Settings' : settingsPanel === 'silence' ? 'Silence Detector' : settingsPanel === 'fx' ? 'FX - DSP Effects' : settingsPanel === 'waveform' ? 'Waveform Display' : settingsPanel === 'autodj' ? 'Intelligent Auto-DJ' : settingsPanel === 'ads' ? 'Ad Scheduler' : settingsPanel === 'reports' ? 'Reports & Audit' : settingsPanel === 'archive' ? 'Stream Recordings' : settingsPanel === 'relay' ? 'Network Relay' : settingsPanel === 'broadcast' ? 'Icecast Broadcast' : settingsPanel === 'timetemp' ? 'Time & Temperature Announcer' : settingsPanel === 'rss' ? 'RSS Feed Manager' : settingsPanel === 'troubleshooting' ? 'Troubleshooting' : 'Library Settings'}
        width={480}
      >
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
            <h3 className="text-lg font-semibold text-white mb-4">💾 Save Queue as Playlist</h3>
            
            {/* Mode selector */}
            <div className="flex gap-2 mb-4">
              <button
                onClick={() => { setSaveMode('new'); setSelectedPlaylistId(null); }}
                className={`flex-1 text-xs font-semibold px-3 py-2 rounded transition-all ${
                  saveMode === 'new'
                    ? 'bg-studio-accent/20 text-studio-accent border border-studio-accent/40'
                    : 'bg-studio-surface-2 text-studio-text-dim hover:text-white border border-transparent'
                }`}
              >
                ✨ Create New
              </button>
              <button
                onClick={() => { setSaveMode('existing'); setSavePlaylistName(''); }}
                className={`flex-1 text-xs font-semibold px-3 py-2 rounded transition-all ${
                  saveMode === 'existing'
                    ? 'bg-studio-accent/20 text-studio-accent border border-studio-accent/40'
                    : 'bg-studio-surface-2 text-studio-text-dim hover:text-white border border-transparent'
                }`}
              >
                📋 Add to Existing
              </button>
            </div>

            {/* New playlist form */}
            {saveMode === 'new' && (
              <div className="mb-4">
                <input
                  type="text"
                  value={savePlaylistName}
                  onChange={(e) => setSavePlaylistName(e.target.value)}
                  placeholder="Enter new playlist name..."
                  className="w-full bg-studio-bg border border-studio-border rounded px-3 py-2 text-sm text-white"
                  onKeyDown={(e) => e.key === 'Enter' && handleConfirmSave('append')}
                  autoFocus
                />
              </div>
            )}

            {/* Existing playlists list */}
            {saveMode === 'existing' && (
              <div className="flex-1 overflow-y-auto mb-4 max-h-[300px] space-y-1">
                {playlists.loading ? (
                  <div className="text-center text-studio-text-dim text-sm py-4">Loading playlists...</div>
                ) : playlists.playlists.length === 0 ? (
                  <div className="text-center text-studio-text-dim text-sm py-4">
                    No playlists yet. Create one first!
                  </div>
                ) : (
                  playlists.playlists.map((pl) => (
                    <button
                      key={pl.id}
                      onClick={() => setSelectedPlaylistId(pl.id)}
                      className={`w-full flex items-center gap-3 px-3 py-2.5 rounded text-left transition-all ${
                        selectedPlaylistId === pl.id
                          ? 'bg-studio-accent/15 border border-studio-accent/40'
                          : 'bg-studio-surface-2/50 border border-transparent hover:bg-studio-surface-2'
                      }`}
                    >
                      <div className={`w-4 h-4 rounded-full border-2 flex items-center justify-center shrink-0 ${
                        selectedPlaylistId === pl.id
                          ? 'border-studio-accent'
                          : 'border-studio-text-dim/30'
                      }`}>
                        {selectedPlaylistId === pl.id && (
                          <div className="w-2 h-2 rounded-full bg-studio-accent" />
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="text-sm text-white truncate">
                          {pl.is_favorite && '⭐ '}{pl.name}
                        </div>
                        <div className="text-[10px] text-studio-text-dim">
                          {pl.track_count} tracks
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
                className="px-4 py-2 text-sm text-studio-text-dim hover:text-white transition-colors"
              >
                Cancel
              </button>
              {saveMode === 'new' ? (
                <button
                  onClick={() => handleConfirmSave('append')}
                  disabled={!savePlaylistName.trim()}
                  className="px-4 py-2 text-sm bg-studio-accent text-white rounded hover:bg-studio-accent/80 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  ✨ Create & Save
                </button>
              ) : (
                <div className="flex gap-2">
                  <button
                    onClick={() => handleConfirmSave('append')}
                    disabled={!selectedPlaylistId}
                    className="px-4 py-2 text-sm bg-studio-info/20 text-studio-info rounded hover:bg-studio-info/30 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    📋 Append
                  </button>
                  <button
                    onClick={() => handleConfirmSave('replace')}
                    disabled={!selectedPlaylistId}
                    className="px-4 py-2 text-sm bg-studio-warning/20 text-studio-warning rounded hover:bg-studio-warning/30 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    🔄 Replace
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
