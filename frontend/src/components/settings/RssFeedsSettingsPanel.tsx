'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Plus,
  Trash2,
  Zap,
  RefreshCw,
  Save,
  X,
  Globe,
  Clock,
  Tag,
  Power,
  Link2,
  ExternalLink,
  AlertCircle,
  CheckCircle2,
  XCircle,
  Podcast,
  Newspaper,
  Loader2,
} from 'lucide-react';
import { useAuth } from '../../lib/AuthContext';
import { useI18n } from '../../lib/I18nContext';
import { RssFeed, RssFeedFormData, RssFeedCheckResponse, SchedulerEvent } from '../../lib/types';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Constants ──────────────────────────────────────────────────────────

const DEFAULT_FORM: RssFeedFormData = {
  name: '',
  url: '',
  target_event_id: null,
  enabled: true,
  check_interval_minutes: 15,
  file_type: 'Podcast',
};

const FILE_TYPE_OPTIONS: { value: 'Podcast' | 'News'; label: string; icon: React.ReactNode }[] = [
  { value: 'Podcast', label: 'Podcast', icon: <Podcast className="w-3.5 h-3.5" /> },
  { value: 'News', label: 'News', icon: <Newspaper className="w-3.5 h-3.5" /> },
];

// ─── Helper: format relative time ───────────────────────────────────────

function timeAgo(isoString: string | null): string {
  if (!isoString) return 'Never';
  const now = Date.now();
  const then = new Date(isoString).getTime();
  const diffSec = Math.floor((now - then) / 1000);
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return new Date(isoString).toLocaleDateString();
}

