import { useState } from 'react';
import { AlertTriangle, Trash2 } from 'lucide-react';

interface Props {
  onClose: () => void;
}

export function TroubleshootingPanel({ onClose }: Props) {
  const [cleared, setCleared] = useState(false);

  const handleClearLocalStorage = () => {
    localStorage.clear();
    setCleared(true);
    setTimeout(() => {
      // Reload the page to ensure all state is reset cleanly
      window.location.reload();
    }, 1000);
  };

  return (
    <div className="space-y-6">
      <div className="bg-studio-surface border border-studio-border rounded-lg p-5">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-red-500/10 rounded-md border border-red-500/20">
            <AlertTriangle className="w-5 h-5 text-red-400" />
          </div>
          <div>
            <h3 className="font-semibold text-white">Troubleshooting</h3>
            <p className="text-xs text-studio-text-dim">Resolve caching and sync issues</p>
          </div>
        </div>

        <div className="space-y-4">
          <div className="flex flex-col gap-4 p-4 bg-[#0B0D11] border border-studio-border rounded-lg">
            <div className="flex flex-col gap-2">
              <h4 className="text-sm font-medium text-white">Clear Browser Cache (LocalStorage)</h4>
              <p className="text-xs text-studio-text-dim leading-relaxed">
                If the interface is showing outdated information, stuck elements, or you recently reset the Docker database, the browser's local cache might be out of sync with the server.
                <br /><br />
                Clicking the button below will clear all locally saved preferences and cache for this app, and automatically reload the page.
              </p>
            </div>

            <button
              onClick={handleClearLocalStorage}
              disabled={cleared}
              className="flex items-center justify-center gap-2 w-full py-3 px-4 rounded-lg bg-red-500/10 text-red-400 border border-red-500/20 hover:bg-red-500/20 transition-colors font-medium text-sm disabled:opacity-50"
            >
              <Trash2 className="w-4 h-4" />
              {cleared ? 'Cache Cleared! Reloading...' : 'Clear LocalStorage & Reload'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
