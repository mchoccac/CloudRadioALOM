/**
 * Cloud Radio ALOM - Royalty Reports Panel Component
 *
 * Provides a UI for viewing and exporting royalty logs (BMI/ASCAP/SGAE/SoundExchange).
 * Integrates with the existing reports section.
 *
 * Features:
 *   - Date range pickers
 *   - Preview table with pagination
 *   - Export buttons (CSV / XML)
 *   - Filter by artist or ISRC
 */

'use client';

import React, { useState, useEffect, useCallback } from 'react';
import {
  todayISO,
  daysAgoISO,
} from '@/lib/useReports';
import { useI18n } from '@/lib/I18nContext';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Types ──────────────────────────────────────────────────────

interface RoyaltyLogItem {
  id: string;
  track_id: string | null;
  filename: string;
  title: string;
  artist: string;
  album: string;
  isrc: string;
  composer: string;
  publisher: string;
  file_extension: string;
  file_type: string;
  duration: number;
  duration_played: number | null;
  played_at: string | null;
}

interface RoyaltyLogResponse {
  items: RoyaltyLogItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// ─── API Functions ──────────────────────────────────────────────

async function fetchRoyaltyLogs(
  start_date: string,
  end_date: string,
  page: number = 1,
  page_size: number = 50,
  artist?: string,
  isrc?: string
): Promise<RoyaltyLogResponse> {
  const query = new URLSearchParams();
  if (start_date) query.set('start_date', start_date);
  if (end_date) query.set('end_date', end_date);
  query.set('page', String(page));
  query.set('page_size', String(page_size));
  if (artist) query.set('artist', artist);
  if (isrc) query.set('isrc', isrc);

  const response = await fetch(
    `${API_BASE}/api/reports/royalty?${query.toString()}`,
    { credentials: 'include' }
  );

  if (!response.ok) {
    throw new Error(`Error fetching royalty logs: ${response.statusText}`);
  }

  return response.json();
}

async function downloadRoyaltyExport(
  start_date: string,
  end_date: string,
  format: 'csv' | 'xml'
): Promise<void> {
  const query = new URLSearchParams();
  if (start_date) query.set('start_date', start_date);
  if (end_date) query.set('end_date', end_date);
  query.set('format', format);

  const url = `${API_BASE}/api/reports/royalty/export?${query.toString()}`;

  try {
    const response = await fetch(url, { credentials: 'include' });

    if (!response.ok) {
      const errorText = await response.text().catch(() => 'Unknown error');
      throw new Error(`Error ${response.status}: ${errorText}`);
    }

    const disposition = response.headers.get('Content-Disposition');
    let filename = `royalty_report_${start_date || 'all'}_to_${end_date || 'all'}.${format}`;
    if (disposition) {
      const match = disposition.match(/filename="?(.+?)"?$/);
      if (match) {
        filename = match[1];
      }
    }

    const blob = await response.blob();
    const blobUrl = URL.createObjectURL(blob);

    const anchor = document.createElement('a');
    anchor.href = blobUrl;
    anchor.download = filename;
    anchor.style.display = 'none';
    document.body.appendChild(anchor);
    anchor.click();

    setTimeout(() => {
      document.body.removeChild(anchor);
      URL.revokeObjectURL(blobUrl);
    }, 100);
  } catch (err) {
    console.error('Royalty export download failed:', err);
    throw err;
  }
}

// ─── Component ──────────────────────────────────────────────────

const PRESET_RANGES: { labelKey: 'presetToday' | 'preset7Days' | 'preset30Days' | 'presetThisMonth'; getValue: () => { start: string; end: string } }[] = [
  { labelKey: 'presetToday', getValue: () => ({ start: todayISO(), end: todayISO() }) },
  { labelKey: 'preset7Days', getValue: () => ({ start: daysAgoISO(7), end: todayISO() }) },
  { labelKey: 'preset30Days', getValue: () => ({ start: daysAgoISO(30), end: todayISO() }) },
  { labelKey: 'presetThisMonth', getValue: () => {
    const now = new Date();
    const start = new Date(now.getFullYear(), now.getMonth(), 1);
    return { start: start.toISOString().split('T')[0], end: todayISO() };
  }},
];

export default function RoyaltyReportsPanel() {
  const { dict, t } = useI18n();
  const [startDate, setStartDate] = useState(daysAgoISO(7));
  const [endDate, setEndDate] = useState(todayISO());
  const [artistFilter, setArtistFilter] = useState('');
  const [isrcFilter, setIsrcFilter] = useState('');

  const [data, setData] = useState<RoyaltyLogResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [exportingCsv, setExportingCsv] = useState(false);
  const [exportingXml, setExportingXml] = useState(false);

  // Fetch royalty logs
  const loadData = useCallback(async () => {
    if (!startDate || !endDate) return;

    setLoading(true);
    setError(null);

    try {
      const result = await fetchRoyaltyLogs(
        startDate,
        endDate,
        page,
        50,
        artistFilter || undefined,
        isrcFilter || undefined
      );
      setData(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error loading data.');
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, page, artistFilter, isrcFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Reset to page 1 when filters change
  useEffect(() => {
    setPage(1);
  }, [startDate, endDate, artistFilter, isrcFilter]);

  const handlePreset = useCallback((preset: typeof PRESET_RANGES[0]) => {
    const { start, end } = preset.getValue();
    setStartDate(start);
    setEndDate(end);
  }, []);

  const handleExport = useCallback(async (format: 'csv' | 'xml') => {
    if (!startDate || !endDate) {
      setError('Select a date range.');
      return;
    }

    if (format === 'csv') setExportingCsv(true);
    else setExportingXml(true);
    setError(null);

    try {
      await downloadRoyaltyExport(startDate, endDate, format);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Error exporting ${format.toUpperCase()}.`);
    } finally {
      setExportingCsv(false);
      setExportingXml(false);
    }
  }, [startDate, endDate]);

  // Format date for display
  const formatDate = (isoStr: string | null) => {
    if (!isoStr) return '—';
    try {
      const d = new Date(isoStr);
      return d.toLocaleString('es', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
    } catch {
      return isoStr;
    }
  };

  return (
    <div className="p-4 space-y-6">
      <h2 className="text-xl font-bold text-studio-text">{dict.settingsReports.royaltyTitle}</h2>
      <p className="text-sm text-studio-text-dim">
        {dict.settingsReports.royaltyDesc}
      </p>

      {/* Preset date ranges */}
      <div className="flex flex-wrap gap-2">
        {PRESET_RANGES.map((preset) => (
          <button
            key={preset.labelKey}
            onClick={() => handlePreset(preset)}
            className="px-3 py-1.5 text-sm bg-studio-surface-2 hover:bg-studio-border text-studio-text rounded transition-colors"
          >
            {dict.settingsReports[preset.labelKey]}
          </button>
        ))}
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.startDate}</label>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.endDate}</label>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.artistFilter}</label>
          <input
            type="text"
            value={artistFilter}
            onChange={(e) => setArtistFilter(e.target.value)}
            placeholder="e.g.: The Beatles"
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.isrcFilter}</label>
          <input
            type="text"
            value={isrcFilter}
            onChange={(e) => setIsrcFilter(e.target.value)}
            placeholder="e.g.: USUMV0800001"
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          />
        </div>
      </div>

      {/* Export buttons */}
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-studio-text-dim">{dict.settingsReports.exportLabel}</span>
        <button
          onClick={() => handleExport('csv')}
          disabled={exportingCsv}
          className="px-5 py-2 bg-green-700 hover:bg-green-600 disabled:bg-studio-surface-2 disabled:text-studio-text-dim text-white rounded font-medium transition-colors text-sm"
        >
          {exportingCsv ? dict.settingsReports.exporting : dict.settingsReports.downloadCsv}
        </button>
        <button
          onClick={() => handleExport('xml')}
          disabled={exportingXml}
          className="px-5 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-studio-surface-2 disabled:text-studio-text-dim text-white rounded font-medium transition-colors text-sm"
        >
          {exportingXml ? dict.settingsReports.exporting : dict.settingsReports.downloadXml}
        </button>
      </div>

      {/* Error message */}
      {error && (
        <div className="p-3 bg-red-500/15 border border-red-500/30 rounded text-red-700 dark:text-red-300 text-sm">
          {error}
        </div>
      )}

      {/* Preview table */}
      <div className="bg-studio-surface-2/40 rounded-lg border border-studio-border overflow-hidden">
        <div className="p-3 border-b border-studio-border flex items-center justify-between">
          <h3 className="text-lg font-semibold text-studio-text">
            {dict.settingsReports.previewTitle}
            {data && (
              <span className="text-sm font-normal text-studio-text-dim ml-2">
                {t(dict.settingsReports.recordsCount, { count: data.total })}
              </span>
            )}
          </h3>

          {/* Pagination */}
          {data && data.total_pages > 1 && (
            <div className="flex items-center gap-2 text-sm">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="px-2 py-1 bg-studio-surface-2 hover:bg-studio-border disabled:opacity-50 disabled:cursor-not-allowed rounded text-studio-text"
              >
                ◀
              </button>
              <span className="text-studio-text-dim">
                {t(dict.settingsReports.pageOf, { page: data.page, total: data.total_pages })}
              </span>
              <button
                onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                disabled={page >= data.total_pages}
                className="px-2 py-1 bg-studio-surface-2 hover:bg-studio-border disabled:opacity-50 disabled:cursor-not-allowed rounded text-studio-text"
              >
                ▶
              </button>
            </div>
          )}
        </div>

        {loading ? (
          <div className="p-8 text-center text-studio-text-dim animate-pulse">
            {dict.settingsReports.loadingRoyalties}
          </div>
        ) : data && data.items.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-studio-surface-2 text-studio-text-dim uppercase text-xs">
                  <th className="px-3 py-2 text-left">{dict.settingsReports.colDateTime}</th>
                  <th className="px-3 py-2 text-left">{dict.settingsReports.colArtist}</th>
                  <th className="px-3 py-2 text-left">{dict.settingsReports.colTitle}</th>
                  <th className="px-3 py-2 text-left">{dict.settingsReports.colAlbum}</th>
                  <th className="px-3 py-2 text-left">{dict.settingsReports.colIsrc}</th>
                  <th className="px-3 py-2 text-left">{dict.settingsReports.colComposer}</th>
                  <th className="px-3 py-2 text-right">{dict.settingsReports.colDuration}</th>
                  <th className="px-3 py-2 text-right">{dict.settingsReports.colPlayed}</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr
                    key={item.id}
                    className="border-t border-studio-border/50 hover:bg-studio-surface-2/60 transition-colors"
                  >
                    <td className="px-3 py-2 text-studio-text-dim whitespace-nowrap">
                      {formatDate(item.played_at)}
                    </td>
                    <td className="px-3 py-2 text-studio-text font-medium">
                      {item.artist}
                    </td>
                    <td className="px-3 py-2 text-studio-text">
                      {item.title}
                    </td>
                    <td className="px-3 py-2 text-studio-text-dim">
                      {item.album || '—'}
                    </td>
                    <td className="px-3 py-2 text-studio-text-dim font-mono text-xs">
                      {item.isrc || '—'}
                    </td>
                    <td className="px-3 py-2 text-studio-text-dim">
                      {item.composer || '—'}
                    </td>
                    <td className="px-3 py-2 text-studio-text-dim text-right whitespace-nowrap">
                      {formatDuration(item.duration)}
                    </td>
                    <td className="px-3 py-2 text-studio-text-dim text-right whitespace-nowrap">
                      {item.duration_played != null
                        ? formatDuration(item.duration_played)
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-8 text-center text-studio-text-dim">
            {dict.settingsReports.noRoyaltyRecords}
          </div>
        )}
      </div>

      {/* Summary info */}
      {data && data.total > 0 && (
        <div className="bg-studio-surface-2/30 rounded-lg p-4 border border-studio-border/50">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-center">
            <div>
              <div className="text-2xl font-bold text-blue-600 dark:text-blue-400">{data.total}</div>
              <div className="text-xs text-studio-text-dim mt-1">{dict.settingsReports.totalPlays}</div>
            </div>
            <div>
              <div className="text-2xl font-bold text-emerald-600 dark:text-green-400">{data.page_size}</div>
              <div className="text-xs text-studio-text-dim mt-1">{dict.settingsReports.perPage}</div>
            </div>
            <div>
              <div className="text-2xl font-bold text-amber-600 dark:text-yellow-400">{data.total_pages}</div>
              <div className="text-xs text-studio-text-dim mt-1">{dict.settingsReports.pagesLabel}</div>
            </div>
            <div>
              <div className="text-2xl font-bold text-purple-600 dark:text-purple-400">{data.items.length}</div>
              <div className="text-xs text-studio-text-dim mt-1">{dict.settingsReports.showingLabel}</div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/** Format seconds to mm:ss or h:mm:ss */
function formatDuration(totalSeconds: number): string {
  if (!totalSeconds || totalSeconds <= 0) return '0:00';
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const secs = Math.floor(totalSeconds % 60);
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }
  return `${minutes}:${String(secs).padStart(2, '0')}`;
}
