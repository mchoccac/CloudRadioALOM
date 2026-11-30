/**
 * Cloud Radio ALOM - Report Generator Panel
 *
 * UI for generating playback history reports and viewing statistics.
 * Styled consistently with the studio dark theme.
 */

'use client';

import React, { useState, useEffect, useCallback } from 'react';
import {
  FileSpreadsheet,
  FileCode,
  FileText,
  Download,
  Calendar,
  Filter,
  Search,
  Music,
  Clock,
  BarChart3,
  AlertCircle,
  RefreshCw,
} from 'lucide-react';
import { useI18n } from '../../lib/I18nContext';
import {
  downloadReport,
  fetchReportStats,
  todayISO,
  daysAgoISO,
  ReportStats,
} from '@/lib/useReports';

// ─── Types ─────────────────────────────────────────────────────────────

type ReportFormat = 'csv' | 'html' | 'txt';

interface ReportFormState {
  start_date: string;
  end_date: string;
  file_type: string;
  search_query: string;
}

const FILE_TYPE_OPTIONS: { value: string; labelKey: 'allTypes' | 'typeMusic' | 'typeCommercials' | 'typeJingles' | 'typeStationIds' }[] = [
  { value: '', labelKey: 'allTypes' },
  { value: 'Music', labelKey: 'typeMusic' },
  { value: 'Commercial', labelKey: 'typeCommercials' },
  { value: 'Jingle', labelKey: 'typeJingles' },
  { value: 'Station ID', labelKey: 'typeStationIds' },
];

const PRESET_RANGES: { labelKey: 'presetToday' | 'preset7Days' | 'preset30Days' | 'presetThisMonth'; getValue: () => { start: string; end: string } }[] = [
  { labelKey: 'presetToday', getValue: () => ({ start: todayISO(), end: todayISO() }) },
  { labelKey: 'preset7Days', getValue: () => ({ start: daysAgoISO(7), end: todayISO() }) },
  { labelKey: 'preset30Days', getValue: () => ({ start: daysAgoISO(30), end: todayISO() }) },
  {
    labelKey: 'presetThisMonth',
    getValue: () => {
      const now = new Date();
      const start = new Date(now.getFullYear(), now.getMonth(), 1);
      return { start: start.toISOString().split('T')[0], end: todayISO() };
    },
  },
];

// ─── Props ─────────────────────────────────────────────────────────────

interface ReportGeneratorPanelProps {
  onClose: () => void;
}

// ─── Component ─────────────────────────────────────────────────────────

