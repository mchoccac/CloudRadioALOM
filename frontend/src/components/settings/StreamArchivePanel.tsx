/**
 * Cloud Radio ALOM - Stream Archive Panel
 *
 * UI for viewing and downloading archived stream recordings.
 * Styled consistently with the studio dark theme.
 */

'use client';

import React, { useState, useEffect, useCallback } from 'react';
import {
  Radio,
  Download,
  Clock,
  HardDrive,
  AlertTriangle,
  RefreshCw,
  FileAudio,
  Circle,
  Settings2,
} from 'lucide-react';
import { SettingsSyncBar } from './SettingsSyncBar';
import {
  fetchArchiveFiles,
  getArchiveDownloadUrl,
  updateRetentionDays,
  toggleArchive,
  updateArchiveFormat,
  updateArchiveBitrate,
  ArchiveFile,
  ArchiveFilesResponse,
} from '@/lib/useStreamArchive';
import { useI18n } from '@/lib/I18nContext';

// ─── Presets ────────────────────────────────────────────────────────────

const RETENTION_PRESETS = [30, 60, 90];

// ─── Props ─────────────────────────────────────────────────────────────

interface StreamArchivePanelProps {
  onClose: () => void;
}

// ─── Component ─────────────────────────────────────────────────────────

export function StreamArchivePanel({ onClose }: StreamArchivePanelProps) {
  const { dict, t } = useI18n();
  const [data, setData] = useState<ArchiveFilesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Retention state
  const [retentionDays, setRetentionDays] = useState(30);
  const [customDays, setCustomDays] = useState('');
  const [isCustom, setIsCustom] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  // Toggle state
  const [toggling, setToggling] = useState(false);

  const loadFiles = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await fetchArchiveFiles();
      setData(result);
      setRetentionDays(result.retention_days);
      // Check if current value matches a preset
      if (RETENTION_PRESETS.includes(result.retention_days)) {
        setIsCustom(false);
        setCustomDays('');
      } else {
        setIsCustom(true);
        setCustomDays(String(result.retention_days));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error loading recordings');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFiles();
  }, [loadFiles]);

  const handleDownload = useCallback((file: ArchiveFile) => {
    const url = getArchiveDownloadUrl(file.filename);
    window.open(url, '_blank');
  }, []);

  const handlePresetClick = useCallback(async (days: number) => {
    setRetentionDays(days);
    setIsCustom(false);
    setCustomDays('');
    setSaving(true);
    setSaveSuccess(false);
    try {
      await updateRetentionDays(days);
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error saving retention policy');
    } finally {
      setSaving(false);
    }
  }, []);

  const customDebounceRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const handleCustomChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    setCustomDays(val);
    const num = parseInt(val, 10);
    if (!isNaN(num) && num >= 1 && num <= 365) {
      setRetentionDays(num);
      if (customDebounceRef.current) clearTimeout(customDebounceRef.current);
      customDebounceRef.current = setTimeout(async () => {
        setSaving(true);
        setSaveSuccess(false);
        try {
          await updateRetentionDays(num);
          setSaveSuccess(true);
          setTimeout(() => setSaveSuccess(false), 1800);
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Error saving retention policy');
        } finally {
          setSaving(false);
        }
      }, 400);
    }
  }, []);

  const handleSaveRetention = useCallback(async () => {
    setSaving(true);
    setSaveSuccess(false);
    try {
      await updateRetentionDays(retentionDays);
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
      // Reload to refresh retention_days in response
      loadFiles();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error saving retention policy');
    } finally {
      setSaving(false);
    }
  }, [retentionDays, loadFiles]);

  // ── Toggle archive on/off ──────────────────────────────────────────
  const handleToggle = useCallback(async () => {
    if (toggling || !data) return;
    setToggling(true);
    setError(null);
    try {
      const newState = !data.archive_enabled;
      await toggleArchive(newState);
      // Reload to reflect new state
      await loadFiles();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error toggling archive');
    } finally {
      setToggling(false);
    }
  }, [toggling, data, loadFiles]);

  // ── Encoding Settings ──────────────────────────────────────────────
  const FORMAT_OPTIONS = ['mp3', 'aac', 'ogg'] as const;
  const BITRATE_OPTIONS = [96000, 128000, 192000, 320000];

  const [selectedFormat, setSelectedFormat] = useState('mp3');
  const [selectedBitrate, setSelectedBitrate] = useState(128000);
  const [encodingSaving, setEncodingSaving] = useState(false);
  const [encodingSaveSuccess, setEncodingSaveSuccess] = useState(false);

  // Sync encoding state from data when it loads
  useEffect(() => {
    if (data) {
      setSelectedFormat((data as any).archive_format || 'mp3');
      setSelectedBitrate((data as any).archive_bitrate || 128000);
    }
  }, [data]);

  const handleSelectFormat = useCallback(async (fmt: string) => {
    setSelectedFormat(fmt);
    setEncodingSaving(true);
    setEncodingSaveSuccess(false);
    setError(null);
    try {
      await updateArchiveFormat(fmt);
      setEncodingSaveSuccess(true);
      setTimeout(() => setEncodingSaveSuccess(false), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error saving format');
    } finally {
      setEncodingSaving(false);
    }
  }, []);

  const handleSelectBitrate = useCallback(async (br: number) => {
    setSelectedBitrate(br);
    setEncodingSaving(true);
    setEncodingSaveSuccess(false);
    setError(null);
    try {
      await updateArchiveBitrate(br);
      setEncodingSaveSuccess(true);
      setTimeout(() => setEncodingSaveSuccess(false), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error saving bitrate');
    } finally {
      setEncodingSaving(false);
    }
  }, []);

  const handleRestoreDefaults = useCallback(async () => {
    setSaving(true);
    setError(null);
    try {
      await toggleArchive(true);
      await updateRetentionDays(30);
      await updateArchiveFormat('mp3');
      await updateArchiveBitrate(128000);
      setRetentionDays(30);
      setIsCustom(false);
      setCustomDays('');
      setSelectedFormat('mp3');
      setSelectedBitrate(128000);
      await loadFiles();
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error restoring defaults');
    } finally {
      setSaving(false);
    }
  }, [loadFiles]);

  // ── Render ──────────────────────────────────────────────────────────

  return (
    <div className="text-studio-text">
      {/* ─── Header ─── */}
      <div className="px-4 py-3 bg-studio-surface-2/50 border-y border-studio-border/50">
        <h3 className="text-[10px] font-bold text-studio-text-dim uppercase tracking-wider flex items-center gap-2">
          <Radio className="w-3.5 h-3.5 text-studio-accent" />
          {dict.settingsArchive.headerTitle}
        </h3>
        <p className="text-[9px] text-studio-text-dim/60 mt-0.5">
          {dict.settingsArchive.headerDesc}
        </p>
      </div>

      {/* ─── Toggle Switch ─── */}
      <div className="px-4 pt-4">
        <div
          className={`flex items-center justify-between px-3 py-2.5 rounded-md border ${
            data?.archive_enabled
              ? 'bg-emerald-900/20 border-emerald-700/30'
              : 'bg-studio-surface-2/50 border-studio-border'
          }`}
        >
          <div className="flex items-center gap-2">
            <Circle
              className={`w-2.5 h-2.5 fill-current ${
                data?.archive_enabled ? 'text-emerald-400' : 'text-studio-text-dim/40'
              }`}
            />
            <span
              className={`text-[11px] font-semibold ${
                data?.archive_enabled ? 'text-emerald-700 dark:text-emerald-300' : 'text-studio-text-dim/60'
              }`}
            >
              {data?.archive_enabled ? dict.settingsArchive.recording : dict.settingsArchive.notRecording}
            </span>
          </div>

          {/* Toggle button */}
          <button
            onClick={handleToggle}
            disabled={toggling || !data}
            className={`relative w-10 h-5 rounded-full transition-colors ${
              toggling ? 'opacity-50 cursor-wait' : ''
            } ${
              data?.archive_enabled
                ? 'bg-emerald-500'
                : 'bg-studio-border'
            }`}
          >
            <span
              className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white shadow transition-transform ${
                data?.archive_enabled ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </button>
        </div>
      </div>

      {/* ─── Encoding Settings ─── */}
      <div className="px-4 pt-3">
        <div className="p-3 rounded-md bg-studio-surface-2/50 border border-studio-border">
          <div className="flex items-center gap-2 mb-3">
            <Settings2 className="w-3.5 h-3.5 text-studio-accent/70" />
            <span className="text-[10px] font-semibold text-studio-text-dim uppercase tracking-wider">
              {dict.settingsArchive.encodingTitle}
            </span>
          </div>

          <p className="text-[9px] text-studio-text-dim/60 mb-3">
            {dict.settingsArchive.encodingDesc}
          </p>

          {/* Format selector */}
          <div className="mb-2">
            <span className="text-[9px] text-studio-text-dim/70 uppercase tracking-wider font-semibold block mb-1.5">
              {dict.settingsArchive.formatLabel}
            </span>
            <div className="flex gap-2">
              {FORMAT_OPTIONS.map((fmt) => (
                <button
                  key={fmt}
                  onClick={() => handleSelectFormat(fmt)}
                  className={`flex-1 py-2 rounded-md text-[11px] font-medium border transition-all uppercase ${
                    selectedFormat === fmt
                      ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                      : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:border-studio-accent/50 hover:text-studio-text'
                  }`}
                >
                  {fmt}
                </button>
              ))}
            </div>
          </div>

          {/* Bitrate selector */}
          <div className="mb-1">
            <span className="text-[9px] text-studio-text-dim/70 uppercase tracking-wider font-semibold block mb-1.5">
              {dict.settingsArchive.bitrateLabel}
            </span>
            <div className="flex gap-2">
              {BITRATE_OPTIONS.map((br) => (
                <button
                  key={br}
                  onClick={() => handleSelectBitrate(br)}
                  className={`flex-1 py-2 rounded-md text-[11px] font-medium border transition-all ${
                    selectedBitrate === br
                      ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                      : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:border-studio-accent/50 hover:text-studio-text'
                  }`}
                >
                  {br / 1000}k
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* ─── Refresh Button ─── */}
      <div className="px-4 pt-3">
        <button
          onClick={loadFiles}
          disabled={loading}
          className="flex items-center gap-1.5 px-3 py-1.5 text-[10px] font-medium rounded-md
                     bg-studio-surface-2 border border-studio-border
                     text-studio-text-dim hover:text-studio-text hover:border-studio-accent/50
                     disabled:opacity-40 disabled:cursor-not-allowed
                     transition-colors"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
          {dict.settingsArchive.refreshList}
        </button>
      </div>

      {/* ─── Error ─── */}
      {error && (
        <div className="mx-4 mt-3 p-2.5 rounded-md bg-red-900/30 border border-red-800/40 flex items-start gap-2">
          <AlertTriangle className="w-3.5 h-3.5 text-red-400 shrink-0 mt-0.5" />
          <span className="text-[11px] text-red-700 dark:text-red-300">{error}</span>
        </div>
      )}

      {/* ─── Loading ─── */}
      {loading && !data && (
        <div className="flex items-center justify-center py-12">
          <div className="w-5 h-5 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
        </div>
      )}

      {/* ─── Files List ─── */}
      {data && !loading && (
        <div className="p-4">
          {data.files.length === 0 ? (
            <div className="text-center py-12">
              <FileAudio className="w-10 h-10 text-studio-text-dim/20 mx-auto mb-3" />
              <p className="text-[11px] text-studio-text-dim/60">
                {dict.settingsArchive.noRecordings}
              </p>
              <p className="text-[9px] text-studio-text-dim/40 mt-1">
                {dict.settingsArchive.noRecordingsHint}
              </p>
            </div>
          ) : (
            <div className="space-y-1.5">
              {/* Header */}
              <div className="flex items-center gap-2 px-3 py-1.5 text-[8px] text-studio-text-dim/50 uppercase tracking-wider font-semibold">
                <span className="flex-1">{dict.settingsArchive.colFile}</span>
                <span className="w-16 text-right">{dict.settingsArchive.colSize}</span>
                <span className="w-10" />
              </div>

              {/* Files */}
              {data.files.map((file) => (
                <div
                  key={file.filename}
                  className="flex items-center gap-2 px-3 py-2 rounded-md
                             bg-studio-surface-2/50 border border-studio-border
                             hover:bg-studio-surface-2 hover:border-studio-border/80
                             transition-colors group"
                >
                  {/* File icon */}
                  <FileAudio className="w-4 h-4 text-studio-accent/60 shrink-0" />

                  {/* File info */}
                  <div className="flex-1 min-w-0">
                    <div className="text-[11px] text-studio-text truncate">
                      {file.filename}
                    </div>
                    <div className="flex items-center gap-2 text-[9px] text-studio-text-dim/60">
                      <span>{file.date}</span>
                      <span>·</span>
                      <span className="flex items-center gap-0.5">
                        <Clock className="w-2.5 h-2.5" />
                        {file.time}
                      </span>
                    </div>
                  </div>

                  {/* Size */}
                  <div className="text-[10px] text-studio-text-dim/70 w-16 text-right shrink-0">
                    {file.size_mb}
                  </div>

                  {/* Download button */}
                  <button
                    onClick={() => handleDownload(file)}
                    className="w-8 h-8 flex items-center justify-center rounded-md
                               bg-studio-accent/10 text-studio-accent
                               hover:bg-studio-accent/20 hover:text-white
                               opacity-0 group-hover:opacity-100
                               transition-all"
                    title={dict.settingsArchive.download}
                  >
                    <Download className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* ─── Summary ─── */}
          {data.files.length > 0 && (
            <div className="mt-4 flex items-center gap-3 text-[9px] text-studio-text-dim/50">
              <span className="flex items-center gap-1">
                <FileAudio className="w-3 h-3" />
                {t(dict.settingsArchive.filesCount, { count: data.total })}
              </span>
              <span className="flex items-center gap-1">
                <HardDrive className="w-3 h-3" />
                {data.total_size_mb}
              </span>
            </div>
          )}

          {/* ─── Retention Policy ─── */}
          <div className="mt-4 p-3 rounded-md bg-studio-surface-2/50 border border-studio-border">
            <div className="flex items-center gap-2 mb-3">
              <Settings2 className="w-3.5 h-3.5 text-studio-accent/70" />
              <span className="text-[10px] font-semibold text-studio-text-dim uppercase tracking-wider">
                {dict.settingsArchive.retentionTitle}
              </span>
            </div>

            <p className="text-[9px] text-studio-text-dim/60 mb-3">
              {dict.settingsArchive.retentionDesc}
            </p>

            {/* Preset buttons */}
            <div className="flex gap-2 mb-3">
              {RETENTION_PRESETS.map((days) => (
                <button
                  key={days}
                  onClick={() => handlePresetClick(days)}
                  className={`flex-1 py-2 rounded-md text-[11px] font-medium border transition-all ${
                    !isCustom && retentionDays === days
                      ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                      : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:border-studio-accent/50 hover:text-studio-text'
                  }`}
                >
                  {t(dict.settingsArchive.daysOption, { days })}
                </button>
              ))}
              <button
                onClick={() => {
                  setIsCustom(true);
                  setCustomDays(String(retentionDays));
                }}
                className={`flex-1 py-2 rounded-md text-[11px] font-medium border transition-all ${
                  isCustom
                    ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                    : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:border-studio-accent/50 hover:text-studio-text'
                }`}
              >
                {dict.settingsArchive.customOption}
              </button>
            </div>

            {/* Custom input */}
            {isCustom && (
              <div className="flex items-center gap-2 mb-3">
                <input
                  type="number"
                  min={1}
                  max={365}
                  value={customDays}
                  onChange={handleCustomChange}
                  className="w-20 px-2 py-1.5 text-[11px] bg-studio-surface-2 border border-studio-border
                             rounded-md text-studio-text focus:outline-none focus:border-studio-accent/50"
                  placeholder={dict.settingsArchive.daysPlaceholder}
                />
                <span className="text-[10px] text-studio-text-dim/60">{dict.settingsArchive.daysUnit}</span>
              </div>
            )}
          </div>

          {/* ─── Retention Info ─── */}
          <div className="mt-3 p-3 rounded-md bg-amber-900/10 border border-amber-800/20 flex items-start gap-2">
            <AlertTriangle className="w-3.5 h-3.5 text-amber-400/60 shrink-0 mt-0.5" />
            <p className="text-[9px] text-studio-text-dim/60 leading-relaxed">
              {dict.settingsArchive.retentionInfoBefore}{' '}
              <strong className="text-studio-text-dim/80">{t(dict.settingsArchive.daysOption, { days: retentionDays })}</strong>{' '}
              {dict.settingsArchive.retentionInfoAfter}
            </p>
          </div>

          <SettingsSyncBar
            saving={saving || encodingSaving}
            saved={saveSuccess || encodingSaveSuccess}
            onRestoreDefaults={handleRestoreDefaults}
          />
        </div>
      )}
    </div>
  );
}
