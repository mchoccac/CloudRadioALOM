'use client';

import { useEffect, useState, useCallback } from 'react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface SongRequestItem {
  id: string;
  artist: string;
  title: string;
  requester_name: string;
  message: string;
  status: string;
  created_at: string;
}

export function SongRequestsPanel() {
  const [requests, setRequests] = useState<SongRequestItem[]>([]);

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/requests`);
      if (res.ok) {
        const data = await res.json();
        setRequests(data.requests || []);
      }
    } catch {}
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (id: string, action: 'approve' | 'reject') => {
    await fetch(`${API_BASE}/api/requests/${id}/${action}`, { method: 'POST' });
    load();
  };

  return (
    <div data-testid="song-requests-panel" className="panel h-full flex flex-col p-3 gap-2 overflow-y-auto">
      <div className="flex items-center justify-between pb-1 border-b border-studio-border">
        <span className="text-xs font-semibold text-studio-text">📩 Song Requests</span>
        <button type="button" onClick={load} className="text-[10px] px-2 py-0.5 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-text">
          ↻
        </button>
      </div>
      {requests.length === 0 ? (
        <div className="text-xs text-studio-text-dim text-center py-6">No listener requests yet.</div>
      ) : (
        <div className="flex flex-col gap-2">
          {requests.map((r) => (
            <div key={r.id} className="rounded border border-studio-border bg-studio-surface-2/30 p-2 text-xs flex flex-col gap-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-studio-text truncate">{r.artist ? `${r.artist} - ${r.title}` : r.title}</span>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-studio-surface-2 text-studio-accent">{r.status}</span>
              </div>
              <div className="text-[10px] text-studio-text-dim">From: {r.requester_name}</div>
              {r.status === 'pending' && (
                <div className="flex items-center gap-1.5 pt-1">
                  <button type="button" onClick={() => act(r.id, 'approve')} className="px-2 py-0.5 rounded bg-emerald-600 text-white text-[10px]">
                    ✓ Approve
                  </button>
                  <button type="button" onClick={() => act(r.id, 'reject')} className="px-2 py-0.5 rounded bg-red-600/80 text-white text-[10px]">
                    ✕ Reject
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
