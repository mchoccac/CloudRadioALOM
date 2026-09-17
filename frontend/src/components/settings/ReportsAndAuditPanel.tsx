'use client';

import React, { useState } from 'react';
import { ReportGeneratorPanel } from './ReportGeneratorPanel';
import RoyaltyReportsPanel from '../RoyaltyReportsPanel';

interface Props {
  onClose?: () => void;
}

export function ReportsAndAuditPanel({ onClose }: Props) {
  const [subTab, setSubTab] = useState<'playback' | 'royalty'>('playback');

  return (
    <div className="flex flex-col h-full bg-studio-surface text-studio-text">
      {/* Sub-tabs */}
      <div className="flex border-b border-studio-border">
        <button
          onClick={() => setSubTab('playback')}
          className={`flex-1 px-4 py-3 text-[11px] uppercase tracking-wider font-bold transition-colors ${
            subTab === 'playback'
              ? 'text-studio-accent border-b-2 border-studio-accent'
              : 'text-studio-text-dim hover:text-studio-text'
          }`}
        >
          📋 Playback Reports
        </button>
        <button
          onClick={() => setSubTab('royalty')}
          className={`flex-1 px-4 py-3 text-[11px] uppercase tracking-wider font-bold transition-colors ${
            subTab === 'royalty'
              ? 'text-studio-accent border-b-2 border-studio-accent'
              : 'text-studio-text-dim hover:text-studio-text'
          }`}
        >
          🎵 Royalty Reports
        </button>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto">
        {subTab === 'playback' ? (
          <ReportGeneratorPanel onClose={onClose} />
        ) : (
          <RoyaltyReportsPanel />
        )}
      </div>
    </div>
  );
}
