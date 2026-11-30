'use client';

import React, { useState, useRef, useEffect } from 'react';
import { useAuth } from '../lib/AuthContext';
import { useI18n } from '../lib/I18nContext';

/**
 * Lock Screen overlay component.
 *
 * Shows a full-screen overlay when the user locks the UI.
 * Supports unlocking via PIN (quick) or password.
 */
export function LockScreen() {
  const { locked, user, unlock, logout } = useAuth();
  const { dict } = useI18n();
  const [pin, setPin] = useState('');
  const [password, setPassword] = useState('');
  const [mode, setMode] = useState<'pin' | 'password'>('pin');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [attempts, setAttempts] = useState(() => {
    if (typeof window !== 'undefined') return parseInt(localStorage.getItem('radio_lock_attempts') || '0', 10);
    return 0;
  });
  const [lockoutUntil, setLockoutUntil] = useState<number | null>(() => {
    if (typeof window !== 'undefined') {
      const val = localStorage.getItem('radio_lockout_until');
      return val ? parseInt(val, 10) : null;
    }
    return null;
  });
  const [lockoutLevel, setLockoutLevel] = useState(() => {
    if (typeof window !== 'undefined') return parseInt(localStorage.getItem('radio_lockout_level') || '0', 10);
    return 0;
  });
  const [countdown, setCountdown] = useState(0);

  // Sync to localStorage
  useEffect(() => {
    localStorage.setItem('radio_lock_attempts', attempts.toString());
    localStorage.setItem('radio_lockout_level', lockoutLevel.toString());
    if (lockoutUntil) {
      localStorage.setItem('radio_lockout_until', lockoutUntil.toString());
    } else {
      localStorage.removeItem('radio_lockout_until');
    }
  }, [attempts, lockoutLevel, lockoutUntil]);
  const inputRef = useRef<HTMLInputElement>(null);
  
  const isLockedOut = lockoutUntil !== null && lockoutUntil > Date.now();

  // Focus input when lock screen appears
  useEffect(() => {
    if (locked && inputRef.current) {
      inputRef.current.focus();
    }
  }, [locked, mode]);

  // Reset state when lock screen opens
  useEffect(() => {
    if (locked) {
      setPin('');
      setPassword('');
      setError('');
      setMode('pin');
    }
  }, [locked]);

  // Handle countdown
  useEffect(() => {
    if (lockoutUntil) {
      const interval = setInterval(() => {
        const remaining = Math.ceil((lockoutUntil - Date.now()) / 1000);
        if (remaining <= 0) {
          setLockoutUntil(null);
          setCountdown(0);
          setPin('');
        } else {
          setCountdown(remaining);
        }
      }, 1000);
      return () => clearInterval(interval);
    }
  }, [lockoutUntil]);


  const handleSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (isLockedOut) return;
    
    setError('');
    setLoading(true);

    try {
      if (mode === 'pin') {
        await unlock(undefined, pin);
      } else {
        await unlock(password, undefined);
      }
      setPin('');
      setPassword('');
    } catch (err: unknown) {
      setPin('');
      setPassword('');
      setError(err instanceof Error ? err.message : 'Invalid credentials');
      
      const newAttempts = attempts + 1;
      if (newAttempts >= 6) {
        const nextLevel = lockoutLevel + 1;
        const waitSeconds = nextLevel === 1 ? 30 : 60;
        setLockoutUntil(Date.now() + waitSeconds * 1000);
        setLockoutLevel(nextLevel);
        setAttempts(0);
      } else {
        setAttempts(newAttempts);
      }
    } finally {
      setLoading(false);
    }
  };

  // Auto-submit when PIN reaches 4 digits
  useEffect(() => {
    if (locked && mode === 'pin' && pin.length === 4 && !loading && !isLockedOut) {
      handleSubmit();
    }
  }, [pin, mode, loading, isLockedOut, locked]);

  const handleKeypadPress = (digit: string) => {
    if (mode !== 'pin' || isLockedOut || loading) return;
    if (pin.length < 4) {
      const newPin = pin + digit;
      setPin(newPin);
    }
  };

  const handleKeypadBackspace = () => {
    setPin(prev => prev.slice(0, -1));
  };

  const handleKeypadClear = () => {
    setPin('');
  };

  if (!locked || !user) {
    return null;
  }

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/80 backdrop-blur-sm">
      <div className="bg-studio-surface border border-studio-border rounded-2xl shadow-2xl p-8 w-full max-w-sm">
        {/* Header */}
        <div className="text-center mb-6">
          <div className="w-16 h-16 mx-auto mb-3 rounded-full bg-gradient-to-br from-blue-500 to-purple-600 flex items-center justify-center">
            <svg className="w-8 h-8 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" />
            </svg>
          </div>
          <h2 className="text-xl font-bold text-studio-text">{dict.auth.screenLocked}</h2>
          <p className="text-studio-text-dim text-sm mt-1">
            {user.username}
          </p>
        </div>

        {/* PIN Mode */}
        {mode === 'pin' && (
          <form onSubmit={handleSubmit}>
            {/* PIN Dots (Dynamic length) */}
            <div className="flex justify-center gap-3 mb-6 min-h-[16px]">
              {Array.from({ length: Math.max(4, pin.length) }).map((_, i) => (
                <div
                  key={i}
                  className={`w-4 h-4 rounded-full border-2 transition-all ${
                    pin.length > i
                      ? 'bg-blue-500 border-blue-500'
                      : 'border-studio-border'
                  }`}
                />
              ))}
            </div>

            {/* Keypad */}
            <div className="grid grid-cols-3 gap-3 mb-4">
              {['1', '2', '3', '4', '5', '6', '7', '8', '9'].map(digit => (
                <button
                  key={digit}
                  type="button"
                  disabled={isLockedOut || loading}
                  onClick={() => handleKeypadPress(digit)}
                  className="h-14 rounded-xl bg-studio-surface-2 hover:bg-studio-border disabled:opacity-50 text-studio-text text-xl font-bold transition-colors active:scale-95"
                >
                  {digit}
                </button>
              ))}
              <button
                type="button"
                disabled={isLockedOut || loading}
                onClick={handleKeypadClear}
                className="h-14 rounded-xl bg-studio-surface-2 hover:bg-studio-border disabled:opacity-50 text-studio-text-dim text-sm transition-colors"
              >
                {dict.auth.clear}
              </button>
              <button
                type="button"
                disabled={isLockedOut || loading}
                onClick={() => handleKeypadPress('0')}
                className="h-14 rounded-xl bg-studio-surface-2 hover:bg-studio-border disabled:opacity-50 text-studio-text text-xl font-bold transition-colors active:scale-95"
              >
                0
              </button>
              <button
                type="button"
                disabled={isLockedOut || loading}
                onClick={handleKeypadBackspace}
                className="h-14 rounded-xl bg-studio-surface-2 hover:bg-studio-border disabled:opacity-50 text-studio-text-dim transition-colors flex items-center justify-center"
              >
                <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2M3 12l6.414 6.414a2 2 0 001.414.586H19a2 2 0 002-2V7a2 2 0 00-2-2h-8.172a2 2 0 00-1.414.586L3 12z" />
                </svg>
              </button>
            </div>

            <button
              type="submit"
              disabled={loading || pin.length === 0}
              className="w-full py-3 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:bg-studio-surface-2 disabled:text-studio-text-dim text-white font-semibold transition-colors mb-4 focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              {loading ? dict.auth.unlocking : dict.auth.unlock}
            </button>

            {/* Switch to password */}
            <button
              type="button"
              onClick={() => { setMode('password'); setPassword(''); setError(''); }}
              className="w-full text-sm text-blue-600 dark:text-blue-400 hover:text-blue-700 dark:hover:text-blue-300 transition-colors mb-4 focus:outline-none"
            >
              {dict.auth.usePasswordInstead}
            </button>

            {/* Hidden input to capture keyboard events if they type on physical keyboard */}
            <input
              ref={inputRef}
              type="password"
              value={pin}
              onChange={(e) => {
                const val = e.target.value.replace(/[^0-9]/g, '');
                setPin(val);
              }}
              className="opacity-0 absolute -z-10"
              autoFocus
            />
          </form>
        )}

        {/* Password Mode */}
        {mode === 'password' && (
          <form onSubmit={handleSubmit}>
            <input
              ref={inputRef}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={dict.auth.enterPassword}
              className="w-full px-4 py-3 rounded-xl bg-studio-surface-2 border border-studio-border text-studio-text placeholder-studio-text-dim focus:outline-none focus:ring-2 focus:ring-blue-500 mb-4"
              autoFocus
            />

            <button
              type="submit"
              disabled={loading || !password}
              className="w-full py-3 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:bg-studio-surface-2 disabled:text-studio-text-dim text-white font-semibold transition-colors mb-4"
            >
              {loading ? dict.auth.unlocking : dict.auth.unlock}
            </button>

            <button
              type="button"
              onClick={() => { setMode('pin'); setPin(''); setError(''); }}
              className="w-full text-sm text-blue-600 dark:text-blue-400 hover:text-blue-700 dark:hover:text-blue-300 transition-colors mb-4"
            >
              {dict.auth.usePinInstead}
            </button>
          </form>
        )}

        {/* Error / Lockout Messages */}
        {isLockedOut ? (
          <div className="bg-red-500/10 border border-red-500/50 text-studio-danger text-sm p-3 rounded-lg mb-4 text-center font-bold">
            {dict.auth.tooManyAttempts.replace('{seconds}', String(countdown))}
          </div>
        ) : error ? (
          <div className="bg-red-500/10 border border-red-500/50 text-studio-danger text-sm p-3 rounded-lg mb-4 text-center">
            {error}
          </div>
        ) : null}

        {/* Logout */}
        <div className="text-center">
          <button
            onClick={logout}
            className="text-sm text-studio-text-dim hover:text-studio-text transition-colors"
          >
            {dict.auth.logOut}
          </button>
        </div>
      </div>
    </div>
  );
}
