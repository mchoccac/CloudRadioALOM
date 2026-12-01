'use client';

import { useState, useEffect, useCallback, type ReactNode } from 'react';
import {
  DndContext,
  closestCenter,
  PointerSensor,
  KeyboardSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  arrayMove,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { SchedulerEvent, AudioFile } from '../lib/types';
import { useConfirmDialog } from './ConfirmDialog';
import { useToast } from '../lib/ToastContext';
import { useI18n } from '../lib/I18nContext';
import { CalendarClock, Plus } from 'lucide-react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Helpers ────────────────────────────────────────────────────────────

const DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

function formatScheduledAt(isoStr?: string): string {
  if (!isoStr) return '—';
  const d = new Date(isoStr);
  return d.toLocaleDateString('en-US', {
    month: 'short', day: 'numeric', year: 'numeric',
    hour: '2-digit', minute: '2-digit', hour12: false,
  });
}

function formatCountdown(isoStr?: string): string {
  if (!isoStr) return '';
  const diff = new Date(isoStr).getTime() - Date.now();
  if (diff <= 0) return 'Now';
  const mins = Math.floor(diff / 60000);
  const secs = Math.floor((diff % 60000) / 1000);
  if (mins > 60) {
    const h = Math.floor(mins / 60);
    return `${h}h ${mins % 60}m`;
  }
  return `${mins}m ${secs}s`;
}

function toLocalDatetimeString(isoStr?: string): string {
  if (!isoStr) return '';
  const d = new Date(isoStr);
  const pad = (n: number) => n.toString().padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function parseDaysOfWeek(daysStr?: string): boolean[] {
  // days_of_week is "1111111" where position 0=Sun..6=Sat
  if (!daysStr) return [false, false, false, false, false, false, false];
  return daysStr.split('').map((c) => c === '1');
}

function formatDaysOfWeek(days: boolean[]): string {
  return days.map((d) => d ? '1' : '0').join('');
}

function formatDaysLabel(daysStr?: string): string {
  const days = parseDaysOfWeek(daysStr);
  const names = days.map((d, i) => d ? DAY_NAMES[i] : null).filter(Boolean);
  if (names.length === 0) return '—';
  if (names.length === 7) return 'Every day';
  return names.join(', ');
}

// ─── Add/Edit Event Modal ───────────────────────────────────────────────

interface AddEventModalProps {
  files: AudioFile[];
  editEvent?: SchedulerEvent | null; // If set, we're editing
  onClose: () => void;
  onSave: (data: {
    id?: string; // If set, it's an update
    name: string;
    action: string;
    filename?: string;
    scheduled_at?: string;
    hour: number;
    minute: number;
    days_of_week: string;
    overlay: boolean;
    intro_file?: string;
    outro_file?: string;
    enabled: boolean;
    do_not_run_if_stopped: boolean;
    run_immediately: boolean;
    pause_playlist: boolean;
    shuffle_before_insert: boolean;
    insert_position: string;
    playlist_volume?: number;
    trigger_type: string;       // "time" | "dtmf"
    dtmf_sequence?: string;     // Secuencia DTMF (ej. "*45#")
  }) => void;
}

const ACTION_OPTIONS = [
  { value: 'play', label: '▶️ Play Audio', needsFile: true },
  { value: 'say_time_temp', label: '🎙️ Say Time & Temp', needsFile: false },
  { value: 'stop', label: '⏹️ Stop', needsFile: false },
  { value: 'fadeout', label: '🔉 Fadeout', needsFile: false },
  { value: 'setvol', label: '🔊 Set Volume', needsFile: false },
  { value: 'next', label: '⏭️ Next Track', needsFile: false },
  { value: 'pause', label: '⏸️ Pause', needsFile: false },
  { value: 'enable_autodj', label: '🤖 Enable Auto-DJ', needsFile: false },
  { value: 'disable_autodj', label: '⏸ Enable/Pause Auto-DJ Off', needsFile: false },
  { value: 'start_relay', label: '🌍 Start Network Relay', needsFile: false },
  { value: 'stop_relay', label: '🛑 Stop Network Relay', needsFile: false },
  { value: 'play_random_category', label: '🎲 Play Random Category', needsFile: false },
  { value: 'scan_library', label: '📚 Scan Music Library', needsFile: false },
];

function AddEventModal({ files, editEvent, onClose, onSave }: AddEventModalProps) {
  const { toast } = useToast();
  const { dict, t } = useI18n();
  const actionOptions = ACTION_OPTIONS.map((o) => ({
    ...o,
    label: dict.schedulerPanel.actions[o.value as keyof typeof dict.schedulerPanel.actions] || o.label,
  }));
  const [name, setName] = useState(editEvent?.name || '');
  const [selectedAction, setSelectedAction] = useState(editEvent?.action || 'play');
  const [selectedFile, setSelectedFile] = useState(editEvent?.filename || '');
  const needsFile = ACTION_OPTIONS.find(o => o.value === selectedAction)?.needsFile ?? true;
  const [triggerType, setTriggerType] = useState<'time' | 'dtmf'>(
    editEvent?.trigger_type === 'dtmf' ? 'dtmf' : 'time'
  );
  const [dtmfSequence, setDtmfSequence] = useState(
    editEvent?.dtmf_sequence || ''
  );
  const [scheduleType, setScheduleType] = useState<'one-time' | 'recurring'>(
    editEvent?.scheduled_at ? 'one-time' : 'recurring'
  );
  const [scheduledDate, setScheduledDate] = useState(
    editEvent?.scheduled_at ? toLocalDatetimeString(editEvent.scheduled_at).split('T')[0] : ''
  );
  const [scheduledTime, setScheduledTime] = useState(
    editEvent?.scheduled_at ? toLocalDatetimeString(editEvent.scheduled_at).split('T')[1] : ''
  );
  const [recurringHour, setRecurringHour] = useState(
    editEvent && !editEvent.scheduled_at ? editEvent.hour.toString().padStart(2, '0') : '12'
  );
  const [recurringMinute, setRecurringMinute] = useState(
    editEvent && !editEvent.scheduled_at ? editEvent.minute.toString().padStart(2, '0') : '00'
  );
  const [days, setDays] = useState<boolean[]>(
    editEvent && !editEvent.scheduled_at ? parseDaysOfWeek(editEvent.days_of_week) : [false, false, false, false, false, true, false]
  );
  const [overlay, setOverlay] = useState(editEvent?.overlay ?? true);
  const [enabled, setEnabled] = useState(editEvent?.enabled ?? true);
  const [doNotRunIfStopped, setDoNotRunIfStopped] = useState(editEvent?.do_not_run_if_stopped ?? false);
  const [runImmediately, setRunImmediately] = useState(editEvent?.run_immediately ?? false);
  const [pausePlaylist, setPausePlaylist] = useState(editEvent?.pause_playlist ?? false);
  const [shuffleBeforeInsert, setShuffleBeforeInsert] = useState(editEvent?.shuffle_before_insert ?? false);
  const [insertPosition, setInsertPosition] = useState(editEvent?.insert_position || 'queue_after_current');
  const [playlistVolume, setPlaylistVolume] = useState(editEvent?.playlist_volume ?? 0.2);

  const [introFile, setIntroFile] = useState(editEvent?.intro_file || '');
  const [outroFile, setOutroFile] = useState(editEvent?.outro_file || '');
  const [uploading, setUploading] = useState(false);
  const [localFiles, setLocalFiles] = useState<AudioFile[]>(files);

  // Sync localFiles when files prop changes
  useEffect(() => {
    setLocalFiles(files);
  }, [files]);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    try {
      const formData = new FormData();
      formData.append('file', file);

      const res = await fetch(`${API_BASE}/api/upload`, {
        method: 'POST',
        body: formData,
      });

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Upload failed');
      }

      const uploaded = await res.json();
      setLocalFiles((prev) => [...prev, uploaded]);
      setSelectedFile(uploaded.filename);
      if (!name) {
        setName(uploaded.name || uploaded.filename.split('/').pop()?.replace(/\.[^/.]+$/, '') || 'Ad');
      }
    } catch (err) {
      console.error('[Scheduler] Upload failed:', err);
      toast({ type: 'error', message: t(dict.schedulerPanel.uploadError, { error: err instanceof Error ? err.message : 'Unknown error' }) });
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const toggleDay = (idx: number) => {
    setDays((prev) => {
      const next = [...prev];
      next[idx] = !next[idx];
      return next;
    });
  };

  const handleSave = () => {
    if (needsFile && !selectedFile) return;

    const defaultName = needsFile
      ? selectedFile.split('/').pop()?.replace(/\.[^/.]+$/, '') || 'Event'
      : ACTION_OPTIONS.find(o => o.value === selectedAction)?.label.replace(/^[^\s]+\s/, '') || 'Event';

    const baseData = {
      id: editEvent?.id,
      name: name || defaultName,
      action: selectedAction,
      filename: needsFile ? selectedFile : undefined,
      overlay: selectedAction === 'play' ? overlay : false,
      intro_file: needsFile ? (introFile || undefined) : undefined,
      outro_file: needsFile ? (outroFile || undefined) : undefined,
      enabled,
      do_not_run_if_stopped: doNotRunIfStopped,
      run_immediately: runImmediately,
      pause_playlist: pausePlaylist,
      shuffle_before_insert: shuffleBeforeInsert,
      insert_position: insertPosition,
      playlist_volume: (selectedAction === 'play' && overlay) ? playlistVolume : undefined,
      trigger_type: triggerType,
      dtmf_sequence: triggerType === 'dtmf' ? (dtmfSequence || undefined) : undefined,
    };

    if (triggerType === 'dtmf') {
      // DTMF-triggered event: no time-based scheduling needed
      if (!dtmfSequence) {
        toast({ type: 'warning', message: dict.schedulerPanel.dtmfRequired });
        return;
      }
      onSave({
        ...baseData,
        scheduled_at: undefined,
        hour: 0,
        minute: 0,
        days_of_week: '0000000',
      });
    } else if (scheduleType === 'one-time') {
      if (!scheduledDate || !scheduledTime) return;
      const dt = new Date(`${scheduledDate}T${scheduledTime}`);
      const pad = (n: number) => n.toString().padStart(2, '0');
      const formatted = `${dt.getFullYear()}${pad(dt.getMonth() + 1)}${pad(dt.getDate())} ${pad(dt.getHours())}${pad(dt.getMinutes())}${pad(dt.getSeconds())}`;
      onSave({
        ...baseData,
        scheduled_at: formatted,
        hour: 0,
        minute: 0,
        days_of_week: '0000000',
      });
    } else {
      if (!recurringHour || !recurringMinute) return;
      if (!days.some(Boolean)) {
        toast({ type: 'warning', message: 'Please select at least one day of the week.' });
        return;
      }
      onSave({
        ...baseData,
        scheduled_at: undefined,
        hour: parseInt(recurringHour),
        minute: parseInt(recurringMinute),
        days_of_week: formatDaysOfWeek(days),
      });
    }
  };

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60 p-4">
      <div className="bg-studio-surface border border-studio-border rounded-lg shadow-2xl w-full max-w-lg max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex-none flex items-center justify-between px-4 py-3 border-b border-studio-border">
          <h2 className="text-sm font-bold text-studio-text">
            {editEvent ? `✏️ ${dict.schedulerPanel.modalTitleEdit}` : `📢 ${dict.schedulerPanel.modalTitleAdd}`}
          </h2>
          <button onClick={onClose} className="text-studio-text-dim hover:text-studio-text text-lg leading-none">&times;</button>
        </div>

        {/* Body */}
        <div className="flex-1 p-4 space-y-4 overflow-y-auto">
          {/* Name */}
          <div>
            <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.eventNameLabel}</label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={dict.schedulerPanel.eventNamePlaceholder}
              className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                         text-studio-text placeholder-studio-text-dim/50
                         focus:outline-none focus:border-studio-accent"
            />
          </div>

          {/* Action Type */}
          <div>
            <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.actionLabel}</label>
            <select
              value={selectedAction}
              onChange={(e) => setSelectedAction(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                         text-studio-text focus:outline-none focus:border-studio-accent"
            >
              {actionOptions.map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>

          {/* File upload + selector (only for actions that need a file) */}
          {needsFile && <div>
            <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.audioFileLabel}</label>
            
            {/* Upload button */}
            <div className="flex items-center gap-2 mb-2">
              <label className="flex-1 cursor-pointer">
                <input
                  type="file"
                  accept="audio/*,.mp3,.wav,.flac,.ogg,.m4a,.aac,.wma,.opus"
                  onChange={handleFileUpload}
                  className="hidden"
                  disabled={uploading}
                />
                <div className={`flex items-center justify-center gap-2 px-3 py-2 text-xs rounded border border-dashed
                  ${uploading
                    ? 'bg-studio-surface-2 border-studio-text-dim/30 text-studio-text-dim cursor-wait'
                    : 'bg-studio-surface-2 border-studio-accent/40 text-studio-accent hover:bg-studio-accent/10 hover:border-studio-accent cursor-pointer'
                  } transition-colors`}
                >
                  {uploading ? (
                    <>
                      <div className="w-3 h-3 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
                      {dict.schedulerPanel.uploading}
                    </>
                  ) : (
                    <>
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M17 8l-5-5-5 5M12 3v12" />
                      </svg>
                      {dict.schedulerPanel.uploadAudio}
                    </>
                  )}
                </div>
              </label>
            </div>

            {/* File selector (existing files) */}
            <select
              value={selectedFile}
              onChange={(e) => setSelectedFile(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                         text-studio-text focus:outline-none focus:border-studio-accent"
            >
              <option value="">{dict.schedulerPanel.selectAudio}</option>
              {localFiles.map((f) => (
                <option key={f.filename} value={f.filename}>{f.name || f.filename}</option>
              ))}
            </select>
          </div>}

          {/* ─── Trigger Type: Time vs DTMF ─────────────────────── */}
          <div>
            <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.triggerTypeLabel}</label>
            <div className="flex gap-2">
              <button
                onClick={() => setTriggerType('time')}
                className={`flex-1 px-3 py-2 text-xs rounded border transition-colors
                  ${triggerType === 'time'
                    ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                    : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:text-studio-text'
                  }`}
              >
                ⏰ {dict.schedulerPanel.triggerTime}
              </button>
              <button
                onClick={() => setTriggerType('dtmf')}
                className={`flex-1 px-3 py-2 text-xs rounded border transition-colors
                  ${triggerType === 'dtmf'
                    ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                    : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:text-studio-text'
                  }`}
              >
                📞 {dict.schedulerPanel.triggerDtmf}
              </button>
            </div>
          </div>

          {/* ─── DTMF Sequence Input ────────────────────────────── */}
          {triggerType === 'dtmf' && (
            <div>
              <label className="block text-xs text-studio-text-dim mb-1">
                {dict.schedulerPanel.dtmfSequenceLabel} <span className="text-studio-accent">*</span>
              </label>
              <input
                type="text"
                value={dtmfSequence}
                onChange={(e) => setDtmfSequence(e.target.value)}
                placeholder={dict.schedulerPanel.dtmfSequencePlaceholder}
                className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                           text-studio-text placeholder-studio-text-dim/50 font-mono tracking-widest
                           focus:outline-none focus:border-studio-accent"
              />
              <p className="text-[9px] text-studio-text-dim mt-1">
                {dict.schedulerPanel.dtmfHint}
              </p>
            </div>
          )}

          {/* ─── Time-based scheduling (only for trigger_type="time") ── */}
          {triggerType === 'time' && (
            <>
              {/* Schedule type toggle */}
              <div>
                <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.scheduleTypeLabel}</label>
                <div className="flex gap-2">
                  <button
                    onClick={() => setScheduleType('one-time')}
                    className={`flex-1 px-3 py-2 text-xs rounded border transition-colors
                      ${scheduleType === 'one-time'
                        ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                        : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:text-studio-text'
                      }`}
                  >
                    {dict.schedulerPanel.oneTime}
                  </button>
                  <button
                    onClick={() => setScheduleType('recurring')}
                    className={`flex-1 px-3 py-2 text-xs rounded border transition-colors
                      ${scheduleType === 'recurring'
                        ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                        : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:text-studio-text'
                      }`}
                  >
                    {dict.schedulerPanel.recurring}
                  </button>
                </div>
              </div>

              {/* One-time: Date & Time */}
              {scheduleType === 'one-time' && (
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.dateLabel}</label>
                    <input
                      type="date"
                      value={scheduledDate}
                      onChange={(e) => setScheduledDate(e.target.value)}
                      className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                                 text-studio-text focus:outline-none focus:border-studio-accent"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.timeLabel}</label>
                    <input
                      type="time"
                      value={scheduledTime}
                      onChange={(e) => setScheduledTime(e.target.value)}
                      className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                                 text-studio-text focus:outline-none focus:border-studio-accent"
                    />
                  </div>
                </div>
              )}

              {/* Recurring: Days of week + Time */}
              {scheduleType === 'recurring' && (
                <>
                  <div>
                    <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.daysOfWeekLabel}</label>
                    <div className="flex gap-1">
                      {dict.schedulerPanel.days.map((day, idx) => (
                        <button
                          key={day}
                          onClick={() => toggleDay(idx)}
                          className={`flex-1 px-1 py-2 text-[10px] font-bold rounded border transition-colors
                            ${days[idx]
                              ? 'bg-studio-accent/20 border-studio-accent text-studio-accent'
                              : 'bg-studio-surface-2 border-studio-border text-studio-text-dim hover:text-studio-text'
                            }`}
                        >
                          {day}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.hourLabel}</label>
                      <input
                        type="text"
                        inputMode="numeric"
                        maxLength={2}
                        value={recurringHour}
                        onChange={(e) => {
                          const val = e.target.value.replace(/\D/g, '').slice(0, 2);
                          setRecurringHour(val);
                        }}
                        onBlur={() => {
                          const h = parseInt(recurringHour);
                          if (!isNaN(h) && h >= 0 && h <= 23) {
                            setRecurringHour(h.toString().padStart(2, '0'));
                          } else {
                            setRecurringHour('00');
                          }
                        }}
                        className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                                   text-studio-text focus:outline-none focus:border-studio-accent"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.minuteLabel}</label>
                      <input
                        type="text"
                        inputMode="numeric"
                        maxLength={2}
                        value={recurringMinute}
                        onChange={(e) => {
                          const val = e.target.value.replace(/\D/g, '').slice(0, 2);
                          setRecurringMinute(val);
                        }}
                        onBlur={() => {
                          const m = parseInt(recurringMinute);
                          if (!isNaN(m) && m >= 0 && m <= 59) {
                            setRecurringMinute(m.toString().padStart(2, '0'));
                          } else {
                            setRecurringMinute('00');
                          }
                        }}
                        className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                                   text-studio-text focus:outline-none focus:border-studio-accent"
                      />
                    </div>
                  </div>
                </>
              )}
            </>
          )}

          {/* Insert Position */}
          {!overlay && (
            <div>
              <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.insertPositionLabel}</label>
              <select
                value={insertPosition}
                onChange={(e) => setInsertPosition(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                           text-studio-text focus:outline-none focus:border-studio-accent"
              >
                <option value="queue_after_current">{dict.schedulerPanel.insertAfterCurrent}</option>
                <option value="insert_at_end">{dict.schedulerPanel.insertAtEnd}</option>
                <option value="replace_playlist">{dict.schedulerPanel.insertReplace}</option>
              </select>
            </div>
          )}

          {/* Options Toggles */}
          <div className="space-y-2 border-t border-studio-border pt-3 mt-3">
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                className="rounded border-studio-border bg-studio-surface-2 text-studio-accent focus:ring-studio-accent focus:ring-offset-0"
              />
              <span className="text-xs text-studio-text">{dict.schedulerPanel.enabledEvent}</span>
            </label>

            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={doNotRunIfStopped}
                onChange={(e) => setDoNotRunIfStopped(e.target.checked)}
                className="rounded border-studio-border bg-studio-surface-2 text-studio-accent focus:ring-studio-accent focus:ring-offset-0"
              />
              <span className="text-xs text-studio-text">{dict.schedulerPanel.doNotRunIfStopped}</span>
            </label>

            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={runImmediately}
                onChange={(e) => setRunImmediately(e.target.checked)}
                className="rounded border-studio-border bg-studio-surface-2 text-studio-accent focus:ring-studio-accent focus:ring-offset-0"
              />
              <span className="text-xs text-studio-text">{dict.schedulerPanel.runImmediately}</span>
            </label>

            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={pausePlaylist}
                onChange={(e) => setPausePlaylist(e.target.checked)}
                className="rounded border-studio-border bg-studio-surface-2 text-studio-accent focus:ring-studio-accent focus:ring-offset-0"
              />
              <span className="text-xs text-studio-text">{dict.schedulerPanel.pausePlaylist}</span>
            </label>

            {!overlay && (
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={shuffleBeforeInsert}
                  onChange={(e) => setShuffleBeforeInsert(e.target.checked)}
                  className="rounded border-studio-border bg-studio-surface-2 text-studio-accent focus:ring-studio-accent focus:ring-offset-0"
                />
                <span className="text-xs text-studio-text">{dict.schedulerPanel.shuffleBeforeInsert}</span>
              </label>
            )}

            <div className="pt-2 border-t border-studio-border/30 mt-2">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={overlay}
                  onChange={(e) => setOverlay(e.target.checked)}
                  className="rounded border-studio-border bg-studio-surface-2 text-studio-accent
                             focus:ring-studio-accent focus:ring-offset-0"
                />
                <span className="text-xs text-studio-text">
                  {dict.schedulerPanel.playAsOverlay}
                </span>
              </label>
              
              {overlay && (
                <div className="mt-2 ml-6">
                  <div className="flex justify-between items-center mb-1">
                    <label className="text-xs text-studio-text-dim">{t(dict.schedulerPanel.duckingLevel, { pct: (playlistVolume * 100).toFixed(0) })}</label>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={playlistVolume}
                    onChange={(e) => setPlaylistVolume(parseFloat(e.target.value))}
                    className="w-full h-1.5 bg-studio-surface-2 rounded appearance-none accent-studio-accent"
                  />
                </div>
              )}
            </div>
          </div>

          {/* Intro file (only for actions that need a file) */}
          {needsFile && <div>
            <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.sweeperIntroLabel}</label>
            <select
              value={introFile}
              onChange={(e) => setIntroFile(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                         text-studio-text focus:outline-none focus:border-studio-accent"
            >
              <option value="">{dict.schedulerPanel.noIntro}</option>
              {localFiles.map((f) => (
                <option key={`intro-${f.filename}`} value={f.filename}>{f.name}</option>
              ))}
            </select>
          </div>}

          {/* Outro file (only for actions that need a file) */}
          {needsFile && <div>
            <label className="block text-xs text-studio-text-dim mb-1">{dict.schedulerPanel.outroLabel}</label>
            <select
              value={outroFile}
              onChange={(e) => setOutroFile(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded bg-studio-surface-2 border border-studio-border
                         text-studio-text focus:outline-none focus:border-studio-accent"
            >
              <option value="">{dict.schedulerPanel.noOutro}</option>
              {localFiles.map((f) => (
                <option key={`outro-${f.filename}`} value={f.filename}>{f.name}</option>
              ))}
            </select>
          </div>}
        </div>

        {/* Footer */}
        <div className="flex-none flex items-center justify-end gap-2 px-4 py-3 border-t border-studio-border rounded-b-lg">
          <button
            onClick={onClose}
            className="text-xs px-4 py-2 rounded bg-studio-surface-2 text-studio-text-dim hover:text-studio-text transition-colors"
          >
            {dict.common.cancel}
          </button>
          <button
            onClick={handleSave}
            disabled={(needsFile && !selectedFile) || (triggerType === 'dtmf' && !dtmfSequence) || (triggerType === 'time' && scheduleType === 'one-time' && (!scheduledDate || !scheduledTime)) || (triggerType === 'time' && scheduleType === 'recurring' && (!recurringHour || !recurringMinute || !days.some(Boolean)))}
            className="text-xs px-4 py-2 rounded bg-studio-accent text-white hover:bg-studio-accent-hover
                       disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            {editEvent ? dict.schedulerPanel.updateBtn : dict.schedulerPanel.scheduleBtn}
          </button>
        </div>
      </div>
    </div>
  );
}

// ─── Sortable Row Wrapper ───────────────────────────────────────────────

function SortableSchedulerRow({
  id,
  className,
  children,
}: {
  id: string;
  className: string;
  children: ReactNode;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.6 : 1,
  };

  return (
    <div ref={setNodeRef} style={style} className={className}>
      <button
        type="button"
        {...attributes}
        {...listeners}
        data-testid="scheduler-drag-handle"
        className="shrink-0 cursor-grab active:cursor-grabbing text-studio-text-dim/60 hover:text-studio-text px-0.5 select-none"
        title="Drag to reorder"
      >
        ⠿
      </button>
      {children}
    </div>
  );
}

// ─── Main SchedulerPanel ────────────────────────────────────────────────

export function SchedulerPanel() {
  const { confirm, DialogComponent } = useConfirmDialog();
  const { toast } = useToast();
  const { dict, t } = useI18n();
  const [events, setEvents] = useState<SchedulerEvent[]>([]);
  const [files, setFiles] = useState<AudioFile[]>([]);
  const [showModal, setShowModal] = useState(false);
  const [editEvent, setEditEvent] = useState<SchedulerEvent | null>(null);
  const [loading, setLoading] = useState(true);
  const [now, setNow] = useState(Date.now());

  // Update clock every second for countdown
  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);

  // Fetch events from API
  const fetchEvents = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/scheduler`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setEvents(data.events || []);
    } catch (err) {
      console.error('[Scheduler] Failed to fetch events:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  // Fetch audio files
  const fetchFiles = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/files`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setFiles(data.files || []);
    } catch (err) {
      console.error('[Scheduler] Failed to fetch files:', err);
    }
  }, []);

  useEffect(() => {
    fetchEvents();
    fetchFiles();
    const interval = setInterval(fetchEvents, 10000);
    return () => clearInterval(interval);
  }, [fetchEvents, fetchFiles]);

  // Create or update event
  const handleSave = async (data: {
    id?: string;
    name: string;
    action: string;
    filename?: string;
    scheduled_at?: string;
    hour: number;
    minute: number;
    days_of_week: string;
    overlay: boolean;
    intro_file?: string;
    outro_file?: string;
    enabled: boolean;
    do_not_run_if_stopped: boolean;
    run_immediately: boolean;
    pause_playlist: boolean;
    shuffle_before_insert: boolean;
    insert_position: string;
    playlist_volume?: number;
    trigger_type: string;       // "time" | "dtmf"
    dtmf_sequence?: string;     // Secuencia DTMF (ej. "*45#")
  }) => {
    try {
      const body: Record<string, unknown> = {
        name: data.name,
        action: data.action,
        overlay: data.overlay,
        enabled: data.enabled,
        do_not_run_if_stopped: data.do_not_run_if_stopped,
        run_immediately: data.run_immediately,
        pause_playlist: data.pause_playlist,
        shuffle_before_insert: data.shuffle_before_insert,
        insert_position: data.insert_position,
        trigger_type: data.trigger_type,
      };

      if (data.filename) body.filename = data.filename;
      if (data.playlist_volume !== undefined) body.playlist_volume = data.playlist_volume;

      // DTMF sequence (only for dtmf-triggered events)
      if (data.trigger_type === 'dtmf' && data.dtmf_sequence) {
        body.dtmf_sequence = data.dtmf_sequence;
      }

      if (data.scheduled_at) {
        // One-time event
        body.scheduled_at = data.scheduled_at;
        body.days_of_week = '0000000';
        body.hour = 0;
        body.minute = 0;
      } else {
        // Recurring event
        body.days_of_week = data.days_of_week;
        body.hour = data.hour;
        body.minute = data.minute;
      }

      if (data.intro_file) body.intro_file = data.intro_file;
      if (data.outro_file) body.outro_file = data.outro_file;

      let url = `${API_BASE}/api/scheduler`;
      let method = 'POST';

      if (data.id) {
        // Update existing
        url = `${API_BASE}/api/scheduler/${data.id}`;
        method = 'PUT';
      }

      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail || `HTTP ${res.status}`);
      }

      setShowModal(false);
      setEditEvent(null);
      fetchEvents();
    } catch (err) {
      console.error('[Scheduler] Failed to save event:', err);
      toast({ type: 'error', message: t(dict.schedulerPanel.saveEventError, { error: err instanceof Error ? err.message : 'Unknown error' }) });
    }
  };

  // Delete event
  const handleDelete = async (eventId: string) => {
    const confirmed = await confirm({
      title: dict.schedulerPanel.deleteEventTitle,
      message: dict.schedulerPanel.deleteEventConfirm,
      confirmLabel: dict.schedulerPanel.delete,
      variant: 'danger',
    });
    if (!confirmed) return;
    try {
      const res = await fetch(`${API_BASE}/api/scheduler/${eventId}`, {
        method: 'DELETE',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      fetchEvents();
    } catch (err) {
      console.error('[Scheduler] Failed to delete event:', err);
    }
  };

  // Play Now
  const handlePlayNow = async (event: SchedulerEvent) => {
    try {
      const res = await fetch(`${API_BASE}/api/scheduler/${event.id}/play-now`, {
        method: 'POST',
      });
      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail || `HTTP ${res.status}`);
      }
      // Brief visual feedback - re-fetch events to update UI
      fetchEvents();
    } catch (err) {
      console.error('[Scheduler] Failed to play now:', err);
      toast({ type: 'error', message: 'Error playing now: ' + (err instanceof Error ? err.message : 'Unknown error') });
    }
  };

  // Open edit modal
  const handleEdit = (event: SchedulerEvent) => {
    setEditEvent(event);
    setShowModal(true);
  };

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );

  const handleDragEnd = async (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;

    const oldIndex = events.findIndex((e) => e.id === active.id);
    const newIndex = events.findIndex((e) => e.id === over.id);
    if (oldIndex === -1 || newIndex === -1) return;

    const previousEvents = events;
    const reordered = arrayMove(events, oldIndex, newIndex);
    setEvents(reordered);

    try {
      const res = await fetch(`${API_BASE}/api/scheduler/reorder`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ event_ids: reordered.map((e) => e.id) }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
    } catch (err) {
      console.error('[Scheduler] Failed to persist order:', err);
      setEvents(previousEvents);
    }
  };

  // Filter upcoming one-time events (preserving backend/custom sort_order)
  const upcomingEvents = events
    .filter((e) => e.scheduled_at && e.enabled);

  // Recurring events (no scheduled_at, but have days_of_week)
  const recurringEvents = events
    .filter((e) => !e.scheduled_at && e.enabled && e.days_of_week && e.days_of_week !== '0000000');

  // DTMF-triggered events (no scheduled_at, no days_of_week)
  const dtmfEvents = events
    .filter((e) => e.trigger_type === 'dtmf' && e.enabled);

  const nextEvent = upcomingEvents[0];

  return (
    <div data-tour="scheduler" className="panel h-full flex flex-col">
      {/* Header */}
      <div className="panel-header flex items-center justify-between">
        <span className="flex items-center gap-1.5">
          <CalendarClock className="w-3.5 h-3.5 text-studio-accent" strokeWidth={1.75} />
          {dict.schedulerPanel.title}
        </span>
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-normal tabular-nums text-studio-text-dim">
            {dict.schedulerPanel.eventsCount.replace('{count}', String(upcomingEvents.length + recurringEvents.length + dtmfEvents.length))}
          </span>
          <button
            onClick={() => { setEditEvent(null); setShowModal(true); }}
            className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded bg-studio-accent/15 text-studio-accent border border-studio-accent/30
                       hover:bg-studio-accent/25 transition-colors"
            title={dict.schedulerPanel.addTitle}
          >
            <Plus className="w-3 h-3" strokeWidth={2} />
            {dict.schedulerPanel.addBtn.replace(/^\+\s*/, '')}
          </button>
        </div>
      </div>

      {/* Next event countdown */}
      {nextEvent && (
        <div className="mx-3 mt-2 px-3 py-2 rounded bg-studio-accent/10 border border-studio-accent/20">
          <div className="text-[10px] text-studio-text-dim uppercase tracking-wider">{dict.schedulerPanel.nextUp}</div>
          <div className="text-sm font-bold text-studio-accent truncate">{nextEvent.name}</div>
          <div className="flex items-center justify-between mt-1">
            <span className="text-xs text-studio-text-dim">{formatScheduledAt(nextEvent.scheduled_at)}</span>
            <span className="text-xs font-mono font-bold text-studio-accent">
              {formatCountdown(nextEvent.scheduled_at)}
            </span>
          </div>
        </div>
      )}

      {/* Event list */}
      <div className="flex-1 overflow-y-auto mt-2">
        {loading ? (
          <div className="flex items-center justify-center h-full">
            <div className="w-6 h-6 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
          </div>
        ) : upcomingEvents.length === 0 && recurringEvents.length === 0 && dtmfEvents.length === 0 ? (
          <div className="flex items-center justify-center h-full text-studio-text-dim text-xs px-4 text-center">
            <div>
              <p className="mb-1">{dict.schedulerPanel.noEvents}</p>
              <p className="text-[10px]">{dict.schedulerPanel.noEventsHint}</p>
            </div>
          </div>
        ) : (
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
            <div className="divide-y divide-studio-border/50">
              {/* One-time events */}
              <SortableContext items={upcomingEvents.map((e) => e.id)} strategy={verticalListSortingStrategy}>
                {upcomingEvents.map((event) => {
                  const eventTime = new Date(event.scheduled_at!).getTime();
                  const isPast = eventTime < now;
                  const isSoon = !isPast && (eventTime - now) < 60000;

                  return (
                    <SortableSchedulerRow
                      key={event.id}
                      id={event.id}
                      className={`flex items-center gap-2 px-3 py-2.5 transition-colors
                        ${isSoon ? 'bg-studio-accent/10 border-l-2 border-l-studio-accent' : ''}
                        ${isPast ? 'opacity-40' : 'hover:bg-studio-surface-2'}
                      `}
                    >
                  {/* Time */}
                  <div className="text-[10px] font-mono text-studio-text-dim shrink-0 w-16">
                    {formatScheduledAt(event.scheduled_at)}
                  </div>

                  {/* Action badge */}
                  {event.action !== 'play' && (
                    <div className="text-[9px] font-bold px-1 py-0.5 rounded bg-studio-accent/20 text-studio-accent border border-studio-accent/30 shrink-0">
                      {ACTION_OPTIONS.find(o => o.value === event.action)?.label.replace(/^[^\s]+\s/, '') || event.action}
                    </div>
                  )}

                  {/* Overlay badge */}
                  {event.overlay && (
                    <div className="text-[9px] font-bold px-1 py-0.5 rounded bg-studio-warning/20 text-studio-warning border border-studio-warning/30 shrink-0">
                      OVERLAY
                    </div>
                  )}

                  {/* Event info */}
                  <div className="flex-1 min-w-0">
                    <div className={`text-xs truncate ${isSoon ? 'text-studio-accent font-medium' : 'text-studio-text'}`}>
                      {event.name}
                    </div>
                    <div className="text-[10px] text-studio-text-dim truncate">
                      {event.filename?.split('/').pop() || '—'}
                    </div>
                  </div>

                  {/* Countdown */}
                  {!isPast && (
                    <div className="text-[10px] font-mono text-studio-text-dim shrink-0 w-14 text-right">
                      {formatCountdown(event.scheduled_at)}
                    </div>
                  )}

                  {/* Play Now button */}
                  <button
                    onClick={() => handlePlayNow(event)}
                    className="shrink-0 text-studio-accent hover:text-studio-accent-hover transition-colors p-1"
                    title="Play Now"
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="none">
                      <path d="M8 5v14l11-7z" />
                    </svg>
                  </button>

                  {/* Edit button */}
                  <button
                    onClick={() => handleEdit(event)}
                    className="shrink-0 text-studio-text-dim hover:text-studio-accent transition-colors p-1"
                    title="Edit"
                  >
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" />
                      <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" />
                    </svg>
                  </button>

                  {/* Delete button */}
                  <button
                    onClick={() => handleDelete(event.id)}
                    className="shrink-0 text-studio-text-dim hover:text-studio-danger transition-colors p-1"
                    title="Delete"
                  >
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M18 6L6 18M6 6l12 12" />
                    </svg>
                  </button>
                    </SortableSchedulerRow>
                  );
                })}
              </SortableContext>

              {/* Recurring events section */}
              {recurringEvents.length > 0 && (
                <>
                  <div className="px-3 py-1.5 bg-studio-surface-2/50">
                    <span className="text-[9px] font-bold text-studio-text-dim uppercase tracking-wider">{dict.schedulerPanel.recurring}</span>
                  </div>
                  <SortableContext items={recurringEvents.map((e) => e.id)} strategy={verticalListSortingStrategy}>
                    {recurringEvents.map((event) => (
                      <SortableSchedulerRow
                        key={event.id}
                        id={event.id}
                        className="flex items-center gap-2 px-3 py-2.5 hover:bg-studio-surface-2 transition-colors"
                      >
                    {/* Days */}
                    <div className="text-[9px] font-mono text-studio-text-dim shrink-0 w-16">
                      {event.hour.toString().padStart(2, '0')}:{event.minute.toString().padStart(2, '0')}
                    </div>

                    {/* Overlay badge */}
                    {event.overlay && (
                      <div className="text-[9px] font-bold px-1 py-0.5 rounded bg-studio-warning/20 text-studio-warning border border-studio-warning/30 shrink-0">
                        OVERLAY
                      </div>
                    )}

                    {/* Event info */}
                    <div className="flex-1 min-w-0">
                      <div className="text-xs truncate text-studio-text">
                        {event.name}
                      </div>
                      <div className="text-[10px] text-studio-text-dim truncate">
                        {formatDaysLabel(event.days_of_week)}
                      </div>
                    </div>

                    {/* Play Now button */}
                    <button
                      onClick={() => handlePlayNow(event)}
                      className="shrink-0 text-studio-accent hover:text-studio-accent-hover transition-colors p-1"
                      title="Play Now"
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="none">
                        <path d="M8 5v14l11-7z" />
                      </svg>
                    </button>

                    {/* Edit button */}
                    <button
                      onClick={() => handleEdit(event)}
                      className="shrink-0 text-studio-text-dim hover:text-studio-accent transition-colors p-1"
                      title="Edit"
                    >
                      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" />
                        <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" />
                      </svg>
                    </button>

                    {/* Delete button */}
                    <button
                      onClick={() => handleDelete(event.id)}
                      className="shrink-0 text-studio-text-dim hover:text-studio-danger transition-colors p-1"
                      title="Delete"
                    >
                      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M18 6L6 18M6 6l12 12" />
                      </svg>
                    </button>
                      </SortableSchedulerRow>
                    ))}
                  </SortableContext>
                </>
              )}

              {/* DTMF-triggered events section */}
              {dtmfEvents.length > 0 && (
                <>
                  <div className="px-3 py-1.5 bg-studio-surface-2/50">
                    <span className="text-[9px] font-bold text-studio-text-dim uppercase tracking-wider">{dict.schedulerPanel.dtmfArmed}</span>
                  </div>
                  <SortableContext items={dtmfEvents.map((e) => e.id)} strategy={verticalListSortingStrategy}>
                    {dtmfEvents.map((event) => (
                      <SortableSchedulerRow
                        key={event.id}
                        id={event.id}
                        className="flex items-center gap-2 px-3 py-2.5 hover:bg-studio-surface-2 transition-colors"
                      >
                    {/* DTMF badge */}
                    <div className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-studio-success/20 text-studio-success border border-studio-success/30 shrink-0 font-mono">
                      {event.dtmf_sequence || '???'}
                    </div>

                    {/* Overlay badge */}
                    {event.overlay && (
                      <div className="text-[9px] font-bold px-1 py-0.5 rounded bg-studio-warning/20 text-studio-warning border border-studio-warning/30 shrink-0">
                        OVERLAY
                      </div>
                    )}

                    {/* Event info */}
                    <div className="flex-1 min-w-0">
                      <div className="text-xs truncate text-studio-text">
                        {event.name}
                      </div>
                      <div className="text-[10px] text-studio-text-dim truncate">
                        🎯 {dict.schedulerPanel.waitingDtmf}
                      </div>
                    </div>

                    {/* Play Now button */}
                    <button
                      onClick={() => handlePlayNow(event)}
                      className="shrink-0 text-studio-accent hover:text-studio-accent-hover transition-colors p-1"
                      title="Play Now"
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="none">
                        <path d="M8 5v14l11-7z" />
                      </svg>
                    </button>

                    {/* Edit button */}
                    <button
                      onClick={() => handleEdit(event)}
                      className="shrink-0 text-studio-text-dim hover:text-studio-accent transition-colors p-1"
                      title="Edit"
                    >
                      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" />
                        <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" />
                      </svg>
                    </button>

                    {/* Delete button */}
                    <button
                      onClick={() => handleDelete(event.id)}
                      className="shrink-0 text-studio-text-dim hover:text-studio-danger transition-colors p-1"
                      title="Delete"
                    >
                      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M18 6L6 18M6 6l12 12" />
                      </svg>
                    </button>
                      </SortableSchedulerRow>
                    ))}
                  </SortableContext>
                </>
              )}
            </div>
          </DndContext>
        )}
      </div>

      {/* Confirm Dialog */}
      {DialogComponent}

      {/* Modal */}
      {showModal && (
        <AddEventModal
          files={files}
          editEvent={editEvent}
          onClose={() => { setShowModal(false); setEditEvent(null); }}
          onSave={handleSave}
        />
      )}
    </div>
  );
}
