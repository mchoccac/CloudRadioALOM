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

const PRESET_RANGES = [
  { label: 'Today', getValue: () => ({ start: todayISO(), end: todayISO() }) },
  { label: 'Last 7 days', getValue: () => ({ start: daysAgoISO(7), end: todayISO() }) },
  { label: 'Last 30 days', getValue: () => ({ start: daysAgoISO(30), end: todayISO() }) },
  { label: 'This month', getValue: () => {
    const now = new Date();
    const start = new Date(now.getFullYear(), now.getMonth(), 1);
    return { start: start.toISOString().split('T')[0], end: todayISO() };
  }},
];

export default function RoyaltyReportsPanel() {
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
      <h2 className="text-xl font-bold text-white">🎵 Royalty Reports</h2>
      <p className="text-sm text-gray-400">
        Playback history of music tracks for reporting to BMI, ASCAP, SGAE, and SoundExchange.
        Only <strong>Music</strong> tracks are included (excludes Jingles, Commercials, Beds, etc.).
      </p>

      {/* Preset date ranges */}
      <div className="flex flex-wrap gap-2">
        {PRESET_RANGES.map((preset) => (
          <button
            key={preset.label}
            onClick={() => handlePreset(preset)}
            className="px-3 py-1.5 text-sm bg-gray-700 hover:bg-gray-600 text-gray-200 rounded transition-colors"
          >
            {preset.label}
          </button>
        ))}
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <div>
          <label className="block text-sm text-gray-400 mb-1">Start date</label>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded text-white text-sm focus:border-blue-500 focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-sm text-gray-400 mb-1">End date</label>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded text-white text-sm focus:border-blue-500 focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-sm text-gray-400 mb-1">Artist (filter)</label>
          <input
            type="text"
            value={artistFilter}
            onChange={(e) => setArtistFilter(e.target.value)}
            placeholder="e.g.: The Beatles"
            className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded text-white text-sm focus:border-blue-500 focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-sm text-gray-400 mb-1">ISRC (filter)</label>
          <input
            type="text"
            value={isrcFilter}
            onChange={(e) => setIsrcFilter(e.target.value)}
            placeholder="e.g.: USUMV0800001"
            className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded text-white text-sm focus:border-blue-500 focus:outline-none"
          />
        </div>
      </div>

      {/* Export buttons */}
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-gray-400">Export:</span>
        <button
          onClick={() => handleExport('csv')}
          disabled={exportingCsv}
          className="px-5 py-2 bg-green-700 hover:bg-green-600 disabled:bg-gray-600 text-white rounded font-medium transition-colors text-sm"
        >
          {exportingCsv ? 'Exporting...' : '📥 Download CSV'}
        </button>
        <button
          onClick={() => handleExport('xml')}
          disabled={exportingXml}
          className="px-5 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-gray-600 text-white rounded font-medium transition-colors text-sm"
        >
          {exportingXml ? 'Exporting...' : '📥 Download XML'}
        </button>
      </div>

      {/* Error message */}
      {error && (
        <div className="p-3 bg-red-900/50 border border-red-700 rounded text-red-300 text-sm">
          {error}
        </div>
      )}

      {/* Preview table */}
      <div className="bg-gray-800/50 rounded-lg border border-gray-700 overflow-hidden">
        <div className="p-3 border-b border-gray-700 flex items-center justify-between">
          <h3 className="text-lg font-semibold text-white">
            📋 Preview
            {data && (
              <span className="text-sm font-normal text-gray-400 ml-2">
                ({data.total} records)
              </span>
            )}
          </h3>

          {/* Pagination */}
          {data && data.total_pages > 1 && (
            <div className="flex items-center gap-2 text-sm">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="px-2 py-1 bg-gray-700 hover:bg-gray-600 disabled:opacity-50 disabled:cursor-not-allowed rounded text-gray-300"
              >
                ◀
              </button>
              <span className="text-gray-400">
                Page {data.page} of {data.total_pages}
              </span>
              <button
                onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                disabled={page >= data.total_pages}
                className="px-2 py-1 bg-gray-700 hover:bg-gray-600 disabled:opacity-50 disabled:cursor-not-allowed rounded text-gray-300"
              >
                ▶
              </button>
            </div>
          )}
        </div>

        {loading ? (
          <div className="p-8 text-center text-gray-400 animate-pulse">
            Loading royalty records...
          </div>
        ) : data && data.items.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-gray-800 text-gray-400 uppercase text-xs">
                  <th className="px-3 py-2 text-left">Date/Time</th>
                  <th className="px-3 py-2 text-left">Artist</th>
                  <th className="px-3 py-2 text-left">Title</th>
                  <th className="px-3 py-2 text-left">Album</th>
                  <th className="px-3 py-2 text-left">ISRC</th>
                  <th className="px-3 py-2 text-left">Composer</th>
                  <th className="px-3 py-2 text-right">Duration</th>
                  <th className="px-3 py-2 text-right">Played</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr
                    key={item.id}
                    className="border-t border-gray-700/50 hover:bg-gray-700/30 transition-colors"
                  >
                    <td className="px-3 py-2 text-gray-300 whitespace-nowrap">
                      {formatDate(item.played_at)}
                    </td>
                    <td className="px-3 py-2 text-white font-medium">
                      {item.artist}
                    </td>
                    <td className="px-3 py-2 text-gray-200">
                      {item.title}
                    </td>
                    <td className="px-3 py-2 text-gray-400">
                      {item.album || '—'}
                    </td>
                    <td className="px-3 py-2 text-gray-400 font-mono text-xs">
                      {item.isrc || '—'}
                    </td>
                    <td className="px-3 py-2 text-gray-400">
                      {item.composer || '—'}
                    </td>
                    <td className="px-3 py-2 text-gray-300 text-right whitespace-nowrap">
                      {formatDuration(item.duration)}
                    </td>
                    <td className="px-3 py-2 text-gray-300 text-right whitespace-nowrap">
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
          <div className="p-8 text-center text-gray-500">
            No royalty records found in the selected period.
          </div>
        )}
      </div>

      {/* Summary info */}
      {data && data.total > 0 && (
        <div className="bg-gray-800/30 rounded-lg p-4 border border-gray-700/50">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-center">
            <div>
              <div className="text-2xl font-bold text-blue-400">{data.total}</div>
              <div className="text-xs text-gray-400 mt-1">Total plays</div>
            </div>
            <div>
              <div className="text-2xl font-bold text-green-400">{data.page_size}</div>
              <div className="text-xs text-gray-400 mt-1">Per page</div>
            </div>
            <div>
              <div className="text-2xl font-bold text-yellow-400">{data.total_pages}</div>
              <div className="text-xs text-gray-400 mt-1">Pages</div>
            </div>
            <div>
              <div className="text-2xl font-bold text-purple-400">{data.items.length}</div>
              <div className="text-xs text-gray-400 mt-1">Showing</div>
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
