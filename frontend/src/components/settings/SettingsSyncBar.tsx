'use client';

import React from 'react';
import { RotateCcw, Check, Loader2 } from 'lucide-react';
import { useI18n } from '@/lib/I18nContext';
import { useToast } from '@/lib/ToastContext';

interface SettingsSyncBarProps {
  saving?: boolean;
  saved?: boolean;
  onRestoreDefaults: () => Promise<void> | void;
  testId?: string;
}

/**
 * Shared footer/header bar for real-time auto-saving settings panels:
 * shows live sync status (Saving... / Saved automatically) and a
 * non-blocking confirmed Restore Defaults action.
 */
export function SettingsSyncBar({
  saving = false,
  saved = false,
  onRestoreDefaults,
  testId = 'restore-defaults-btn',
}: SettingsSyncBarProps) {
  const { dict } = useI18n();
  const { confirm } = useToast();

  const handleRestore = async () => {
    const ok = await confirm({
      title: dict.common.restoreDefaults,
      message: dict.common.restoreDefaultsConfirm,
      confirmLabel: dict.common.restoreDefaults,
      cancelLabel: dict.common.cancel,
      variant: 'danger',
    });
    if (ok) {
      await onRestoreDefaults();
    }
  };

  return (
    <div className="flex items-center justify-between pt-3 mt-3 border-t border-studio-border/60 text-xs">
      <div className="flex items-center gap-1.5 min-h-[20px]">
        {saving ? (
          <span className="flex items-center gap-1.5 text-studio-accent">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            {dict.common.autoSaving}
          </span>
        ) : saved ? (
          <span className="flex items-center gap-1.5 text-emerald-400">
            <Check className="w-3.5 h-3.5" />
            {dict.common.autoSaved}
          </span>
        ) : (
          <span className="text-studio-text-dim/60">{dict.common.autoSaved}</span>
        )}
      </div>

      <button
        type="button"
        data-testid={testId}
        onClick={handleRestore}
        className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-studio-surface-2 hover:bg-studio-surface-3 text-studio-text-dim hover:text-studio-text border border-studio-border transition-colors"
      >
        <RotateCcw className="w-3.5 h-3.5" />
        <span>{dict.common.restoreDefaults}</span>
      </button>
    </div>
  );
}