export function ReportGeneratorPanel({ onClose }: ReportGeneratorPanelProps) {
  const { dict } = useI18n();
  const [form, setForm] = useState<ReportFormState>({
    start_date: daysAgoISO(7),
    end_date: todayISO(),
    file_type: '',
    search_query: '',
  });

  const [stats, setStats] = useState<ReportStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState<ReportFormat | null>(null);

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

    return () => {
      cancelled = true;
    };
  }, [form.start_date, form.end_date]);

  const handlePreset = useCallback((preset: (typeof PRESET_RANGES)[0]) => {
    const { start, end } = preset.getValue();
    setForm((prev) => ({ ...prev, start_date: start, end_date: end }));
  }, []);

  const handleExport = useCallback(
    async (format: ReportFormat) => {
      if (!form.start_date || !form.end_date) {
        setError('Select a date range.');
        return;
      }

      setGenerating(format);
      setError(null);

      try {
        await downloadReport({
          start_date: form.start_date,
          end_date: form.end_date,
          file_type: form.file_type || undefined,
          search_query: form.search_query || undefined,
          format,
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Error generating the report.');
      } finally {
        setGenerating(null);
      }
    },
    [form]
  );

  // ── Render ──────────────────────────────────────────────────────────

  return (
    <div className="text-studio-text">
      {/* ─── Header ─── */}
      <div className="px-4 py-3 bg-studio-surface-2/50 border-y border-studio-border/50">
        <h3 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider flex items-center gap-2">
          <BarChart3 className="w-3.5 h-3.5 text-studio-accent" />
          {dict.settingsReports.playbackReportsTitle}
        </h3>
        <p className="text-[9px] text-studio-text-dim/60 mt-0.5">
          {dict.settingsReports.playbackReportsDesc}
        </p>
      </div>

      {/* ─── Preset Date Ranges ─── */}
      <div className="px-4 pt-4">
        <div className="flex flex-wrap gap-1.5">
          {PRESET_RANGES.map((preset) => (
            <button
              key={preset.labelKey}
              onClick={() => handlePreset(preset)}
              className="px-2.5 py-1 text-[10px] font-medium rounded-md
                         bg-studio-surface-2 border border-studio-border
                         text-studio-text-dim hover:text-studio-text hover:border-studio-accent/50
                         transition-colors"
            >
              {dict.settingsReports[preset.labelKey]}
            </button>
          ))}
        </div>
      </div>

      {/* ─── Filters ─── */}
      <div className="p-4 space-y-3">
        <div className="grid grid-cols-2 gap-3">
          {/* Start Date */}
          <div>
            <label className="block text-[10px] text-studio-text-dim mb-1 flex items-center gap-1">
              <Calendar className="w-3 h-3" />
              {dict.settingsReports.startDate}
            </label>
            <input
              type="date"
              value={form.start_date}
              onChange={(e) => setForm((p) => ({ ...p, start_date: e.target.value }))}
              className="w-full px-2.5 py-1.5 text-[11px] rounded-md
                         bg-studio-surface-2 border border-studio-border
                         text-studio-text focus:outline-none focus:border-studio-accent"
            />
          </div>

          {/* End Date */}
          <div>
            <label className="block text-[10px] text-studio-text-dim mb-1 flex items-center gap-1">
              <Calendar className="w-3 h-3" />
              {dict.settingsReports.endDate}
            </label>
            <input
              type="date"
              value={form.end_date}
              onChange={(e) => setForm((p) => ({ ...p, end_date: e.target.value }))}
              className="w-full px-2.5 py-1.5 text-[11px] rounded-md
                         bg-studio-surface-2 border border-studio-border
                         text-studio-text focus:outline-none focus:border-studio-accent"
            />
          </div>
        </div>

        {/* File Type + Search */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-[10px] text-studio-text-dim mb-1 flex items-center gap-1">
              <Filter className="w-3 h-3" />
              {dict.settingsReports.fileType}
            </label>
            <select
              value={form.file_type}
              onChange={(e) => setForm((p) => ({ ...p, file_type: e.target.value }))}
              className="w-full px-2.5 py-1.5 text-[11px] rounded-md
                         bg-studio-surface-2 border border-studio-border
                         text-studio-text focus:outline-none focus:border-studio-accent"
            >
              {FILE_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {dict.settingsReports[opt.labelKey]}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[10px] text-studio-text-dim mb-1 flex items-center gap-1">
              <Search className="w-3 h-3" />
              {dict.settingsReports.searchLabel}
            </label>
            <input
              type="text"
              value={form.search_query}
              onChange={(e) => setForm((p) => ({ ...p, search_query: e.target.value }))}
              placeholder={dict.settingsReports.searchPlaceholder}
              className="w-full px-2.5 py-1.5 text-[11px] rounded-md
                         bg-studio-surface-2 border border-studio-border
                         text-studio-text placeholder:text-studio-text-dim/40
                         focus:outline-none focus:border-studio-accent"
            />
          </div>
        </div>
      </div>

      {/* ─── Export Buttons ─── */}
      <div className="px-4 pb-4">
        <label className="block text-[10px] text-studio-text-dim mb-2 flex items-center gap-1">
          <Download className="w-3 h-3" />
          {dict.settingsReports.exportReportLabel}
        </label>
        <div className="flex gap-2">
          <button
            onClick={() => handleExport('csv')}
            disabled={generating !== null}
            className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 text-[11px] font-medium rounded-md
                       bg-emerald-600/20 text-emerald-400 border border-emerald-600/30
                       hover:bg-emerald-600/30 hover:border-emerald-500/50
                       disabled:opacity-40 disabled:cursor-not-allowed
                       transition-colors"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            {generating === 'csv' ? dict.settingsReports.generating : 'CSV'}
          </button>
          <button
            onClick={() => handleExport('html')}
            disabled={generating !== null}
            className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 text-[11px] font-medium rounded-md
                       bg-blue-600/20 text-blue-400 border border-blue-600/30
                       hover:bg-blue-600/30 hover:border-blue-500/50
                       disabled:opacity-40 disabled:cursor-not-allowed
                       transition-colors"
          >
            <FileCode className="w-3.5 h-3.5" />
            {generating === 'html' ? dict.settingsReports.generating : 'HTML'}
          </button>
          <button
            onClick={() => handleExport('txt')}
            disabled={generating !== null}
            className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 text-[11px] font-medium rounded-md
                       bg-amber-600/20 text-amber-400 border border-amber-600/30
                       hover:bg-amber-600/30 hover:border-amber-500/50
                       disabled:opacity-40 disabled:cursor-not-allowed
                       transition-colors"
          >
            <FileText className="w-3.5 h-3.5" />
            {generating === 'txt' ? dict.settingsReports.generating : 'TXT'}
          </button>
        </div>
      </div>

      {/* ─── Error ─── */}
      {error && (
        <div className="mx-4 mb-4 p-2.5 rounded-md bg-red-900/30 border border-red-800/40 flex items-start gap-2">
          <AlertCircle className="w-3.5 h-3.5 text-red-400 shrink-0 mt-0.5" />
          <span className="text-[11px] text-red-700 dark:text-red-300">{error}</span>
        </div>
      )}

      {/* ─── Statistics Dashboard ─── */}
      <div className="px-4 py-3 bg-studio-surface-2/50 border-y border-studio-border/50">
        <h3 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider flex items-center gap-2">
          <RefreshCw className="w-3 h-3 text-studio-accent" />
          {dict.settingsReports.statsDashboard}
        </h3>
      </div>

      <div className="p-4">
        {loading ? (
          <div className="flex items-center justify-center py-8">
            <div className="w-5 h-5 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
          </div>
        ) : stats ? (
          <div className="space-y-4">
            {/* Summary Cards */}
            <div className="grid grid-cols-2 gap-3">
              <div className="bg-studio-surface-2 rounded-lg p-3 border border-studio-border">
                <div className="flex items-center gap-2 mb-1">
                  <Music className="w-3.5 h-3.5 text-studio-accent" />
                  <span className="text-[9px] text-studio-text-dim uppercase tracking-wider">
                    {dict.settingsReports.tracksLabel}
                  </span>
                </div>
                <div className="text-xl font-bold text-studio-text">
                  {stats.total_tracks.toLocaleString()}
                </div>
                <div className="text-[9px] text-studio-text-dim/60 mt-0.5">
                  {dict.settingsReports.playedInPeriod}
                </div>
              </div>

              <div className="bg-studio-surface-2 rounded-lg p-3 border border-studio-border">
                <div className="flex items-center gap-2 mb-1">
                  <Clock className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-[9px] text-studio-text-dim uppercase tracking-wider">
                    {dict.settingsReports.airTimeLabel}
                  </span>
                </div>
                <div className="text-xl font-bold text-emerald-400">
                  {stats.total_play_time_formatted}
                </div>
                <div className="text-[9px] text-studio-text-dim/60 mt-0.5">
                  {dict.settingsReports.ofTotalPlayTime}
                </div>
              </div>
            </div>

            {/* Breakdown by type */}
            {stats.breakdown.length > 0 && (
              <div>
                <h4 className="text-[10px] font-semibold text-studio-text-dim mb-2 uppercase tracking-wider">
                  {dict.settingsReports.breakdownByType}
                </h4>
                <div className="space-y-2">
                  {stats.breakdown.map((item) => {
                    const maxCount = Math.max(...stats.breakdown.map((b) => b.count));
                    const pct = maxCount > 0 ? (item.count / maxCount) * 100 : 0;
                    return (
                      <div key={item.file_type} className="flex items-center gap-2">
                        <span className="text-[10px] text-studio-text w-20 truncate shrink-0">
                          {item.file_type}
                        </span>
                        <div className="flex-1 bg-studio-surface-2 rounded-full h-2 overflow-hidden">
                          <div
                            className="h-full rounded-full transition-all duration-500"
                            style={{
                              width: `${Math.min(100, pct)}%`,
                              background:
                                'linear-gradient(90deg, rgba(6,182,212,0.6), rgba(6,182,212,0.3))',
                            }}
                          />
                        </div>
                        <span className="text-[10px] text-studio-text-dim w-14 text-right shrink-0">
                          {item.count}
                        </span>
                        <span className="text-[9px] text-studio-text-dim/60 w-12 text-right shrink-0">
                          {formatSeconds(item.total_seconds)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Period info */}
            <div className="text-[9px] text-studio-text-dim/50 text-center pt-2 border-t border-studio-border/30">
              {dict.settingsReports.periodLabel} {stats.start_date} → {stats.end_date}
            </div>
          </div>
        ) : (
          <div className="text-center py-8">
            <BarChart3 className="w-8 h-8 text-studio-text-dim/30 mx-auto mb-2" />
            <p className="text-[11px] text-studio-text-dim/60">
              {dict.settingsReports.selectRangeStats}
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

// ─── Helpers ───────────────────────────────────────────────────────────

/** Format seconds to a short human-readable string */
function formatSeconds(totalSeconds: number): string {
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m`;
  return `${Math.floor(totalSeconds)}s`;
}
