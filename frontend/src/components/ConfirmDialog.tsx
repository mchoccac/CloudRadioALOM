'use client';

import { useState, useCallback } from 'react';
import { useI18n } from '../lib/I18nContext';

interface ConfirmDialogOptions {
  title?: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: 'danger' | 'default';
}

interface ConfirmDialogState extends ConfirmDialogOptions {
  resolve: (value: boolean) => void;
}

/**
 * A non-blocking confirm dialog that doesn't freeze JavaScript execution.
 * Use via the useConfirmDialog() hook.
 */
export function useConfirmDialog() {
  const { dict } = useI18n();
  const [dialog, setDialog] = useState<ConfirmDialogState | null>(null);

  const confirm = useCallback((options: ConfirmDialogOptions): Promise<boolean> => {
    return new Promise<boolean>((resolve) => {
      setDialog({ ...options, resolve });
    });
  }, []);

  const handleConfirm = useCallback(() => {
    dialog?.resolve(true);
    setDialog(null);
  }, [dialog]);

  const handleCancel = useCallback(() => {
    dialog?.resolve(false);
    setDialog(null);
  }, [dialog]);

  const DialogComponent = dialog ? (
    <div className="fixed inset-0 z-[10020] flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={handleCancel}
      />
      {/* Modal */}
      <div className="relative bg-studio-surface text-studio-text border border-studio-border rounded-xl shadow-2xl p-6 max-w-sm w-full mx-4 animate-in fade-in zoom-in-95 duration-150">
        {dialog.title && (
          <h3 className="text-sm font-semibold text-studio-text mb-2">{dialog.title}</h3>
        )}
        <p className="text-sm text-studio-text-dim mb-6">{dialog.message}</p>
        <div className="flex justify-end gap-2">
          <button
            onClick={handleCancel}
            className="px-4 py-2 text-xs font-medium rounded-lg bg-studio-surface-2 text-studio-text border border-studio-border hover:bg-studio-surface-3 transition-colors"
          >
            {dialog.cancelLabel || dict.common.cancel}
          </button>
          <button
            onClick={handleConfirm}
            className={`px-4 py-2 text-xs font-medium rounded-lg text-white transition-colors ${
              dialog.variant === 'danger'
                ? 'bg-red-600 hover:bg-red-700'
                : 'bg-studio-accent hover:bg-studio-accent-hover'
            }`}
          >
            {dialog.confirmLabel || dict.common.ok}
          </button>
        </div>
      </div>
    </div>
  ) : null;

  return { confirm, DialogComponent };
}