function formatTime(isoString: string | null): string {
  if (!isoString) return '-';
  return new Date(isoString).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// ─── Helper: truncate URL ───────────────────────────────────────────────

function truncateUrl(url: string, maxLen = 45): string {
  if (url.length <= maxLen) return url;
  return url.substring(0, maxLen - 3) + '...';
}

// ─── Helper: extract hostname from URL ──────────────────────────────────

function hostname(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

// ─── Props ──────────────────────────────────────────────────────────────

interface RssFeedsSettingsPanelProps {
  onClose?: () => void;
}

// ═════════════════════════════════════════════════════════════════════════
//  MAIN COMPONENT
// ═════════════════════════════════════════════════════════════════════════

export default function RssFeedsSettingsPanel({ onClose }: RssFeedsSettingsPanelProps) {
  const { accessToken } = useAuth();
  const { dict } = useI18n();

  // ── State ──────────────────────────────────────────────────────────
  const [feeds, setFeeds] = useState<RssFeed[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [checkingIds, setCheckingIds] = useState<Set<string>>(new Set());
  const [deletingIds, setDeletingIds] = useState<Set<string>>(new Set());

  // Modal state
  const [showModal, setShowModal] = useState(false);
  const [editingFeed, setEditingFeed] = useState<RssFeed | null>(null);
  const [form, setForm] = useState<RssFeedFormData>(DEFAULT_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');

  // Scheduler events for linking
  const [schedulerEvents, setSchedulerEvents] = useState<SchedulerEvent[]>([]);
  const [loadingEvents, setLoadingEvents] = useState(false);

  // Delete confirmation
  const [deleteConfirmId, setDeleteConfirmId] = useState<string | null>(null);

  // ── Fetch all feeds ────────────────────────────────────────────────
  const fetchFeeds = useCallback(async () => {
    try {
      setLoading(true);
      setError('');
      const res = await fetch(`${API_BASE}/api/rss`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setFeeds(data.feeds || []);
    } catch (err: any) {
      setError(err.message || 'Error fetching RSS feeds');
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    fetchFeeds();
  }, [fetchFeeds]);

  // ── Fetch scheduler events for linking ─────────────────────────────
  const fetchSchedulerEvents = useCallback(async () => {
    try {
      setLoadingEvents(true);
      const res = await fetch(`${API_BASE}/api/scheduler/events`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (res.ok) {
        const data = await res.json();
        setSchedulerEvents(data.events || data || []);
      }
    } catch {
      // Silently fail — scheduler events are optional for linking
    } finally {
      setLoadingEvents(false);
    }
  }, [accessToken]);

  // ── Open modal for create ──────────────────────────────────────────
  const openCreateModal = () => {
    setEditingFeed(null);
    setForm(DEFAULT_FORM);
    setFormError('');
    setShowModal(true);
    fetchSchedulerEvents();
  };

  // ── Open modal for edit ────────────────────────────────────────────
  const openEditModal = (feed: RssFeed) => {
    setEditingFeed(feed);
    setForm({
      name: feed.name,
      url: feed.url,
      target_event_id: feed.target_event_id,
      enabled: feed.enabled,
      check_interval_minutes: feed.check_interval_minutes,
      file_type: feed.file_type,
    });
    setFormError('');
    setShowModal(true);
    fetchSchedulerEvents();
  };

  // ── Close modal ────────────────────────────────────────────────────
  const closeModal = () => {
    setShowModal(false);
    setEditingFeed(null);
    setForm(DEFAULT_FORM);
    setFormError('');
  };

  // ── Validate form ──────────────────────────────────────────────────
  const validateForm = (): boolean => {
    if (!form.name.trim()) {
      setFormError('Feed name is required');
      return false;
    }
    if (!form.url.trim()) {
      setFormError('Feed URL is required');
      return false;
    }
    if (!form.url.startsWith('http://') && !form.url.startsWith('https://')) {
      setFormError('URL must start with http:// or https://');
      return false;
    }
    if (form.check_interval_minutes < 1) {
      setFormError('Check interval must be at least 1 minute');
      return false;
    }
    return true;
  };

  // ── Save (create or update) ────────────────────────────────────────
  const handleSave = async () => {
    if (!validateForm()) return;

    setSaving(true);
    setFormError('');

    try {
      const isEdit = editingFeed !== null;
      const url = isEdit
        ? `${API_BASE}/api/rss/${editingFeed!.id}`
        : `${API_BASE}/api/rss`;
      const method = isEdit ? 'PUT' : 'POST';

      const res = await fetch(url, {
        method,
        headers: {
          'Content-Type': 'application/json',
          ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        },
        body: JSON.stringify(form),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `HTTP ${res.status}`);
      }

      await fetchFeeds();
      closeModal();
    } catch (err: any) {
      setFormError(err.message || 'Error saving feed');
    } finally {
      setSaving(false);
    }
  };

  // ── Delete feed ────────────────────────────────────────────────────
  const handleDelete = async (feedId: string) => {
    setDeletingIds((prev) => new Set(prev).add(feedId));
    setDeleteConfirmId(null);

    try {
      const res = await fetch(`${API_BASE}/api/rss/${feedId}`, {
        method: 'DELETE',
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await fetchFeeds();
    } catch (err: any) {
      setError(err.message || 'Error deleting feed');
    } finally {
      setDeletingIds((prev) => {
        const next = new Set(prev);
        next.delete(feedId);
        return next;
      });
    }
  };

  // ── Check now ──────────────────────────────────────────────────────
  const handleCheckNow = async (feedId: string) => {
    setCheckingIds((prev) => new Set(prev).add(feedId));

    try {
      const res = await fetch(`${API_BASE}/api/rss/${feedId}/check-now`, {
        method: 'POST',
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `HTTP ${res.status}`);
      }

      // Refresh feeds to see updated status
      await fetchFeeds();
    } catch (err: any) {
      setError(err.message || 'Error checking feed');
    } finally {
      setCheckingIds((prev) => {
        const next = new Set(prev);
        next.delete(feedId);
        return next;
      });
    }
  };

  // ── Render status badge ────────────────────────────────────────────
  const renderStatusBadge = (feed: RssFeed) => {
    if (feed.last_fetch_status === 'success') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-green-900/40 text-green-400 border border-green-500/30">
          <CheckCircle2 className="w-3 h-3" />
          Synced
          <span className="text-green-400/60 ml-0.5">{formatTime(feed.last_fetch_at)}</span>
        </span>
      );
    }

    if (feed.last_fetch_status === 'error') {
      return (
        <span
          className="group relative inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-red-900/40 text-red-400 border border-red-500/30 cursor-help"
        >
          <XCircle className="w-3 h-3" />
          Error
          {feed.last_fetch_error && (
            <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 hidden group-hover:block z-50">
              <div className="bg-studio-surface-2 border border-studio-border rounded-lg px-3 py-2 text-[10px] text-studio-text shadow-xl whitespace-nowrap max-w-[300px] overflow-hidden text-ellipsis">
                {feed.last_fetch_error}
              </div>
            </div>
          )}
        </span>
      );
    }

    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-studio-surface-2 text-studio-text-dim border border-studio-border">
        <Clock className="w-3 h-3" />
        Pending
      </span>
    );
  };

  // ── Render file type badge ─────────────────────────────────────────
  const renderFileTypeBadge = (fileType: 'News' | 'Podcast') => {
    if (fileType === 'Podcast') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium bg-purple-900/30 text-purple-400 border border-purple-500/30">
          <Podcast className="w-3 h-3" />
          Podcast
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium bg-blue-900/30 text-blue-400 border border-blue-500/30">
        <Newspaper className="w-3 h-3" />
        News
      </span>
    );
  };

  // ── Render scheduler event name for linked feeds ───────────────────
  const renderLinkedEvent = (targetEventId: string | null) => {
    if (!targetEventId) return null;
    const event = schedulerEvents.find((e) => e.id === targetEventId);
    if (!event) return (
      <span className="inline-flex items-center gap-1 text-[10px] text-amber-400/70 italic">
        <Trash2 className="w-3 h-3" />
        {dict.settingsRss.eventDeleted}
      </span>
    );
    const time = `${String(event.hour).padStart(2, '0')}:${String(event.minute).padStart(2, '0')}`;
    return (
      <span className="text-[10px] text-studio-text-dim flex items-center gap-1">
        <Link2 className="w-3 h-3 text-studio-accent/60" />
        {event.name}
        <span className="text-studio-text-dim/50">({time})</span>
      </span>
    );
  };

  // ═══════════════════════════════════════════════════════════════════
  //  RENDER
  // ═══════════════════════════════════════════════════════════════════

  return (
    <div className="flex flex-col h-full bg-studio-bg text-studio-text overflow-y-auto custom-scrollbar">
      {/* ─── Header ──────────────────────────────────────────────── */}
      <div className="sticky top-0 z-10 bg-studio-bg/95 backdrop-blur-sm border-b border-studio-border/50 px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Globe className="w-5 h-5 text-studio-accent" />
          <h2 className="text-sm font-bold text-studio-text">{dict.settingsRss.title}</h2>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={fetchFeeds}
            disabled={loading}
            className="p-2 rounded text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2 transition-colors disabled:opacity-40"
            title={dict.settingsRss.refreshTitle}
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button
            onClick={openCreateModal}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium bg-studio-accent text-white hover:bg-studio-accent-hover transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            {dict.settingsRss.addFeed}
          </button>
        </div>
      </div>

      {/* ─── Error Banner ────────────────────────────────────────── */}
      {error && (
        <div className="mx-4 mt-3 p-3 bg-red-900/30 border border-red-500/50 rounded flex items-start gap-2 text-red-400 text-xs">
          <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
          <span>{error}</span>
          <button onClick={() => setError('')} className="ml-auto p-0.5 hover:text-red-300">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* ─── Loading State ───────────────────────────────────────── */}
      {loading && feeds.length === 0 && (
        <div className="flex items-center justify-center h-48">
          <Loader2 className="w-6 h-6 animate-spin text-studio-accent" />
        </div>
      )}

      {/* ─── Empty State ─────────────────────────────────────────── */}
      {!loading && feeds.length === 0 && !error && (
        <div className="flex flex-col items-center justify-center h-48 text-studio-text-dim">
          <Globe className="w-10 h-10 mb-3 opacity-30" />
          <p className="text-sm font-medium">{dict.settingsRss.emptyTitle}</p>
          <p className="text-xs mt-1 opacity-60">{dict.settingsRss.emptyDesc}</p>
          <button
            onClick={openCreateModal}
            className="mt-4 flex items-center gap-1.5 px-4 py-2 rounded text-xs font-medium bg-studio-accent text-white hover:bg-studio-accent-hover transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            {dict.settingsRss.addFirstFeed}
          </button>
        </div>
      )}

      {/* ─── Feed List ───────────────────────────────────────────── */}
      {feeds.length > 0 && (
        <div className="p-4 space-y-2">
          {feeds.map((feed) => (
            <div
              key={feed.id}
              className="bg-studio-surface border border-studio-border/50 rounded-lg p-4 hover:border-studio-border transition-colors"
            >
              <div className="flex items-start justify-between gap-4">
                {/* Left: Feed Info */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <h3 className="text-sm font-semibold text-studio-text truncate">{feed.name}</h3>
                    {renderFileTypeBadge(feed.file_type)}
                    {!feed.enabled && (
                      <span className="text-[10px] text-studio-text-dim/50 italic">{dict.settingsRss.disabled}</span>
                    )}
                  </div>

                  {/* URL */}
                  <div className="flex items-center gap-1 text-[11px] text-studio-text-dim/60 mb-1.5">
                    <Globe className="w-3 h-3 shrink-0" />
                    <span className="truncate" title={feed.url}>
                      {truncateUrl(feed.url)}
                    </span>
                    <a
                      href={feed.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="hover:text-studio-accent transition-colors shrink-0"
                    >
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>

                  {/* Meta row */}
                  <div className="flex items-center gap-3 flex-wrap">
                    {/* Interval */}
                    <span className="text-[10px] text-studio-text-dim flex items-center gap-1">
                      <Clock className="w-3 h-3" />
                      Every {feed.check_interval_minutes}m
                    </span>

                    {/* Status */}
                    {renderStatusBadge(feed)}

                    {/* Linked event */}
                    {renderLinkedEvent(feed.target_event_id)}
                  </div>
                </div>

                {/* Right: Actions */}
                <div className="flex items-center gap-1 shrink-0">
                  {/* Check Now */}
                  <button
                    onClick={() => handleCheckNow(feed.id)}
                    disabled={checkingIds.has(feed.id)}
                    className="p-2 rounded text-studio-text-dim hover:text-studio-accent hover:bg-studio-surface-2 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                    title={dict.settingsRss.checkNowTitle}
                  >
                    {checkingIds.has(feed.id) ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Zap className="w-4 h-4" />
                    )}
                  </button>

                  {/* Edit */}
                  <button
                    onClick={() => openEditModal(feed)}
                    className="p-2 rounded text-studio-text-dim hover:text-white hover:bg-studio-surface-2 transition-colors"
                    title={dict.settingsRss.editFeedTitle}
                  >
                    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                    </svg>
                  </button>

                  {/* Delete */}
                  {deleteConfirmId === feed.id ? (
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => handleDelete(feed.id)}
                        disabled={deletingIds.has(feed.id)}
                        className="px-2 py-1.5 rounded text-[10px] font-medium bg-red-600 text-white hover:bg-red-500 transition-colors disabled:opacity-40"
                      >
                        {deletingIds.has(feed.id) ? (
                          <Loader2 className="w-3 h-3 animate-spin" />
                        ) : (
                          dict.settingsRss.confirmBtn
                        )}
                      </button>
                      <button
                        onClick={() => setDeleteConfirmId(null)}
                        className="px-2 py-1.5 rounded text-[10px] font-medium bg-studio-surface-2 text-studio-text-dim hover:text-white transition-colors"
                      >
                        {dict.common.cancel}
                      </button>
                    </div>
                  ) : (
                    <button
                      onClick={() => setDeleteConfirmId(feed.id)}
                      disabled={deletingIds.has(feed.id)}
                      className="p-2 rounded text-studio-text-dim hover:text-red-400 hover:bg-red-900/20 transition-colors disabled:opacity-40"
                      title={dict.settingsRss.deleteFeedTitle}
                    >
                      {deletingIds.has(feed.id) ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                      ) : (
                        <Trash2 className="w-4 h-4" />
                      )}
                    </button>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════ */}
      {/*  MODAL: Create / Edit Feed                                   */}
      {/* ══════════════════════════════════════════════════════════════ */}
      {showModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
          <div className="bg-studio-surface border border-studio-border rounded-xl shadow-2xl w-full max-w-lg mx-4 max-h-[90vh] overflow-y-auto">
            {/* Modal Header */}
            <div className="flex items-center justify-between px-5 py-4 border-b border-studio-border/50">
              <h3 className="text-sm font-bold text-studio-text flex items-center gap-2">
                {editingFeed ? (
                  <>
                    <svg className="w-4 h-4 text-studio-accent" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                    </svg>
                    {dict.settingsRss.editFeedHeader}
                  </>
                ) : (
                  <>
                    <Plus className="w-4 h-4 text-studio-accent" />
                    {dict.settingsRss.addFeedHeader}
                  </>
                )}
              </h3>
              <button
                onClick={closeModal}
                className="p-1.5 rounded text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-5 space-y-4">
              {/* Form Error */}
              {formError && (
                <div className="p-3 bg-red-500/15 border border-red-500/40 rounded flex items-start gap-2 text-red-700 dark:text-red-400 text-xs">
                  <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
                  <span>{formError}</span>
                </div>
              )}

              {/* Name */}
              <div>
                <label className="block text-[11px] text-studio-text-dim font-medium mb-1.5">
                  {dict.settingsRss.feedNameLabel}
                </label>
                <input
                  type="text"
                  value={form.name}
                  onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                  placeholder="e.g. Noticiero Central"
                  className="w-full bg-studio-surface-2 border border-studio-border rounded-lg py-2.5 px-3 text-sm text-studio-text placeholder-studio-text-dim/40 focus:outline-none focus:border-studio-accent transition-colors"
                />
              </div>

              {/* URL */}
              <div>
                <label className="block text-[11px] text-studio-text-dim font-medium mb-1.5">
                  {dict.settingsRss.feedUrlLabel}
                </label>
                <input
                  type="url"
                  value={form.url}
                  onChange={(e) => setForm((f) => ({ ...f, url: e.target.value }))}
                  placeholder="https://example.com/feed.xml"
                  className="w-full bg-studio-surface-2 border border-studio-border rounded-lg py-2.5 px-3 text-sm text-studio-text placeholder-studio-text-dim/40 focus:outline-none focus:border-studio-accent transition-colors font-mono"
                />
              </div>

              {/* File Type + Interval row */}
              <div className="grid grid-cols-2 gap-3">
                {/* File Type */}
                <div>
                  <label className="block text-[11px] text-studio-text-dim font-medium mb-1.5">
                    {dict.settingsRss.contentTypeLabel}
                  </label>
                  <div className="relative">
                    <select
                      value={form.file_type}
                      onChange={(e) => setForm((f) => ({ ...f, file_type: e.target.value as 'Podcast' | 'News' }))}
                      className="w-full appearance-none bg-studio-surface-2 border border-studio-border rounded-lg py-2.5 px-3 pr-8 text-sm text-studio-text focus:outline-none focus:border-studio-accent transition-colors"
                    >
                      {FILE_TYPE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>{opt.label}</option>
                      ))}
                    </select>
                    <div className="absolute inset-y-0 right-0 flex items-center pr-2.5 pointer-events-none text-studio-text-dim">
                      <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
                      </svg>
                    </div>
                  </div>
                </div>

                {/* Interval */}
                <div>
                  <label className="block text-[11px] text-studio-text-dim font-medium mb-1.5">
                    {dict.settingsRss.intervalLabel}
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={1440}
                    value={form.check_interval_minutes}
                    onChange={(e) => setForm((f) => ({ ...f, check_interval_minutes: parseInt(e.target.value) || 15 }))}
                    className="w-full bg-studio-surface-2 border border-studio-border rounded-lg py-2.5 px-3 text-sm text-studio-text focus:outline-none focus:border-studio-accent transition-colors"
                  />
                </div>
              </div>

              {/* Enabled Toggle */}
              <div className="flex items-center justify-between py-2">
                <div className="flex items-center gap-2">
                  <Power className={`w-4 h-4 ${form.enabled ? 'text-green-400' : 'text-studio-text-dim/50'}`} />
                  <span className="text-xs text-studio-text-dim font-medium">{dict.settingsRss.feedEnabledLabel}</span>
                </div>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input
                    type="checkbox"
                    checked={form.enabled}
                    onChange={(e) => setForm((f) => ({ ...f, enabled: e.target.checked }))}
                    className="sr-only peer"
                  />
                  <div className="w-9 h-5 rounded-full peer bg-studio-surface-2 border border-studio-border peer-checked:bg-studio-accent peer-checked:border-studio-accent after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:after:translate-x-full" />
                </label>
              </div>

              {/* Link to Scheduler Event */}
              <div>
                <label className="block text-[11px] text-studio-text-dim font-medium mb-1.5 flex items-center gap-1.5">
                  <Link2 className="w-3.5 h-3.5" />
                  {dict.settingsRss.linkEventLabel}
                </label>
                <div className="relative">
                  <select
                    value={form.target_event_id || ''}
                    onChange={(e) => setForm((f) => ({ ...f, target_event_id: e.target.value || null }))}
                    className="w-full appearance-none bg-studio-surface-2 border border-studio-border rounded-lg py-2.5 px-3 pr-8 text-sm text-studio-text focus:outline-none focus:border-studio-accent transition-colors"
                  >
                    <option value="">{dict.settingsRss.notLinkedOption}</option>
                    {schedulerEvents
                      .filter((ev) => ev.enabled)
                      .map((ev) => {
                        const time = `${String(ev.hour).padStart(2, '0')}:${String(ev.minute).padStart(2, '0')}`;
                        return (
                          <option key={ev.id} value={ev.id}>
                            {ev.name} ({time})
                          </option>
                        );
                      })}
                  </select>
                  <div className="absolute inset-y-0 right-0 flex items-center pr-2.5 pointer-events-none text-studio-text-dim">
                    <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
                    </svg>
                  </div>
                </div>
                {loadingEvents && (
                  <p className="text-[10px] text-studio-text-dim/50 mt-1 flex items-center gap-1">
                    <Loader2 className="w-3 h-3 animate-spin" /> {dict.settingsRss.loadingEvents}
                  </p>
                )}
                {!loadingEvents && schedulerEvents.filter((ev) => ev.enabled).length === 0 && (
                  <p className="text-[10px] text-studio-text-dim/50 mt-1">
                    {dict.settingsRss.noActiveEvents}
                  </p>
                )}
              </div>
            </div>

            {/* Modal Footer */}
            <div className="flex items-center justify-end gap-2 px-5 py-4 border-t border-studio-border/50">
              <button
                onClick={closeModal}
                className="px-4 py-2 rounded text-xs font-medium text-studio-text-dim hover:text-studio-text hover:bg-studio-surface-2 transition-colors"
              >
                {dict.common.cancel}
              </button>
              <button
                onClick={handleSave}
                disabled={saving}
                className="flex items-center gap-1.5 px-4 py-2 rounded text-xs font-medium bg-studio-accent text-white hover:bg-studio-accent-hover transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {saving ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Save className="w-3.5 h-3.5" />
                )}
                {saving ? 'Saving...' : editingFeed ? 'Update Feed' : 'Create Feed'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
