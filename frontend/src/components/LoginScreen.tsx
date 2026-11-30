'use client';

import React, { useState, useRef, useEffect } from 'react';
import { useAuth } from '../lib/AuthContext';
import { useI18n } from '../lib/I18nContext';

/**
 * Login Screen component.
 *
 * Shows a centered login form when authentication is required
 * and the user is not authenticated.
 */
export function LoginScreen({ forceShow = false }: { forceShow?: boolean }) {
  const { login, authRequired, authenticated, loading } = useAuth();
  const { dict } = useI18n();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const usernameRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!authenticated && usernameRef.current) {
      usernameRef.current.focus();
    }
  }, [authenticated]);

  // Don't show if already authenticated
  if (authenticated) return null;

  // While loading, show black screen to prevent flash
  if (loading) {
    return <div className="fixed inset-0 z-[9999] bg-black" />;
  }

  // Don't show if auth is not required and not forced
  if (!authRequired && !forceShow) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setIsLoading(true);

    try {
      await login(username, password);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-studio-bg">
      <div className="bg-studio-surface border border-studio-border rounded-2xl shadow-2xl p-8 w-full max-w-sm">
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="w-20 h-20 mx-auto mb-4 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-[0_0_30px_rgba(6,182,212,0.3)]">
            <svg className="w-10 h-10 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 19V6l12-3v13M9 19c0 1.105-1.343 2-3 2s-3-.895-3-2 1.343-2 3-2 3 .895 3 2zm12-3c0 1.105-1.343 2-3 2s-3-.895-3-2 1.343-2 3-2 3 .895 3 2zM9 10l12-3" />
            </svg>
          </div>
          <h1 className="text-2xl font-black text-studio-text tracking-wider">
            CLOUD <span className="text-studio-accent">RADIO ALOM</span>
          </h1>
          <p className="text-studio-text-dim text-sm mt-2">
            Radio Automation Software
          </p>
        </div>

        {/* Login Form */}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm text-studio-text-dim mb-1" htmlFor="username">
              {dict.auth.username}
            </label>
            <input
              ref={usernameRef}
              id="username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full px-4 py-3 rounded-xl bg-studio-surface-2 border border-studio-border text-studio-text placeholder-studio-text-dim focus:outline-none focus:ring-2 focus:ring-cyan-500 focus:border-transparent transition-all"
              placeholder={dict.auth.enterUsername}
              autoComplete="username"
              disabled={isLoading}
            />
          </div>

          <div>
            <label className="block text-sm text-studio-text-dim mb-1" htmlFor="password">
              {dict.auth.password}
            </label>
            <input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-4 py-3 rounded-xl bg-studio-surface-2 border border-studio-border text-studio-text placeholder-studio-text-dim focus:outline-none focus:ring-2 focus:ring-cyan-500 focus:border-transparent transition-all"
              placeholder={dict.auth.enterPassword}
              autoComplete="current-password"
              disabled={isLoading}
            />
          </div>

          {error && (
            <div className="text-red-600 dark:text-red-400 text-sm text-center bg-studio-danger/10 rounded-lg px-3 py-2">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={isLoading || !username || !password}
            className="w-full py-3 rounded-xl bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 disabled:from-studio-surface-2 disabled:to-studio-surface-2 disabled:text-studio-text-dim text-white font-bold transition-all shadow-lg disabled:shadow-none"
          >
            {isLoading ? (
              <span className="flex items-center justify-center gap-2">
                <svg className="animate-spin h-5 w-5" viewBox="0 0 24 24">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                </svg>
                {dict.auth.signingIn}
              </span>
            ) : (
              dict.auth.signIn
            )}
          </button>
        </form>

        <p className="text-center text-studio-text-dim text-xs mt-6">
          Default: admin / admin
        </p>
      </div>
    </div>
  );
}
