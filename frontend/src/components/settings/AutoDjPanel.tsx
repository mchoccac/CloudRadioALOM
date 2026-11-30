'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Power, Settings2, Clock, ListOrdered, RefreshCw, Layers } from 'lucide-react';
import { useAuth } from '../../lib/AuthContext';
import { useI18n } from '../../lib/I18nContext';
import { SettingsSyncBar } from './SettingsSyncBar';
import { AutoDJStatus, AutoDJSettings } from '../../lib/types';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export default function AutoDjPanel({ onClose }: { onClose?: () => void }) {
  const { accessToken } = useAuth();
  const { dict, t } = useI18n();
  
  const [status, setStatus] = useState<AutoDJStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState('');
  const loadedRef = useRef(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  
  // Local state for editing settings
  const [clockStr, setClockStr] = useState('A, B, C');
  const [minQueue, setMinQueue] = useState(3);
  const [artistSep, setArtistSep] = useState(30);
  const [titleSep, setTitleSep] = useState(120);
  const [genreSep, setGenreSep] = useState(15);
  const [bpmSep, setBpmSep] = useState(0);

  // Hourly Format Clocks state
  const [clocks, setClocks] = useState<Array<{ id: string; name: string; hour_of_day: number | null; slots: string[]; backtiming_enabled: boolean }>>([]);
  const [newClockName, setNewClockName] = useState('');
  const [newClockHour, setNewClockHour] = useState<number>(8);
  const [newClockSlots, setNewClockSlots] = useState('A, B, A, C');

  const fetchClocks = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/auto-dj/clocks`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (res.ok) {
        const data = await res.json();
        setClocks(data.clocks || []);
      }
    } catch {
      // Ignore
    }
  }, [accessToken]);

  const fetchStatus = useCallback(async () => {
    try {
      setLoading(true);
      setError('');
      const res = await fetch(`${API_BASE}/api/auto-dj/status`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error('Failed to fetch Auto-DJ status');
      const data: AutoDJStatus & {
        min_artist_separation_min?: number;
        min_title_separation_min?: number;
        min_genre_separation_min?: number;
        min_bpm_separation_min?: number;
      } = await res.json();
      setStatus(data);
      setClockStr(data.clock.join(', '));
      setMinQueue(data.min_queue_size);
      if (data.min_artist_separation_min != null) setArtistSep(data.min_artist_separation_min);
      if (data.min_title_separation_min != null) setTitleSep(data.min_title_separation_min);
      if (data.min_genre_separation_min != null) setGenreSep(data.min_genre_separation_min);
      if (data.min_bpm_separation_min != null) setBpmSep(data.min_bpm_separation_min);
      loadedRef.current = true;
    } catch (err: any) {
      setError(err.message || 'Error fetching status');
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  const persistAutoDjSettings = useCallback(async (
    nextEnabled: boolean,
    nextClockStr: string,
    nextMinQueue: number,
    nextArtistSep: number,
    nextTitleSep: number,
    nextGenreSep: number,
    nextBpmSep: number,
  ) => {
    const clockArray = nextClockStr
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter((s) => s.length > 0);
    if (clockArray.length === 0) return;

    try {
      setSaving(true);
      setSaved(false);
      setError('');
      const res = await fetch(`${API_BASE}/api/auto-dj/settings`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        },
        body: JSON.stringify({
          enabled: nextEnabled,
          clock: clockArray,
          min_queue_size: nextMinQueue,
          min_artist_separation_min: nextArtistSep,
          min_title_separation_min: nextTitleSep,
          min_genre_separation_min: nextGenreSep,
          min_bpm_separation_min: nextBpmSep,
        }),
      });
      if (!res.ok) throw new Error('Failed to save settings');
      setSaved(true);
      setTimeout(() => setSaved(false), 1800);
    } catch (err: any) {
      setError(err.message || 'Error saving settings');
    } finally {
      setSaving(false);
    }
  }, [accessToken]);

  useEffect(() => {
    if (!loadedRef.current) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      persistAutoDjSettings(
        status?.enabled ?? false,
        clockStr,
        minQueue,
        artistSep,
        titleSep,
        genreSep,
        bpmSep,
      );
    }, 400);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [clockStr, minQueue, artistSep, titleSep, genreSep, bpmSep, status?.enabled, persistAutoDjSettings]);

  const handleRestoreDefaults = useCallback(async () => {
    setClockStr('A, B, A, C');
    setMinQueue(3);
    setArtistSep(30);
    setTitleSep(120);
    setGenreSep(15);
    setBpmSep(0);
    await persistAutoDjSettings(status?.enabled ?? false, 'A, B, A, C', 3, 30, 120, 15, 0);
  }, [persistAutoDjSettings, status?.enabled]);

  useEffect(() => {
    fetchStatus();
    fetchClocks();
    // Poll status every 5 seconds to show queue length and current category changes
    const interval = setInterval(fetchStatus, 5000);
    return () => clearInterval(interval);
  }, [fetchStatus, fetchClocks]);

  const handleToggle = async () => {
    try {
      setLoading(true);
      const res = await fetch(`${API_BASE}/api/auto-dj/toggle`, {
        method: 'POST',
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error('Failed to toggle Auto-DJ');
      
      const data = await res.json();
      if (status) {
        setStatus({ ...status, enabled: data.enabled });
      } else {
        await fetchStatus();
      }
    } catch (err: any) {
      setError(err.message || 'Error toggling Auto-DJ');
    } finally {
      setLoading(false);
    }
  };

  const handleSaveSettings = async () => {
    try {
      setSaving(true);
      setError('');
      
      // Parse clock string (e.g. "A, B, A, C" -> ["A", "B", "A", "C"])
      const clockArray = clockStr
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter((s) => s.length > 0);
        
      if (clockArray.length === 0) {
        throw new Error('Format clock cannot be empty');
      }

      const res = await fetch(`${API_BASE}/api/auto-dj/settings`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        },
        body: JSON.stringify({
          enabled: status?.enabled ?? false,
          clock: clockArray,
          min_queue_size: minQueue,
          min_artist_separation_min: artistSep,
          min_title_separation_min: titleSep,
          min_genre_separation_min: genreSep,
          min_bpm_separation_min: bpmSep,
        }),
      });
      
      if (!res.ok) throw new Error('Failed to save settings');
      await fetchStatus(); // Refresh to see actual backend state
    } catch (err: any) {
      setError(err.message || 'Error saving settings');
    } finally {
      setSaving(false);
    }
  };

  const handleCreateClock = async () => {
    if (!newClockName.trim()) return;
    const slots = newClockSlots.split(',').map((s) => s.trim().toUpperCase()).filter(Boolean);
    if (slots.length === 0) return;
    const res = await fetch(`${API_BASE}/api/auto-dj/clocks`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: JSON.stringify({
        name: newClockName.trim(),
        hour_of_day: newClockHour,
        slots,
        backtiming_enabled: true,
        enabled: true,
      }),
    });
    if (res.ok) {
      setNewClockName('');
      await fetchClocks();
    }
  };

  const handleDeleteClock = async (id: string) => {
    await fetch(`${API_BASE}/api/auto-dj/clocks/${id}`, {
      method: 'DELETE',
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    });
    await fetchClocks();
  };

  if (loading && !status) {
    return (
      <div className="flex items-center justify-center h-48">
        <RefreshCw className="w-6 h-6 animate-spin text-studio-accent" />
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full bg-studio-bg text-studio-text overflow-y-auto custom-scrollbar">
      <div className="p-4 space-y-6">
        
        {/* Main Toggle Banner */}
        <div className={`p-5 rounded-lg border flex items-center justify-between transition-colors ${
          status?.enabled 
            ? 'bg-green-900/20 border-green-500/50' 
            : 'bg-studio-surface-2 border-studio-border'
        }`}>
          <div>
            <h3 className={`text-lg font-bold flex items-center gap-2 ${status?.enabled ? 'text-green-400' : 'text-studio-text'}`}>
              <Power className={`w-5 h-5 ${status?.enabled ? 'animate-pulse' : ''}`} />
              {dict.settingsAutoDj.title}
            </h3>
            <p className="text-sm text-studio-text-dim mt-1">
              {status?.enabled 
                ? dict.settingsAutoDj.activeDesc
                : dict.settingsAutoDj.pausedDesc}
            </p>
          </div>
          <button
            onClick={handleToggle}
            disabled={loading}
            className={`relative inline-flex h-7 w-14 items-center rounded-full transition-colors ${
              status?.enabled ? 'bg-green-500' : 'bg-studio-border'
            } ${loading ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer hover:ring-2 hover:ring-offset-2 hover:ring-offset-studio-bg hover:ring-green-400'}`}
          >
            <span
              className={`inline-block h-5 w-5 transform rounded-full bg-white transition-transform ${
                status?.enabled ? 'translate-x-8' : 'translate-x-1'
              }`}
            />
          </button>
        </div>

        {error && (
          <div className="p-3 bg-red-900/30 border border-red-500/50 rounded text-red-400 text-sm">
            {error}
          </div>
        )}

        {/* Real-time Status */}
        <div className="grid grid-cols-2 gap-3">
          <div className="bg-studio-surface p-3 rounded border border-studio-border/50">
            <div className="text-[10px] text-studio-text-dim uppercase tracking-wider mb-1 flex items-center gap-1">
              <Layers className="w-3 h-3" /> {dict.settingsAutoDj.activeCategory}
            </div>
            <div className="text-xl font-mono text-studio-accent font-bold">
              {status?.current_category || '-'}
            </div>
          </div>
          <div className="bg-studio-surface p-3 rounded border border-studio-border/50">
            <div className="text-[10px] text-studio-text-dim uppercase tracking-wider mb-1 flex items-center gap-1">
              <ListOrdered className="w-3 h-3" /> {dict.settingsAutoDj.tracksInQueue}
            </div>
            <div className="text-xl font-mono text-studio-text font-bold">
              {status?.current_queue_len ?? 0}
              <span className="text-xs text-studio-text-dim font-sans font-normal ml-2">
                {t(dict.settingsAutoDj.minimum, { min: status?.min_queue_size ?? 3 })}
              </span>
            </div>
          </div>
        </div>

        {/* Configuration Section */}
        <div className="bg-studio-surface p-5 rounded-lg border border-studio-border">
          <h4 className="text-sm font-semibold text-studio-text mb-4 flex items-center gap-2 border-b border-studio-border/50 pb-2">
            <Settings2 className="w-4 h-4 text-studio-text-dim" />
            {dict.settingsAutoDj.paramsTitle}
          </h4>

          <div className="space-y-4">
            {/* Format Clock Input */}
            <div>
              <label className="block text-xs text-studio-text-dim mb-1 flex items-center justify-between">
                <span>{dict.settingsAutoDj.formatClockLabel}</span>
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-2.5 flex items-center pointer-events-none">
                  <Clock className="w-4 h-4 text-studio-text-dim/50" />
                </div>
                <input
                  type="text"
                  value={clockStr}
                  onChange={(e) => setClockStr(e.target.value)}
                  placeholder="A, B, A, C"
                  className="w-full bg-studio-surface-2 border border-studio-border rounded py-2 pl-9 pr-3 text-sm text-studio-text focus:outline-none focus:border-studio-accent transition-colors uppercase font-mono"
                />
              </div>
              <p className="text-[10px] text-studio-text-dim mt-1.5">
                {dict.settingsAutoDj.formatClockHint}
              </p>
            </div>

            {/* Min Queue Size Input */}
            <div>
              <label className="block text-xs text-studio-text-dim mb-1">
                {dict.settingsAutoDj.queueThresholdLabel}
              </label>
              <input
                type="number"
                min="1"
                max="20"
                value={minQueue}
                onChange={(e) => setMinQueue(parseInt(e.target.value) || 1)}
                className="w-full bg-studio-surface-2 border border-studio-border rounded py-2 px-3 text-sm text-studio-text focus:outline-none focus:border-studio-accent transition-colors"
              />
            </div>
            
            {/* Separation Rules */}
            <div className="pt-2 border-t border-studio-border/40">
              <div className="text-xs font-semibold text-studio-text mb-2">{dict.settingsAutoDj.sepRulesTitle}</div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] text-studio-text-dim mb-1">{dict.settingsAutoDj.artistMin}</label>
                  <input
                    type="number"
                    min="0"
                    value={artistSep}
                    onChange={(e) => setArtistSep(parseInt(e.target.value) || 0)}
                    className="w-full bg-studio-surface-2 border border-studio-border rounded py-1.5 px-2.5 text-xs text-studio-text"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-studio-text-dim mb-1">{dict.settingsAutoDj.titleMin}</label>
                  <input
                    type="number"
                    min="0"
                    value={titleSep}
                    onChange={(e) => setTitleSep(parseInt(e.target.value) || 0)}
                    className="w-full bg-studio-surface-2 border border-studio-border rounded py-1.5 px-2.5 text-xs text-studio-text"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-studio-text-dim mb-1">{dict.settingsAutoDj.genreMin}</label>
                  <input
                    type="number"
                    min="0"
                    value={genreSep}
                    onChange={(e) => setGenreSep(parseInt(e.target.value) || 0)}
                    className="w-full bg-studio-surface-2 border border-studio-border rounded py-1.5 px-2.5 text-xs text-studio-text"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-studio-text-dim mb-1">{dict.settingsAutoDj.bpmMin}</label>
                  <input
                    type="number"
                    min="0"
                    value={bpmSep}
                    onChange={(e) => setBpmSep(parseInt(e.target.value) || 0)}
                    className="w-full bg-studio-surface-2 border border-studio-border rounded py-1.5 px-2.5 text-xs text-studio-text"
                  />
                </div>
              </div>
            </div>

            {/* Real-time Auto-Save & Restore Defaults */}
            <SettingsSyncBar
              saving={saving}
              saved={saved}
              onRestoreDefaults={handleRestoreDefaults}
            />
          </div>
        </div>
        {/* Hourly Format Clocks Section */}
        <div className="bg-studio-surface p-5 rounded-lg border border-studio-border space-y-3">
          <h4 className="text-sm font-semibold text-studio-text flex items-center gap-2 border-b border-studio-border/50 pb-2">
            <Clock className="w-4 h-4 text-studio-accent" />
            {dict.settingsAutoDj.hourlyClocksTitle}
          </h4>
          <div className="grid grid-cols-3 gap-2">
            <input
              type="text"
              placeholder={dict.settingsAutoDj.clockNamePlaceholder}
              value={newClockName}
              onChange={(e) => setNewClockName(e.target.value)}
              className="bg-studio-surface-2 border border-studio-border rounded py-1.5 px-2 text-xs text-studio-text"
            />
            <input
              type="number"
              min="0"
              max="23"
              value={newClockHour}
              onChange={(e) => setNewClockHour(parseInt(e.target.value) || 0)}
              className="bg-studio-surface-2 border border-studio-border rounded py-1.5 px-2 text-xs text-studio-text"
              title="Hour of day (0-23)"
            />
            <input
              type="text"
              value={newClockSlots}
              onChange={(e) => setNewClockSlots(e.target.value)}
              className="bg-studio-surface-2 border border-studio-border rounded py-1.5 px-2 text-xs text-studio-text uppercase font-mono"
            />
          </div>
          <button
            type="button"
            onClick={handleCreateClock}
            className="w-full py-1.5 text-xs rounded bg-studio-accent/20 text-studio-accent border border-studio-accent/30 hover:bg-studio-accent/30"
          >
            {dict.settingsAutoDj.addHourlyClock}
          </button>
          {clocks.length > 0 && (
            <div className="space-y-1.5 pt-1">
              {clocks.map((c) => (
                <div key={c.id} className="flex items-center justify-between text-xs bg-studio-surface-2 px-3 py-2 rounded">
                  <div>
                    <span className="font-semibold text-studio-text">{c.name}</span>
                    <span className="text-studio-text-dim ml-2">({String(c.hour_of_day ?? 0).padStart(2, '0')}:00)</span>
                    <span className="font-mono text-studio-accent ml-2">{c.slots.join(', ')}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDeleteClock(c.id)}
                    className="text-red-600 dark:text-red-400 hover:text-red-700 dark:hover:text-red-300 text-xs"
                  >
                    {dict.settingsAutoDj.deleteBtn}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
