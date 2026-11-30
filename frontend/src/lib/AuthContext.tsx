'use client';

import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';

// ─── Types ─────────────────────────────────────────────────────────────

export interface UserPermissions {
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

export interface User {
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

export interface AuthState {
  /** Whether the user is authenticated */
  authenticated: boolean;
  /** The current user (null if not authenticated) */
  user: User | null;
  /** JWT access token */
  accessToken: string | null;
  /** JWT refresh token */
  refreshToken: string | null;
  /** Whether the UI is locked */
  locked: boolean;
  /** Whether authentication is required globally */
  authRequired: boolean;
  /** Whether auth status is still loading */
  loading: boolean;
}

interface AuthContextType extends AuthState {
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  lock: () => Promise<void>;
  unlock: (password?: string, pin?: string) => Promise<void>;
  hasPermission: (permission: string) => boolean;
  refreshAuth: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// ─── Constants ─────────────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const STORAGE_KEY_ACCESS = 'alom_access_token';
const STORAGE_KEY_REFRESH = 'alom_refresh_token';

// ─── Helper: Map permission string to User field ───────────────────────

const PERMISSION_MAP: Record<string, keyof User> = {
  manage_users: 'manage_users',
  edit_settings: 'edit_settings',
  edit_dsp: 'edit_dsp',
  manage_library: 'manage_library',
  manage_playlists: 'manage_playlists',
  manage_cartwall: 'manage_cartwall',
  manage_scheduler: 'manage_scheduler',
  playback_control: 'playback_control',
  edit_queue: 'edit_queue',
  use_mic: 'use_mic',
  run_now_scheduler: 'run_now_scheduler',
};

// ─── Provider ──────────────────────────────────────────────────────────

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<AuthState>({
    authenticated: false,
    user: null,
    accessToken: null,
    refreshToken: null,
    locked: false,
    authRequired: true,
    loading: true,
  });

  const refreshTimerRef = useRef<NodeJS.Timeout | null>(null);

  // ── Attach Bearer token automatically to backend API fetch calls ────
  // Install synchronously on first render so child useEffects also receive Bearer auth.
  if (typeof window !== 'undefined' && !(window as unknown as { __alomFetchPatched?: boolean }).__alomFetchPatched) {
    (window as unknown as { __alomFetchPatched?: boolean }).__alomFetchPatched = true;
    const originalFetch = window.fetch.bind(window);
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.startsWith(API_BASE) || url.startsWith('/api/')) {
        const token = localStorage.getItem(STORAGE_KEY_ACCESS);
        const stationId = localStorage.getItem('alom_station_id') || '1';
        const headers = new Headers(init?.headers || (input instanceof Request ? input.headers : undefined));
        if (token && !headers.has('Authorization')) {
          headers.set('Authorization', `Bearer ${token}`);
        }
        if (!headers.has('X-Station-ID')) {
          headers.set('X-Station-ID', stationId);
        }
        return originalFetch(input, { ...init, headers });
      }
      return originalFetch(input, init);
    };
  }

  // ── Load tokens from localStorage on mount ──────────────────────────

