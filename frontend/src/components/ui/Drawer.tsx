'use client';

import { useEffect, useCallback } from 'react';
import { useI18n } from '../../lib/I18nContext';

interface DrawerProps {
  /** Whether the drawer is open */
  open: boolean;
  /** Called when the drawer should close */
  onClose: () => void;
  /** Drawer title */
  title: string;
  /** Drawer content */
  children: React.ReactNode;
  /** Optional width (default: 480px) */
  width?: number;
}

/**
 * A drawer panel that slides in from the right side.
 * Features: overlay backdrop, close on Escape, close on overlay click,
 * slide-in animation, studio dark theme.
 */
export function Drawer({
  open,
  onClose,
  title,
  children,
  width = 480,
}: DrawerProps) {
  const { dict } = useI18n();
  const handleKeyDown = useCallback(
    (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    },
    [onClose]
  );

  useEffect(() => {
    if (open) {
      document.addEventListener('keydown', handleKeyDown);
      // Prevent body scroll while drawer is open
      document.body.style.overflow = 'hidden';
    }
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = '';
    };
  }, [open, handleKeyDown]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[9999] flex">
      {/* Overlay */}
      <div
        className="absolute inset-0 bg-black/50 animate-fade-in"
        onClick={onClose}
      />

      {/* Drawer Panel */}
      <div
        className="absolute right-0 top-0 bottom-0 bg-studio-surface border-l border-studio-border
                   shadow-2xl animate-slide-up flex flex-col"
        style={{ width: `${width}px`, maxWidth: '90vw' }}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-studio-border shrink-0">
          <h2 className="text-sm font-bold text-studio-text">{title}</h2>
          <button
            onClick={onClose}
            className="text-studio-text-dim hover:text-studio-text text-lg leading-none p-1 transition-colors"
            title={dict.common.close}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto">
          {children}
        </div>
      </div>
    </div>
  );
}
