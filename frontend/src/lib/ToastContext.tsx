'use client';

import React, { createContext, useContext, useState, useCallback } from 'react';

export type ToastType = 'info' | 'success' | 'warning' | 'error';

export interface ToastOptions {
  type?: ToastType;
  title?: string;
  message: string;
  durationMs?: number;
}

interface ToastItem extends ToastOptions {
  id: number;
  type: ToastType;
}

interface ToastContextType {
  toast: (opts: ToastOptions | string) => void;
}

const ToastContext = createContext<ToastContextType | undefined>(undefined);

let nextToastId = 1;

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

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
    <ToastContext.Provider value={{ toast }}>
      {children}
      <div
        data-testid="toast-container"
        className="fixed bottom-4 right-4 z-[10000] flex flex-col gap-2 max-w-md pointer-events-none"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role="alert"
            className={`pointer-events-auto flex items-start gap-2.5 px-3.5 py-2.5 rounded-lg border shadow-2xl text-xs ${borderClass(t.type)}`}
          >
            <span className={`w-1.5 self-stretch rounded-full shrink-0 ${accentBadgeClass(t.type)}`} />
            <div className="flex-1 whitespace-pre-line break-words text-studio-text">
              {t.title && <div className="font-bold mb-0.5 text-studio-text">{t.title}</div>}
              <div>{t.message}</div>
            </div>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              className="text-studio-text-dim hover:text-studio-text shrink-0 px-1"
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
    };
  }
  return ctx;
}
