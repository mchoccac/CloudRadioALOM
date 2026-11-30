'use client';

import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../lib/AuthContext';
import { useToast } from '../lib/ToastContext';
import { useI18n } from '../lib/I18nContext';
import { useStation } from '../lib/StationContext';
import { useSettings } from '../lib/SettingsContext';
import { Drawer } from './ui/Drawer';

// ─── Types ─────────────────────────────────────────────────────────────

interface User {
  id: number;
  username: string;
  is_admin: boolean;
  full_access: boolean;
  is_default: boolean;
  is_locked: boolean;
  is_active: boolean;
  manage_users: boolean;
  edit_settings: boolean;
  edit_dsp: boolean;
  manage_library: boolean;
  manage_playlists: boolean;
  manage_cartwall: boolean;
  manage_scheduler: boolean;
  playback_control: boolean;
  edit_queue: boolean;
  use_mic: boolean;
  run_now_scheduler: boolean;
  created_at: string;
  updated_at: string;
}

interface UserFormData {
  username: string;
  password: string;
  pin: string;
  is_admin: boolean;
  full_access: boolean;
  is_default: boolean;
  is_active: boolean;
  manage_users: boolean;
  edit_settings: boolean;
  edit_dsp: boolean;
  manage_library: boolean;
  manage_playlists: boolean;
  manage_cartwall: boolean;
  manage_scheduler: boolean;
  playback_control: boolean;
  edit_queue: boolean;
  use_mic: boolean;
  run_now_scheduler: boolean;
}

const EMPTY_FORM: UserFormData = {
  username: '',
  password: '',
  pin: '',
  is_admin: false,
  full_access: false,
  is_default: false,
  is_active: true,
  manage_users: false,
  edit_settings: false,
  edit_dsp: false,
  manage_library: false,
  manage_playlists: false,
  manage_cartwall: false,
  manage_scheduler: false,
  playback_control: false,
  edit_queue: false,
  use_mic: false,
  run_now_scheduler: false,
};

const PERMISSION_LABELS: Record<string, string> = {
  manage_users: 'Manage Users',
  edit_settings: 'Edit Settings',
  edit_dsp: 'Edit DSP / FX',
  manage_library: 'Manage Library',
  manage_playlists: 'Manage Playlists',
  manage_cartwall: 'Manage Cart Wall',
  manage_scheduler: 'Manage Scheduler',
  playback_control: 'Playback Control',
  edit_queue: 'Edit Queue',
  use_mic: 'Use Microphone',
  run_now_scheduler: 'Run Scheduler Now',
};

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// ─── Props ─────────────────────────────────────────────────────────────

interface AdminPanelProps {
  open: boolean;
  onClose: () => void;
}

// ─── Component ─────────────────────────────────────────────────────────

