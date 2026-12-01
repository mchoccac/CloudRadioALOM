'use client';

import React, { createContext, useContext, useState, useCallback, useRef, useEffect } from 'react';

export type ToastType = 'info' | 'success' | 'warning' | 'error';

export interface ToastOptions {
  type?: ToastType;
  title?: string;
  message: string;
  durationMs?: number;
}

export interface ConfirmOptions {
  title?: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: 'danger' | 'default';
}

interface ToastItem extends ToastOptions {
  id: number;
  type: ToastType;
}

interface PendingConfirm extends ConfirmOptions {
  resolve: (value: boolean) => void;
}

interface ToastContextType {
  toast: (opts: ToastOptions | string) => void;
  confirm: (opts: ConfirmOptions) => Promise<boolean>;
}

const ToastContext = createContext<ToastContextType | undefined>(undefined);

let nextToastId = 1;

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(null);
  const confirmQueueRef = useRef<PendingConfirm[]>([]);

  const dismiss = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const confirm = useCallback((opts: ConfirmOptions): Promise<boolean> => {
    return new Promise((resolve) => {
      const item: PendingConfirm = { ...opts, resolve };
      setPendingConfirm((current) => {
        if (!current) return item;
        confirmQueueRef.current.push(item);
        return current;
      });
    });
  }, []);

  const resolveConfirm = useCallback((value: boolean) => {
    setPendingConfirm((current) => {
      if (current) {
        current.resolve(value);
      }
      const next = confirmQueueRef.current.shift() || null;
      return next;
    });
  }, []);

  useEffect(() => {
    if (!pendingConfirm) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        e.preventDefault();
        resolveConfirm(false);
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [pendingConfirm, resolveConfirm]);

  const toast = useCallback((opts: ToastOptions | string) => {
    const normalized: ToastOptions = typeof opts === 'string' ? { message: opts, type: 'info' } : opts;
    const id = nextToastId++;
    const type: ToastType = normalized.type || 'info';
    const duration = normalized.durationMs ?? (normalized.message.includes('\n') ? 8000 : 5000);

    setToasts((prev) => [...prev.slice(-4), { ...normalized, id, type }]);

    if (duration > 0) {
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, duration);
    }
  }, []);

  const borderClass = (type: ToastType) => {
    switch (type) {
      case 'success':
        return 'border-emerald-500/60 bg-studio-surface text-studio-text';
      case 'warning':
        return 'border-amber-500/60 bg-studio-surface text-studio-text';
      case 'error':
        return 'border-red-500/60 bg-studio-surface text-studio-text';
      default:
        return 'border-studio-accent/50 bg-studio-surface text-studio-text';
    }
  };

  const accentBadgeClass = (type: ToastType) => {
    switch (type) {
      case 'success':
        return 'bg-emerald-500';
      case 'warning':
        return 'bg-amber-500';
      case 'error':
        return 'bg-red-500';
      default:
        return 'bg-studio-accent';
    }
  };

  return (
    <ToastContext.Provider value={{ toast, confirm }}>
      {children}
      {pendingConfirm && (
        <div
          data-testid="confirm-dialog"
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-[10020] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
          onClick={() => resolveConfirm(false)}
        >
          <div
            className="w-full max-w-sm rounded-xl border border-studio-border bg-studio-surface text-studio-text shadow-2xl p-5 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            {pendingConfirm.title && (
              <h3 className="text-sm font-bold text-studio-text">{pendingConfirm.title}</h3>
            )}
            <p className="text-xs text-studio-text-dim whitespace-pre-line leading-relaxed">
              {pendingConfirm.message}
            </p>
            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                data-testid="confirm-dialog-cancel"
                onClick={() => resolveConfirm(false)}
                className="px-3 py-1.5 rounded-lg border border-studio-border bg-studio-surface-2 hover:bg-studio-surface-3 text-xs font-medium text-studio-text transition-colors"
              >
                {pendingConfirm.cancelLabel || 'Cancel'}
              </button>
              <button
                type="button"
                data-testid="confirm-dialog-confirm"
                onClick={() => resolveConfirm(true)}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-colors ${
                  pendingConfirm.variant === 'danger'
                    ? 'bg-red-600 hover:bg-red-700 text-white border border-red-700/40'
                    : 'bg-studio-accent hover:bg-studio-accent-hover text-white'
                }`}
              >
                {pendingConfirm.confirmLabel || 'Confirm'}
              </button>
            </div>
          </div>
        </div>
      )}
      <div
        data-testid="toast-container"
        className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 z-[10010] flex flex-col items-center gap-2.5 min-w-[320px] max-w-lg pointer-events-none"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role="alert"
            className={`pointer-events-auto flex items-center gap-3 px-4 py-3 rounded-lg border shadow-2xl text-sm ${borderClass(t.type)}`}
          >
            <span className={`w-1.5 self-stretch rounded-full shrink-0 ${accentBadgeClass(t.type)}`} />
            <div className="flex-1 whitespace-pre-line break-words text-studio-text leading-snug">
              {t.title && <div className="font-semibold mb-0.5 text-studio-text">{t.title}</div>}
              <div className="font-medium">{t.message}</div>
            </div>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              className="text-studio-text-dim hover:text-studio-text shrink-0 px-1.5 py-0.5 text-sm leading-none"
              aria-label="Close notification"
            >
              ✕
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    return {
      toast: (opts: ToastOptions | string) => {
        const msg = typeof opts === 'string' ? opts : opts.message;
        console.warn('[Toast]', msg);
      },
      confirm: async (_opts: ConfirmOptions) => false,
    };
  }
  return ctx;
}
