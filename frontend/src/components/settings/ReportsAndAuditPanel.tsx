'use client';

import React, { useState, useEffect } from 'react';
import { ReportGeneratorPanel } from './ReportGeneratorPanel';
import RoyaltyReportsPanel from '../RoyaltyReportsPanel';
import { useI18n } from '../../lib/I18nContext';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface Props {
  onClose?: () => void;
}

export function ReportsAndAuditPanel({ onClose }: Props) {
  const { dict, t } = useI18n();
  const [subTab, setSubTab] = useState<'playback' | 'royalty' | 'audience'>('playback');
  const [audience, setAudience] = useState<{
    latest_listeners: number;
    peak_listeners: number;
    avg_listeners: number;
    snapshots: Array<{ id: number; recorded_at: string; listeners: number; mount: string; current_track: string }>;
  } | null>(null);
  const [cloudStatus, setCloudStatus] = useState<{ configured: boolean; bucket?: string } | null>(null);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);

  useEffect(() => {
    if (subTab !== 'audience') return;
    fetch(`${API_BASE}/api/reports/audience`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setAudience(d))
      .catch(() => {});
    fetch(`${API_BASE}/api/archive/cloud-status`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setCloudStatus(d))
      .catch(() => {});
  }, [subTab]);

  const handleCloudSync = async () => {
    setSyncMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/archive/cloud-sync`, { method: 'POST' });
      const data = await res.json();
      setSyncMsg(data.configured ? t(dict.settingsReports.s3Synced, { count: data.uploaded }) : dict.settingsReports.s3NotConfigured);
    } catch {
      setSyncMsg(dict.settingsReports.cloudSyncFailed);
    }
  };

  return (
    <div className="flex flex-col h-full bg-studio-surface text-studio-text">
      {/* Sub-tabs */}
      <div className="flex border-b border-studio-border">
        <button
          onClick={() => setSubTab('playback')}
          className={`flex-1 px-3 py-3 text-[11px] uppercase tracking-wider font-bold transition-colors ${
            subTab === 'playback'
              ? 'text-studio-accent border-b-2 border-studio-accent'
              : 'text-studio-text-dim hover:text-studio-text'
          }`}
        >
          {dict.settingsReports.playbackTab}
        </button>
        <button
          onClick={() => setSubTab('royalty')}
          className={`flex-1 px-3 py-3 text-[11px] uppercase tracking-wider font-bold transition-colors ${
            subTab === 'royalty'
              ? 'text-studio-accent border-b-2 border-studio-accent'
              : 'text-studio-text-dim hover:text-studio-text'
          }`}
        >
          {dict.settingsReports.royaltyTab}
        </button>
        <button
          onClick={() => setSubTab('audience')}
          className={`flex-1 px-3 py-3 text-[11px] uppercase tracking-wider font-bold transition-colors ${
            subTab === 'audience'
              ? 'text-studio-accent border-b-2 border-studio-accent'
              : 'text-studio-text-dim hover:text-studio-text'
          }`}
        >
          {dict.settingsReports.audienceTab}
        </button>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto">
        {subTab === 'playback' && <ReportGeneratorPanel onClose={onClose} />}
        {subTab === 'royalty' && <RoyaltyReportsPanel />}
        {subTab === 'audience' && (
          <div className="p-4 space-y-4 text-xs">
            <div className="grid grid-cols-3 gap-2">
              <div className="p-3 rounded bg-studio-surface-2/60 border border-studio-border">
                <div className="text-[10px] text-studio-text-dim">{dict.settingsReports.currentListeners}</div>
                <div className="text-lg font-bold text-studio-accent">{audience?.latest_listeners ?? 0}</div>
              </div>
              <div className="p-3 rounded bg-studio-surface-2/60 border border-studio-border">
                <div className="text-[10px] text-studio-text-dim">{dict.settingsReports.peakListeners}</div>
                <div className="text-lg font-bold text-studio-text">{audience?.peak_listeners ?? 0}</div>
              </div>
              <div className="p-3 rounded bg-studio-surface-2/60 border border-studio-border">
                <div className="text-[10px] text-studio-text-dim">{dict.settingsReports.average}</div>
                <div className="text-lg font-bold text-studio-text">{audience?.avg_listeners ?? 0}</div>
              </div>
            </div>

            <div className="p-3 rounded bg-studio-surface-2/40 border border-studio-border space-y-2">
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-semibold text-studio-text">{dict.settingsReports.cloudBackupTitle}</div>
                  <div className="text-[11px] text-studio-text-dim">
                    {cloudStatus?.configured ? t(dict.settingsReports.statusConfigured, { bucket: cloudStatus.bucket || '' }) : dict.settingsReports.statusLocal}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleCloudSync}
                  className="px-3 py-1.5 rounded bg-studio-accent text-white font-semibold hover:bg-studio-accent/80"
                >
                  {dict.settingsReports.syncArchive}
                </button>
              </div>
              {syncMsg && <div className="text-[11px] text-studio-accent">{syncMsg}</div>}
            </div>

            <div className="space-y-1">
              <div className="font-semibold text-studio-text-dim uppercase text-[10px]">{dict.settingsReports.recentSnapshots}</div>
              {(!audience || audience.snapshots.length === 0) ? (
                <div className="text-studio-text-dim py-4 text-center">{dict.settingsReports.noSnapshots}</div>
              ) : (
                <div className="divide-y divide-studio-border/40 border border-studio-border rounded">
                  {audience.snapshots.slice(0, 15).map((s) => (
                    <div key={s.id} className="flex items-center justify-between px-3 py-2">
                      <span className="truncate flex-1">{s.current_track || s.mount}</span>
                      <span className="font-mono font-bold text-studio-accent ml-2">{s.listeners}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
