'use client';

import { useI18n } from '../lib/I18nContext';

interface Props {
  connected: boolean;
}

export function ConnectionIndicator({ connected }: Props) {
  const { dict } = useI18n();
  return (
    <div className="flex items-center gap-2">
      <div
        className={`w-2 h-2 rounded-full ${
          connected ? 'bg-studio-accent animate-pulse' : 'bg-studio-danger'
        }`}
      />
      <span className="text-xs text-studio-text-dim font-mono">
        {connected ? dict.header.connected : dict.header.disconnected}
      </span>
    </div>
  );
}
