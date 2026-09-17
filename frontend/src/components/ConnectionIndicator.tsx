'use client';

interface Props {
  connected: boolean;
}

export function ConnectionIndicator({ connected }: Props) {
  return (
    <div className="flex items-center gap-2">
      <div
        className={`w-2 h-2 rounded-full ${
          connected ? 'bg-studio-accent animate-pulse' : 'bg-studio-danger'
        }`}
      />
      <span className="text-xs text-studio-text-dim font-mono">
        {connected ? 'CONNECTED' : 'DISCONNECTED'}
      </span>
    </div>
  );
}
