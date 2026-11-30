/**
 * Cloud Radio ALOM - Reports Panel Component
 *
 * Provides a UI for generating playback history reports and viewing statistics.
 * Accessible from the admin panel.
 */

'use client';

import React, { useState, useEffect, useCallback } from 'react';
import { useI18n } from '@/lib/I18nContext';
import {
  downloadReport,
  fetchReportStats,
  todayISO,
  daysAgoISO,
  ReportStats,
  ReportBreakdownItem,
} from '@/lib/useReports';

type ReportFormat = 'csv' | 'html' | 'txt';

interface ReportFormState {
  start_date: string;
  end_date: string;
  file_type: string;
  search_query: string;
  format: ReportFormat;
}

const FILE_TYPE_OPTIONS: { value: string; labelKey: 'allTypes' | 'typeMusic' | 'typeCommercials' | 'typeJingles' | 'typeStationIds' }[] = [
  { value: '', labelKey: 'allTypes' },
  { value: 'Music', labelKey: 'typeMusic' },
  { value: 'Commercial', labelKey: 'typeCommercials' },
  { value: 'Jingle', labelKey: 'typeJingles' },
  { value: 'Station ID', labelKey: 'typeStationIds' },
];

const FORMAT_OPTIONS: { value: ReportFormat; label: string; icon: string }[] = [
  { value: 'csv', label: 'CSV', icon: '📊' },
  { value: 'html', label: 'HTML', icon: '🌐' },
  { value: 'txt', label: 'TXT', icon: '📄' },
];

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

