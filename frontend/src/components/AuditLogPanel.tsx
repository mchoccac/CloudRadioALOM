'use client';

import { useEffect, useState, useCallback } from 'react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface AuditRow {
  id: string;
  username: string;
  action: string;
  target: string;
  details: string;
  created_at: string;
}

export function AuditLogPanel() {
  const [logs, setLogs] = useState<AuditRow[]>([]);

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/audit-logs?limit=100`);
      if (res.ok) {
        const data = await res.json();
        setLogs(data.logs || []);
      }
    } catch {}
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div data-testid="audit-log-panel" className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-studio-text">Operational Audit Log</span>
        <div className="flex items-center gap-2">
          <button type="button" onClick={load} className="px-2.5 py-1 text-xs rounded bg-studio-surface-2 text-studio-text">
            ↻ Refresh
          </button>
          <a
            href={`${API_BASE}/api/audit-logs/export`}
            className="px-2.5 py-1 text-xs rounded bg-studio-accent text-white"
          >
            Export CSV
          </a>
        </div>
      </div>
      <div className="max-h-64 overflow-y-auto border border-studio-border rounded-lg divide-y divide-studio-border/50 text-xs">
        {logs.length === 0 ? (
          <div className="p-4 text-center text-studio-text-dim">No audit records yet.</div>
        ) : (
          logs.map((row) => (
            <div key={row.id} className="px-3 py-2 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="font-medium text-studio-text truncate">
                  <span className="text-studio-accent">{row.username}</span> · {row.action}
                  {row.target ? ` (${row.target})` : ''}
                </div>
                {row.details && <div className="text-[10px] text-studio-text-dim truncate">{row.details}</div>}
              </div>
              <span className="text-[10px] font-mono text-studio-text-dim shrink-0">
                {row.created_at ? new Date(row.created_at).toLocaleTimeString() : ''}
              </span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