  useEffect(() => {
    const accessToken = localStorage.getItem(STORAGE_KEY_ACCESS);
    const refreshToken = localStorage.getItem(STORAGE_KEY_REFRESH);

    if (accessToken && refreshToken) {
      setState(prev => ({
        ...prev,
        accessToken,
        refreshToken,
        loading: true,
      }));
      // Validate the token by fetching /api/auth/me
      fetch(`${API_BASE}/api/auth/me`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      })
        .then(res => {
          if (!res.ok) throw new Error('Token invalid');
          return res.json();
        })
        .then(user => {
          setState(prev => ({
            ...prev,
            authenticated: true,
            user,
            locked: user.is_locked,
            loading: false,
          }));
        })
        .catch(() => {
          // Token invalid, try refresh
          refreshAccessToken(refreshToken);
        });
    } else {
      // No tokens, check if auth is required
      checkAuthStatus();
    }

    return () => {
      if (refreshTimerRef.current) {
        clearInterval(refreshTimerRef.current);
      }
    };
  }, []);

  // ── Check auth status ───────────────────────────────────────────────

  const checkAuthStatus = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/auth/status`);
      const data = await res.json();
      setState(prev => ({
        ...prev,
        authRequired: true,  // Always required - no toggle
        authenticated: data.authenticated,
        user: data.user || null,
        locked: data.user?.is_locked || false,
        loading: false,
      }));
    } catch {
      setState(prev => ({ ...prev, loading: false }));
    }
  }, []);

  // ── Refresh access token ────────────────────────────────────────────

  const refreshAccessToken = useCallback(async (refreshToken: string) => {
    try {
      const res = await fetch(`${API_BASE}/api/auth/refresh`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${refreshToken}` },
      });
      if (!res.ok) throw new Error('Refresh failed');
      const data = await res.json();
      localStorage.setItem(STORAGE_KEY_ACCESS, data.access_token);
      localStorage.setItem(STORAGE_KEY_REFRESH, data.refresh_token);
      setState(prev => ({
        ...prev,
        authenticated: true,
        user: data.user,
        accessToken: data.access_token,
        refreshToken: data.refresh_token,
        locked: data.user.is_locked,
        loading: false,
      }));
      scheduleRefresh(data.access_token);
    } catch {
      // Refresh failed, clear everything
      localStorage.removeItem(STORAGE_KEY_ACCESS);
      localStorage.removeItem(STORAGE_KEY_REFRESH);
      setState(prev => ({
        ...prev,
        authenticated: false,
        user: null,
        accessToken: null,
        refreshToken: null,
        loading: false,
      }));
    }
  }, []);

  // ── Schedule token refresh (every 4 hours) ──────────────────────────

  const scheduleRefresh = useCallback((token: string) => {
    if (refreshTimerRef.current) {
      clearInterval(refreshTimerRef.current);
    }
    // Refresh every 4 hours (tokens last 8 hours by default)
    refreshTimerRef.current = setInterval(() => {
      const rt = localStorage.getItem(STORAGE_KEY_REFRESH);
      if (rt) {
        refreshAccessToken(rt);
      }
    }, 4 * 60 * 60 * 1000);
  }, [refreshAccessToken]);

  // ── Login ───────────────────────────────────────────────────────────

  const login = useCallback(async (username: string, password: string) => {
    const res = await fetch(`${API_BASE}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Login failed' }));
      throw new Error(err.detail || 'Login failed');
    }

    const data = await res.json();
    localStorage.setItem(STORAGE_KEY_ACCESS, data.access_token);
    localStorage.setItem(STORAGE_KEY_REFRESH, data.refresh_token);
    window.dispatchEvent(new Event('alom-auth-changed'));

    setState(prev => ({
      ...prev,
      authenticated: true,
      user: data.user,
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
      locked: false,
      authRequired: true,
    }));

    scheduleRefresh(data.access_token);
  }, [scheduleRefresh]);

  // ── Logout ──────────────────────────────────────────────────────────

  const logout = useCallback(() => {
    localStorage.removeItem(STORAGE_KEY_ACCESS);
    localStorage.removeItem(STORAGE_KEY_REFRESH);
    window.dispatchEvent(new Event('alom-auth-changed'));
    if (refreshTimerRef.current) {
      clearInterval(refreshTimerRef.current);
    }
    setState(prev => ({
      ...prev,
      authenticated: false,
      user: null,
      accessToken: null,
      refreshToken: null,
      locked: false,
    }));
  }, []);

  // ── Lock ────────────────────────────────────────────────────────────

  const lock = useCallback(async () => {
    if (!state.accessToken) return;
    try {
      await fetch(`${API_BASE}/api/auth/lock`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${state.accessToken}` },
      });
      setState(prev => ({ ...prev, locked: true }));
    } catch (err) {
      console.error('Failed to lock UI:', err);
    }
  }, [state.accessToken]);

  // ── Unlock ──────────────────────────────────────────────────────────

  const unlock = useCallback(async (password?: string, pin?: string) => {
    if (!state.accessToken) return;
    const res = await fetch(`${API_BASE}/api/auth/unlock`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${state.accessToken}`,
      },
      body: JSON.stringify({ password, pin }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Unlock failed' }));
      throw new Error(err.detail || 'Unlock failed');
    }

    setState(prev => ({ ...prev, locked: false }));
  }, [state.accessToken]);

  // ── hasPermission ───────────────────────────────────────────────────

  const hasPermission = useCallback((permission: string): boolean => {
    if (!state.user) return false;
    if (state.user.full_access) return true;

    const field = PERMISSION_MAP[permission];
    if (!field) return false;

    return Boolean(state.user[field]);
  }, [state.user]);

  // ── refreshAuth ─────────────────────────────────────────────────────

  const refreshAuth = useCallback(async () => {
    const rt = localStorage.getItem(STORAGE_KEY_REFRESH);
    if (rt) {
      await refreshAccessToken(rt);
    } else {
      await checkAuthStatus();
    }
  }, [refreshAccessToken, checkAuthStatus]);

  return (
    <AuthContext.Provider
      value={{
        ...state,
        login,
        logout,
        lock,
        unlock,
        hasPermission,
        refreshAuth,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// ─── Hook ──────────────────────────────────────────────────────────────

export function useAuth(): AuthContextType {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