export default function ReportsPanel() {
  const { dict, t } = useI18n();
  const [form, setForm] = useState<ReportFormState>({
    start_date: daysAgoISO(7),
    end_date: todayISO(),
    file_type: '',
    search_query: '',
    format: 'csv',
  });

  const [stats, setStats] = useState<ReportStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);

  // Fetch stats when date range changes
  useEffect(() => {
    if (!form.start_date || !form.end_date) return;

    let cancelled = false;
    setLoading(true);
    setError(null);

    fetchReportStats(form.start_date, form.end_date)
      .then((data) => {
        if (!cancelled) setStats(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => { cancelled = true; };
  }, [form.start_date, form.end_date]);

  const handlePreset = useCallback((preset: typeof PRESET_RANGES[0]) => {
    const { start, end } = preset.getValue();
    setForm((prev) => ({ ...prev, start_date: start, end_date: end }));
  }, []);

  const handleGenerate = useCallback(async () => {
    if (!form.start_date || !form.end_date) {
      setError('Selecciona un rango de fechas.');
      return;
    }

    setGenerating(true);
    setError(null);

    try {
      await downloadReport({
        start_date: form.start_date,
        end_date: form.end_date,
        file_type: form.file_type || undefined,
        search_query: form.search_query || undefined,
        format: form.format,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error al generar el reporte.');
    } finally {
      setGenerating(false);
    }
  }, [form]);

  return (
    <div className="p-4 space-y-6">
      <h2 className="text-xl font-bold text-studio-text">📋 {dict.settingsReports.playbackReportsTitle}</h2>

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

      {/* Form */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Start Date */}
        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.startDate}</label>
          <input
            type="date"
            value={form.start_date}
            onChange={(e) => setForm((p) => ({ ...p, start_date: e.target.value }))}
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          />
        </div>

        {/* End Date */}
        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.endDate}</label>
          <input
            type="date"
            value={form.end_date}
            onChange={(e) => setForm((p) => ({ ...p, end_date: e.target.value }))}
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          />
        </div>

        {/* File Type Filter */}
        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.fileType}</label>
          <select
            value={form.file_type}
            onChange={(e) => setForm((p) => ({ ...p, file_type: e.target.value }))}
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          >
            {FILE_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{dict.settingsReports[opt.labelKey]}</option>
            ))}
          </select>
        </div>

        {/* Search Query */}
        <div>
          <label className="block text-sm text-studio-text-dim mb-1">{dict.settingsReports.searchLabel}</label>
          <input
            type="text"
            value={form.search_query}
            onChange={(e) => setForm((p) => ({ ...p, search_query: e.target.value }))}
            placeholder={dict.settingsReports.searchPlaceholder}
            className="w-full px-3 py-2 bg-studio-surface-2 border border-studio-border rounded text-studio-text text-sm focus:border-studio-accent focus:outline-none"
          />
        </div>
      </div>

      {/* Format selector + Generate button */}
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-studio-text-dim">{dict.settingsReports.formatLabel}</span>
        <div className="flex gap-2">
          {FORMAT_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              onClick={() => setForm((p) => ({ ...p, format: opt.value }))}
              className={`px-3 py-1.5 text-sm rounded transition-colors ${
                form.format === opt.value
                  ? 'bg-blue-600 text-white'
                  : 'bg-studio-surface-2 text-studio-text-dim hover:bg-studio-border hover:text-studio-text'
              }`}
            >
              {opt.icon} {opt.label}
            </button>
          ))}
        </div>

        <button
          onClick={handleGenerate}
          disabled={generating}
          className="ml-auto px-6 py-2 bg-green-600 hover:bg-green-500 disabled:bg-studio-surface-2 disabled:text-studio-text-dim text-white rounded font-medium transition-colors"
        >
          {generating ? dict.settingsReports.generating : dict.settingsReports.downloadReport}
        </button>
      </div>

      {/* Error message */}
      {error && (
        <div className="p-3 bg-red-500/15 border border-red-500/30 rounded text-red-700 dark:text-red-300 text-sm">
          {error}
        </div>
      )}

      {/* Statistics Summary */}
      <div className="bg-studio-surface-2/50 rounded-lg p-4 border border-studio-border">
        <h3 className="text-lg font-semibold text-studio-text mb-3">{dict.settingsReports.periodSummary}</h3>

        {loading ? (
          <div className="text-studio-text-dim text-sm animate-pulse">{dict.settingsReports.loadingStats}</div>
        ) : stats ? (
          <div className="space-y-4">
            {/* Totals */}
            <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
              <div className="bg-studio-surface rounded p-3 text-center border border-studio-border/50">
                <div className="text-2xl font-bold text-blue-600 dark:text-blue-400">{stats.total_tracks}</div>
                <div className="text-xs text-studio-text-dim mt-1">{dict.settingsReports.tracksPlayed}</div>
              </div>
              <div className="bg-studio-surface rounded p-3 text-center border border-studio-border/50">
                <div className="text-2xl font-bold text-emerald-600 dark:text-green-400">{stats.total_play_time_formatted}</div>
                <div className="text-xs text-studio-text-dim mt-1">{dict.settingsReports.airTimeLabel}</div>
              </div>
              <div className="bg-studio-surface rounded p-3 text-center col-span-2 md:col-span-1 border border-studio-border/50">
                <div className="text-sm text-studio-text-dim">
                  {stats.start_date} → {stats.end_date}
                </div>
                <div className="text-xs text-studio-text-dim/70 mt-1">{dict.settingsReports.periodLabel}</div>
              </div>
            </div>

            {/* Breakdown by type */}
            {stats.breakdown.length > 0 && (
              <div>
                <h4 className="text-sm font-medium text-studio-text mb-2">{dict.settingsReports.breakdownByType}:</h4>
                <div className="space-y-2">
                  {stats.breakdown.map((item) => (
                    <div key={item.file_type} className="flex items-center gap-3">
                      <span className="text-sm text-studio-text w-28">{item.file_type}</span>
                      <div className="flex-1 bg-studio-surface-2 rounded-full h-2.5">
                        <div
                          className="bg-blue-500 h-2.5 rounded-full transition-all"
                          style={{
                            width: `${Math.min(
                              100,
                              (item.count / Math.max(...stats.breakdown.map((b) => b.count))) * 100
                            )}%`,
                          }}
                        />
                      </div>
                      <span className="text-xs text-studio-text-dim w-20 text-right">
                        {t(dict.settingsReports.tracksCountUnit, { count: item.count })}
                      </span>
                      <span className="text-xs text-studio-text-dim/70 w-16 text-right">
                        {formatSeconds(item.total_seconds)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="text-studio-text-dim text-sm">{dict.settingsReports.selectRangeStats}</div>
        )}
      </div>
    </div>
  );
}

/** Format seconds to a short human-readable string */
function formatSeconds(totalSeconds: number): string {
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m`;
  return `${Math.floor(totalSeconds)}s`;
}