export function AdminPanel({ open, onClose }: AdminPanelProps) {
  const { toast, confirm } = useToast();
  const { dict, t } = useI18n();
  const { accessToken, hasPermission } = useAuth();
  const { stations, refreshStations, activeStationId, setActiveStationId } = useStation();
  const { setWaveformEnabled } = useSettings();
  const [tab, setTab] = useState<'general' | 'users' | 'stations'>('general');
  const [moduleStates, setModuleStates] = useState<Record<string, boolean>>({});
  const [modulesLoading, setModulesLoading] = useState(false);

  const fetchModuleStates = useCallback(async () => {
    setModulesLoading(true);
    try {
      const headers: Record<string, string> = {};
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
      const res = await fetch(`${API_BASE}/api/settings/modules`, { headers });
      if (res.ok) {
        const data = await res.json();
        setModuleStates(data.modules || {});
      }
    } catch {
      // ignore
    } finally {
      setModulesLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    if (open && tab === 'general') {
      fetchModuleStates();
    }
  }, [open, tab, activeStationId, fetchModuleStates]);

  const handleToggleModule = useCallback(async (moduleId: string, nextVal: boolean) => {
    setModuleStates((prev) => ({ ...prev, [moduleId]: nextVal }));
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
      const res = await fetch(`${API_BASE}/api/settings/modules/${moduleId}`, {
        method: 'PUT',
        headers,
        body: JSON.stringify({ enabled: nextVal }),
      });
      if (res.ok) {
        const data = await res.json();
        setModuleStates(data.modules || {});
        if (moduleId === 'waveform') setWaveformEnabled(nextVal);
        if (moduleId === 'microphone' && typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('alom-mic-enabled-changed', { detail: nextVal }));
        }
        toast({ type: 'success', message: dict.common.autoSaved });
      } else {
        setModuleStates((prev) => ({ ...prev, [moduleId]: !nextVal }));
      }
    } catch {
      setModuleStates((prev) => ({ ...prev, [moduleId]: !nextVal }));
    }
  }, [accessToken, dict.common.autoSaved, setWaveformEnabled, toast]);

  const handleToggleAllModules = useCallback(async (enableAll: boolean) => {
    if (!enableAll) {
      const ok = await confirm({
        title: dict.common.disableAll,
        message: dict.common.disableAllConfirm,
        confirmLabel: dict.common.disableAll,
        cancelLabel: dict.common.cancel,
        variant: 'danger',
      });
      if (!ok) return;
    }
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
      const res = await fetch(`${API_BASE}/api/settings/modules/toggle-all`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ enabled: enableAll }),
      });
      if (res.ok) {
        const data = await res.json();
        setModuleStates(data.modules || {});
        setWaveformEnabled(enableAll);
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('alom-mic-enabled-changed', { detail: enableAll }));
        }
        toast({ type: 'success', message: dict.common.autoSaved });
      }
    } catch {
      toast({ type: 'error', message: 'Failed to update modules' });
    }
  }, [accessToken, confirm, dict.common.autoSaved, dict.common.cancel, dict.common.disableAll, dict.common.disableAllConfirm, setWaveformEnabled, toast]);

  // Station creation state
  const [newStationSlug, setNewStationSlug] = useState('');
  const [newStationName, setNewStationName] = useState('');
  const [newStationGenre, setNewStationGenre] = useState('Various');
  const [stationBusy, setStationBusy] = useState(false);

  // Authentication is always required - no toggle option
  const authRequired = true;

  // Users list
  const [users, setUsers] = useState<User[]>([]);
  const [usersLoading, setUsersLoading] = useState(false);

  // Create / Edit modal
  const [showUserModal, setShowUserModal] = useState(false);
  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [formData, setFormData] = useState<UserFormData>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  // Reset password modal
  const [showResetPw, setShowResetPw] = useState(false);
  const [resetPwUser, setResetPwUser] = useState<User | null>(null);
  const [newPassword, setNewPassword] = useState('');
  const [resetPwSaving, setResetPwSaving] = useState(false);

  // ── Fetch users ──────────────────────────────────────────────────────

  const fetchUsers = useCallback(async () => {
    if (!accessToken) return;
    setUsersLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/users`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (res.ok) {
        const data = await res.json();
        setUsers(data);
      }
    } catch (err) {
      console.error('Failed to fetch users:', err);
    } finally {
      setUsersLoading(false);
    }
  }, [accessToken]);

  // ── Load data when drawer opens ──────────────────────────────────────

  useEffect(() => {
    if (open) {
      if (hasPermission('manage_users')) {
        fetchUsers();
      }
    }
  }, [open, fetchUsers, hasPermission]);

  // ── Open create modal ────────────────────────────────────────────────

  const openCreateModal = () => {
    setEditingUser(null);
    setFormData(EMPTY_FORM);
    setError('');
    setShowUserModal(true);
  };

  // ── Open edit modal ──────────────────────────────────────────────────

  const openEditModal = (user: User) => {
    setEditingUser(user);
    setFormData({
      username: user.username,
      password: '',
      pin: '',
      is_admin: user.is_admin,
      full_access: user.full_access,
      is_default: user.is_default,
      is_active: user.is_active,
      manage_users: user.manage_users,
      edit_settings: user.edit_settings,
      edit_dsp: user.edit_dsp,
      manage_library: user.manage_library,
      manage_playlists: user.manage_playlists,
      manage_cartwall: user.manage_cartwall,
      manage_scheduler: user.manage_scheduler,
      playback_control: user.playback_control,
      edit_queue: user.edit_queue,
      use_mic: user.use_mic,
      run_now_scheduler: user.run_now_scheduler,
    });
    setError('');
    setShowUserModal(true);
  };

  // ── Save user (create or update) ─────────────────────────────────────

  const handleSaveUser = async () => {
    if (!accessToken) return;
    setSaving(true);
    setError('');

    if (formData.pin && formData.pin.length !== 4) {
      setError('PIN must be exactly 4 digits (or empty to clear/keep)');
      setSaving(false);
      return;
    }

    try {
      const body: Record<string, unknown> = {
        username: formData.username,
        password: formData.password || undefined,
        pin: formData.pin || undefined,
        is_admin: formData.is_admin,
        full_access: formData.full_access,
        is_default: formData.is_default,
        is_active: formData.is_active,
        permissions: {
          manage_users: formData.manage_users,
          edit_settings: formData.edit_settings,
          edit_dsp: formData.edit_dsp,
          manage_library: formData.manage_library,
          manage_playlists: formData.manage_playlists,
          manage_cartwall: formData.manage_cartwall,
          manage_scheduler: formData.manage_scheduler,
          playback_control: formData.playback_control,
          edit_queue: formData.edit_queue,
          use_mic: formData.use_mic,
          run_now_scheduler: formData.run_now_scheduler,
        },
      };

      // Clean up empty password/pin for edit
      if (editingUser) {
        if (!body.password) delete body.password;
        if (!body.pin) delete body.pin;
      }

      const url = editingUser
        ? `${API_BASE}/api/users/${editingUser.id}`
        : `${API_BASE}/api/users`;
      const method = editingUser ? 'PUT' : 'POST';

      const res = await fetch(url, {
        method,
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${accessToken}`,
        },
        body: JSON.stringify(body),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: 'Failed to save user' }));
        throw new Error(errData.detail || 'Failed to save user');
      }

      setShowUserModal(false);
      fetchUsers();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to save user');
    } finally {
      setSaving(false);
    }
  };

  // ── Delete user ──────────────────────────────────────────────────────

  const handleDeleteUser = async (user: User) => {
    if (!accessToken) return;
    if (user.id === 1) {
      toast({ type: 'warning', message: dict.admin.cannotDeleteMaster });
      return;
    }
    const confirmed = await confirm({
      title: dict.admin.delete,
      message: t(dict.admin.deleteConfirm, { username: user.username }),
      confirmLabel: dict.admin.delete,
      cancelLabel: dict.common.cancel,
      variant: 'danger',
    });
    if (!confirmed) return;

    try {
      const res = await fetch(`${API_BASE}/api/users/${user.id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!res.ok) throw new Error('Failed to delete user');
      fetchUsers();
    } catch (err) {
      console.error('Failed to delete user:', err);
    }
  };

  // ── Reset password ───────────────────────────────────────────────────

  const handleResetPassword = async () => {
    if (!accessToken || !resetPwUser || !newPassword) return;
    setResetPwSaving(true);
    try {
      const res = await fetch(`${API_BASE}/api/users/${resetPwUser.id}`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${accessToken}`,
        },
        body: JSON.stringify({ password: newPassword }),
      });
      if (!res.ok) throw new Error('Failed to reset password');
      setShowResetPw(false);
      setNewPassword('');
      setResetPwUser(null);
    } catch (err) {
      console.error('Failed to reset password:', err);
    } finally {
      setResetPwSaving(false);
    }
  };

  const canManageUsers = hasPermission('manage_users');
  const canEditSettings = hasPermission('edit_settings');

  return (
    <>
      <Drawer open={open} onClose={onClose} title={dict.admin.title} width={560}>
        {/* Tabs */}
        <div className="flex border-b border-studio-border">
          <button
            onClick={() => setTab('general')}
            className={`flex-1 px-4 py-3 text-sm font-bold transition-colors ${
              tab === 'general'
                ? 'text-studio-accent border-b-2 border-studio-accent'
                : 'text-studio-text-dim hover:text-studio-text'
            }`}
          >
            {dict.admin.generalTab}
          </button>
          <button
            onClick={() => setTab('users')}
            className={`flex-1 px-4 py-3 text-sm font-bold transition-colors ${
              tab === 'users'
                ? 'text-studio-accent border-b-2 border-studio-accent'
                : 'text-studio-text-dim hover:text-studio-text'
            }`}
          >
            {dict.admin.usersTab}
          </button>
          <button
            data-testid="admin-stations-tab"
            onClick={() => { setTab('stations'); refreshStations(); }}
            className={`flex-1 px-4 py-3 text-sm font-bold transition-colors ${
              tab === 'stations'
                ? 'text-studio-accent border-b-2 border-studio-accent'
                : 'text-studio-text-dim hover:text-studio-text'
            }`}
          >
            {dict.admin.stationsTab || 'Stations'}
          </button>
        </div>

        {/* Tab: General */}
        {tab === 'general' && (
          <div className="p-4 space-y-4">
            <div className="bg-studio-surface-2 rounded-xl p-4 border border-studio-border">
              <div>
                <h3 className="text-sm font-bold text-studio-text">{dict.admin.authRequiredTitle}</h3>
                <p className="text-xs text-studio-text-dim mt-1">
                  {dict.admin.authRequiredDesc}
                </p>
              </div>
              <div className="mt-3 text-xs text-studio-text-dim">
                {dict.admin.statusLabel} <span className="text-green-400 font-bold">{dict.admin.statusOn}</span>
                {' — '}
                {dict.admin.loginRequiredNote}
              </div>
            </div>

            {hasPermission('edit_settings') && (
              <div className="bg-studio-surface-2 rounded-xl p-4 border border-studio-border space-y-3" data-testid="modules-switchboard">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <h3 className="text-sm font-bold text-studio-text">{dict.common.modulesTitle}</h3>
                    <p className="text-xs text-studio-text-dim mt-0.5">{dict.common.modulesDesc}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      data-testid="modules-enable-all-btn"
                      onClick={() => handleToggleAllModules(true)}
                      className="px-2.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-400 border border-emerald-500/30 text-xs font-bold transition-colors"
                    >
                      {dict.common.enableAll}
                    </button>
                    <button
                      type="button"
                      data-testid="modules-disable-all-btn"
                      onClick={() => handleToggleAllModules(false)}
                      className="px-2.5 py-1.5 rounded-lg bg-studio-surface hover:bg-red-500/20 text-studio-text-dim hover:text-red-400 border border-studio-border hover:border-red-500/30 text-xs font-bold transition-colors"
                    >
                      {dict.common.disableAll}
                    </button>
                  </div>
                </div>

                <div className="divide-y divide-studio-border/50 border border-studio-border/60 rounded-lg overflow-hidden bg-studio-surface">
                  {(Object.keys(dict.common.moduleNames) as Array<keyof typeof dict.common.moduleNames>).map((modId) => {
                    const isOn = Boolean(moduleStates[modId]);
                    return (
                      <div
                        key={modId}
                        className="flex items-center justify-between px-3 py-2 text-xs"
                        data-testid={`module-row-${modId}`}
                      >
                        <span className="font-medium text-studio-text">
                          {dict.common.moduleNames[modId]}
                        </span>
                        <button
                          type="button"
                          disabled={modulesLoading}
                          data-testid={`module-toggle-${modId}`}
                          onClick={() => handleToggleModule(modId, !isOn)}
                          className={`px-2.5 py-1 rounded text-[11px] font-bold uppercase tracking-wider transition-all ${
                            isOn
                              ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                              : 'bg-studio-surface-2 text-studio-text-dim border border-studio-border'
                          }`}
                        >
                          {isOn ? 'ON' : 'OFF'}
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {hasPermission('edit_settings') && (
              <div className="bg-studio-surface-2 rounded-xl p-4 border border-red-500/30 flex items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-bold text-studio-text">{dict.common.restoreAllDefaults}</h3>
                  <p className="text-xs text-studio-text-dim mt-1">
                    {dict.common.restoreAllDefaultsConfirm}
                  </p>
                </div>
                <button
                  type="button"
                  data-testid="restore-all-defaults-btn"
                  onClick={async () => {
                    const ok = await confirm({
                      title: dict.common.restoreAllDefaults,
                      message: dict.common.restoreAllDefaultsConfirm,
                      confirmLabel: dict.common.restoreAllDefaults,
                      cancelLabel: dict.common.cancel,
                      variant: 'danger',
                    });
                    if (!ok) return;
                    const res = await fetch(`${API_BASE}/api/settings/reset-all`, { method: 'POST' });
                    if (res.ok) {
                      toast({ type: 'success', message: dict.common.autoSaved });
                    } else {
                      toast({ type: 'error', message: 'Failed to restore defaults' });
                    }
                  }}
                  className="shrink-0 px-3 py-2 rounded-lg bg-red-500/20 hover:bg-red-500/30 text-red-400 border border-red-500/30 text-xs font-bold transition-colors"
                >
                  {dict.common.restoreAllDefaults}
                </button>
              </div>
            )}
          </div>
        )}

        {/* Tab: Stations (Multi-Tenant) */}
        {tab === 'stations' && (
          <div className="p-4 space-y-4">
            <div className="bg-studio-surface-2 rounded-xl p-4 border border-studio-border space-y-3">
              <h3 className="text-sm font-bold text-studio-text">
                {dict.admin.createStationTitle || 'Create Station'}
              </h3>
              <div className="grid grid-cols-2 gap-2">
                <input
                  data-testid="station-slug-input"
                  type="text"
                  placeholder="slug (e.g. rock-fm)"
                  value={newStationSlug}
                  onChange={(e) => setNewStationSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ''))}
                  className="bg-studio-surface border border-studio-border rounded-lg px-3 py-1.5 text-xs text-studio-text"
                />
                <input
                  data-testid="station-name-input"
                  type="text"
                  placeholder="Station Name"
                  value={newStationName}
                  onChange={(e) => setNewStationName(e.target.value)}
                  className="bg-studio-surface border border-studio-border rounded-lg px-3 py-1.5 text-xs text-studio-text"
                />
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  placeholder="Genre"
                  value={newStationGenre}
                  onChange={(e) => setNewStationGenre(e.target.value)}
                  className="flex-1 bg-studio-surface border border-studio-border rounded-lg px-3 py-1.5 text-xs text-studio-text"
                />
                <button
                  data-testid="create-station-btn"
                  disabled={stationBusy || !newStationSlug.trim() || !newStationName.trim()}
                  onClick={async () => {
                    setStationBusy(true);
                    try {
                      const res = await fetch(`${API_BASE}/api/stations`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                          slug: newStationSlug.trim(),
                          name: newStationName.trim(),
                          genre: newStationGenre.trim() || 'Various',
                        }),
                      });
                      if (res.ok) {
                        setNewStationSlug('');
                        setNewStationName('');
                        await refreshStations();
                        toast({ type: 'success', message: dict.admin.stationCreated || 'Station created' });
                      } else {
                        const err = await res.json().catch(() => ({}));
                        toast({ type: 'error', message: err.detail || 'Failed to create station' });
                      }
                    } finally {
                      setStationBusy(false);
                    }
                  }}
                  className="px-3 py-1.5 rounded-lg bg-studio-accent text-black text-xs font-bold disabled:opacity-50"
                >
                  + {dict.admin.addStationBtn || 'Add'}
                </button>
              </div>
            </div>

            <div className="space-y-2">
              {stations.map((st) => (
                <div
                  key={st.id}
                  data-testid={`station-row-${st.slug}`}
                  className="bg-studio-surface-2 rounded-xl p-3 border border-studio-border flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-studio-text truncate">{st.name}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-studio-surface text-studio-text-dim font-mono">
                        {st.slug}
                      </span>
                      {st.id === activeStationId && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-400 font-bold">
                          ACTIVE
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-studio-text-dim mt-0.5">
                      ID: {st.id} · {st.genre} · {st.icecast_mount}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {st.id !== activeStationId && (
                      <button
                        onClick={() => setActiveStationId(st.id)}
                        className="px-2 py-1 text-xs rounded-lg bg-studio-surface hover:bg-studio-border text-studio-text"
                      >
                        Switch
                      </button>
                    )}
                    {st.id !== 1 && (
                      <button
                        onClick={async () => {
                          const res = await fetch(`${API_BASE}/api/stations/${st.id}`, { method: 'DELETE' });
                          if (res.ok) {
                            await refreshStations();
                            toast({ type: 'success', message: dict.admin.stationDeleted || 'Station deleted' });
                          }
                        }}
                        className="px-2 py-1 text-xs rounded-lg bg-red-500/20 hover:bg-red-500/30 text-red-400"
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Tab: Users */}
        {tab === 'users' && (
          <div className="p-4 space-y-4">
            {canManageUsers ? (
              <>
                {/* Create button */}
                <button
                  onClick={openCreateModal}
                  className="w-full py-2.5 rounded-xl bg-gradient-to-r from-studio-accent to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-bold transition-all shadow-lg"
                >
                  {dict.admin.createUserBtn}
                </button>

                {/* Users list */}
                {usersLoading ? (
                  <div className="text-center text-studio-text-dim py-8">{dict.admin.loadingUsers}</div>
                ) : users.length === 0 ? (
                  <div className="text-center text-studio-text-dim py-8">{dict.admin.noUsers}</div>
                ) : (
                  <div className="space-y-2">
                    {users.map((user) => (
                      <div
                        key={user.id}
                        className="bg-studio-surface-2 rounded-xl p-3 border border-studio-border flex items-center justify-between"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-bold text-studio-text truncate">
                              {user.username}
                            </span>
                            {user.id === 1 && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-yellow-500/20 text-yellow-400 font-bold">
                                MASTER
                              </span>
                            )}
                            {user.is_admin && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-400 font-bold">
                                ADMIN
                              </span>
                            )}
                            {user.full_access && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-green-500/20 text-green-400 font-bold">
                                FULL
                              </span>
                            )}
                            {!user.is_active && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-red-500/20 text-red-400 font-bold">
                                DISABLED
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-studio-text-dim mt-0.5">
                            ID: {user.id} · Created: {new Date(user.created_at).toLocaleDateString()}
                          </div>
                        </div>

                        <div className="flex items-center gap-1 shrink-0 ml-2">
                          <button
                            onClick={() => openEditModal(user)}
                            className="px-2 py-1 text-xs rounded-lg bg-studio-surface hover:bg-studio-border text-studio-text-dim hover:text-studio-text transition-colors"
                            title={dict.admin.edit}
                          >
                            Edit
                          </button>
                          <button
                            onClick={() => {
                              setResetPwUser(user);
                              setNewPassword('');
                              setShowResetPw(true);
                            }}
                            className="px-2 py-1 text-xs rounded-lg bg-studio-surface hover:bg-studio-border text-studio-text-dim hover:text-yellow-400 transition-colors"
                            title={dict.admin.resetPasswordBtn}
                          >
                            PW
                          </button>
                          <button
                            onClick={() => handleDeleteUser(user)}
                            disabled={user.id === 1}
                            className="px-2 py-1 text-xs rounded-lg bg-studio-surface hover:bg-studio-border text-studio-text-dim hover:text-red-400 transition-colors disabled:opacity-30 disabled:cursor-not-allowed"
                            title={user.id === 1 ? 'Cannot delete Master Admin' : 'Delete user'}
                          >
                            Del
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <div className="text-studio-text-dim text-sm text-center py-8">
                You don't have permission to manage users.
              </div>
            )}
          </div>
        )}
      </Drawer>

      {/* ── Create/Edit User Modal ──────────────────────────────────────── */}
      {showUserModal && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60">
          <div className="bg-studio-surface border border-studio-border rounded-2xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
            <div className="px-5 py-4 border-b border-studio-border flex items-center justify-between">
              <h3 className="text-sm font-bold text-studio-text">
                {editingUser ? t(dict.admin.editUserTitle, { username: editingUser.username }) : dict.admin.createUserTitle}
              </h3>
              <button
                onClick={() => setShowUserModal(false)}
                className="text-studio-text-dim hover:text-studio-text"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M18 6L6 18M6 6l12 12" />
                </svg>
              </button>
            </div>

            <div className="p-5 space-y-4">
              {/* Username */}
              <div>
                <label className="block text-xs text-studio-text-dim mb-1">{dict.auth.username}</label>
                <input
                  type="text"
                  value={formData.username}
                  onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg bg-studio-surface-2 border border-studio-border text-studio-text text-sm focus:outline-none focus:ring-2 focus:ring-studio-accent"
                  placeholder={dict.auth.username}
                />
              </div>

              {/* Password */}
              <div>
                <label className="block text-xs text-studio-text-dim mb-1">
                  {dict.auth.password} {editingUser && dict.admin.passwordKeepHint}
                </label>
                <input
                  type="password"
                  value={formData.password}
                  onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg bg-studio-surface-2 border border-studio-border text-studio-text text-sm focus:outline-none focus:ring-2 focus:ring-studio-accent"
                  placeholder={editingUser ? dict.admin.newPasswordOptional : dict.auth.password}
                />
              </div>

              {/* PIN */}
              <div>
                <label className="block text-xs text-studio-text-dim mb-1">{dict.admin.pinLabel}</label>
                <input
                  type="text"
                  value={formData.pin}
                  onChange={(e) => {
                    const val = e.target.value.replace(/[^0-9]/g, '');
                    setFormData({ ...formData, pin: val });
                  }}
                  className="w-full px-3 py-2 rounded-lg bg-studio-surface-2 border border-studio-border text-studio-text text-sm focus:outline-none focus:ring-2 focus:ring-studio-accent"
                  placeholder={dict.admin.pinPlaceholder}
                  maxLength={4}
                />
              </div>

              {/* Role Presets */}
              <div>
                <h4 className="text-xs font-bold text-studio-text mb-2">{dict.admin.rolePresetsTitle}</h4>
                <div className="flex flex-wrap gap-1.5">
                  {[
                    {
                      id: 'admin',
                      label: dict.admin.presetAdmin,
                      apply: {
                        is_admin: true, full_access: true,
                        manage_users: true, edit_settings: true, edit_dsp: true,
                        manage_library: true, manage_playlists: true, manage_cartwall: true,
                        manage_scheduler: true, playback_control: true, edit_queue: true,
                        use_mic: true, run_now_scheduler: true,
                      },
                    },
                    {
                      id: 'manager',
                      label: dict.admin.presetManager,
                      apply: {
                        is_admin: false, full_access: false,
                        manage_users: false, edit_settings: true, edit_dsp: true,
                        manage_library: true, manage_playlists: true, manage_cartwall: true,
                        manage_scheduler: true, playback_control: true, edit_queue: true,
                        use_mic: true, run_now_scheduler: true,
                      },
                    },
                    {
                      id: 'dj',
                      label: dict.admin.presetDj,
                      apply: {
                        is_admin: false, full_access: false,
                        manage_users: false, edit_settings: false, edit_dsp: false,
                        manage_library: false, manage_playlists: false, manage_cartwall: false,
                        manage_scheduler: false, playback_control: true, edit_queue: true,
                        use_mic: true, run_now_scheduler: true,
                      },
                    },
                    {
                      id: 'music',
                      label: dict.admin.presetMusicDirector,
                      apply: {
                        is_admin: false, full_access: false,
                        manage_users: false, edit_settings: false, edit_dsp: false,
                        manage_library: true, manage_playlists: true, manage_cartwall: true,
                        manage_scheduler: false, playback_control: false, edit_queue: true,
                        use_mic: false, run_now_scheduler: false,
                      },
                    },
                    {
                      id: 'traffic',
                      label: dict.admin.presetTraffic,
                      apply: {
                        is_admin: false, full_access: false,
                        manage_users: false, edit_settings: false, edit_dsp: false,
                        manage_library: false, manage_playlists: false, manage_cartwall: false,
                        manage_scheduler: true, playback_control: false, edit_queue: false,
                        use_mic: false, run_now_scheduler: true,
                      },
                    },
                    {
                      id: 'viewer',
                      label: dict.admin.presetViewer,
                      apply: {
                        is_admin: false, full_access: false,
                        manage_users: false, edit_settings: false, edit_dsp: false,
                        manage_library: false, manage_playlists: false, manage_cartwall: false,
                        manage_scheduler: false, playback_control: false, edit_queue: false,
                        use_mic: false, run_now_scheduler: false,
                      },
                    },
                  ].map((preset) => (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => setFormData((prev) => ({ ...prev, ...preset.apply }))}
                      className="px-2.5 py-1 text-[11px] font-medium rounded-lg bg-studio-surface-2 border border-studio-border text-studio-text-dim hover:text-studio-text hover:border-studio-accent/50 transition-colors"
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Toggle flags */}
              <div className="grid grid-cols-2 gap-3">
                <ToggleField
                  label={dict.admin.adminFlag}
                  value={formData.is_admin}
                  onChange={(v) => setFormData({ ...formData, is_admin: v })}
                />
                <ToggleField
                  label={dict.admin.fullAccessFlag}
                  value={formData.full_access}
                  onChange={(v) => setFormData({ ...formData, full_access: v })}
                />
                <ToggleField
                  label={dict.admin.defaultUserFlag}
                  value={formData.is_default}
                  onChange={(v) => setFormData({ ...formData, is_default: v })}
                />
                <ToggleField
                  label={dict.admin.activeFlag}
                  value={formData.is_active}
                  onChange={(v) => setFormData({ ...formData, is_active: v })}
                />
              </div>

              {/* Granular Permissions */}
              <div>
                <h4 className="text-xs font-bold text-studio-text mb-2">{dict.admin.granularPermissions}</h4>
                <div className="grid grid-cols-2 gap-2">
                  {Object.entries(PERMISSION_LABELS).map(([key, label]) => (
                    <ToggleField
                      key={key}
                      label={dict.admin.permissions[key as keyof typeof dict.admin.permissions] || label}
                      value={Boolean(formData[key as keyof UserFormData])}
                      onChange={(v) => setFormData({ ...formData, [key]: v })}
                      disabled={formData.full_access}
                    />
                  ))}
                </div>
                {formData.full_access && (
                  <p className="text-[10px] text-studio-text-dim mt-1">
                    {dict.admin.fullAccessOverride}
                  </p>
                )}
              </div>

              {error && (
                <div className="text-red-400 text-xs text-center bg-red-400/10 rounded-lg px-3 py-2">
                  {error}
                </div>
              )}

              {/* Actions */}
              <div className="flex gap-2 pt-2">
                <button
                  onClick={() => setShowUserModal(false)}
                  className="flex-1 py-2 rounded-xl bg-studio-surface-2 hover:bg-studio-border text-studio-text-dim text-sm font-bold transition-colors"
                >
                  {dict.common.cancel}
                </button>
                <button
                  onClick={handleSaveUser}
                  disabled={saving || !formData.username || (!editingUser && !formData.password)}
                  className="flex-1 py-2 rounded-xl bg-gradient-to-r from-studio-accent to-blue-600 hover:from-cyan-400 hover:to-blue-500 disabled:from-studio-surface-2 disabled:to-studio-surface-2 disabled:text-studio-text-dim text-white text-sm font-bold transition-all"
                >
                  {saving ? dict.admin.saving : editingUser ? dict.admin.updateUser : dict.admin.createUser}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Reset Password Modal ────────────────────────────────────────── */}
      {showResetPw && resetPwUser && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/60">
          <div className="bg-studio-surface border border-studio-border rounded-2xl shadow-2xl w-full max-w-sm">
            <div className="px-5 py-4 border-b border-studio-border">
              <h3 className="text-sm font-bold text-studio-text">
                {t(dict.admin.resetPasswordTitle, { username: resetPwUser.username })}
              </h3>
            </div>
            <div className="p-5 space-y-4">
              <div>
                <label className="block text-xs text-studio-text-dim mb-1">{dict.admin.newPasswordLabel}</label>
                <input
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-studio-surface-2 border border-studio-border text-studio-text text-sm focus:outline-none focus:ring-2 focus:ring-studio-accent"
                  placeholder={dict.admin.newPasswordPlaceholder}
                  autoFocus
                />
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => setShowResetPw(false)}
                  className="flex-1 py-2 rounded-xl bg-studio-surface-2 hover:bg-studio-border text-studio-text-dim text-sm font-bold transition-colors"
                >
                  {dict.common.cancel}
                </button>
                <button
                  onClick={handleResetPassword}
                  disabled={resetPwSaving || !newPassword}
                  className="flex-1 py-2 rounded-xl bg-gradient-to-r from-yellow-500 to-orange-600 hover:from-yellow-400 hover:to-orange-500 disabled:from-studio-surface-2 disabled:to-studio-surface-2 disabled:text-studio-text-dim text-white text-sm font-bold transition-all"
                >
                  {resetPwSaving ? dict.admin.resetting : dict.admin.resetPasswordBtn}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

// ─── Toggle Field Sub-component ────────────────────────────────────────

function ToggleField({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string;
  value: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <div
      className={`flex items-center justify-between gap-2 px-3 py-2 rounded-lg border transition-colors select-none ${
        value
          ? 'bg-studio-accent/10 border-studio-accent/30'
          : 'bg-studio-surface-2 border-studio-border'
      } ${disabled ? 'opacity-50' : ''}`}
    >
      <span className="text-xs text-studio-text">{label}</span>
      <button
        type="button"
        onClick={() => !disabled && onChange(!value)}
        disabled={disabled}
        className={`relative w-8 h-4 rounded-full transition-colors shrink-0 cursor-pointer ${
          value ? 'bg-studio-accent' : 'bg-studio-border'
        }`}
      >
        <span
          className={`absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full shadow transition-transform ${
            value ? 'translate-x-4' : 'translate-x-0'
          }`}
        />
      </button>
    </div>
  );
}
