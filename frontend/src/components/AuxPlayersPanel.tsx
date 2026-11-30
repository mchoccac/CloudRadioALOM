'use client';

import { useEffect, useState, useCallback } from 'react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface AuxDeckState {
  slot: number;
  filename: string | null;
  volume: number;
  playing: boolean;
}

export function AuxPlayersPanel() {
  const [decks, setDecks] = useState<{ aux1: AuxDeckState; aux2: AuxDeckState }>({
    aux1: { slot: 1, filename: null, volume: 0.8, playing: false },
    aux2: { slot: 2, filename: null, volume: 0.8, playing: false },
  });
  const [inputs, setInputs] = useState<{ 1: string; 2: string }>({ 1: '', 2: '' });

  const refresh = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/aux/status`);
      if (res.ok) {
        const data = await res.json();
        setDecks(data);
      }
    } catch {}
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const handlePlay = async (slot: 1 | 2) => {
    const fn = inputs[slot].trim();
    if (!fn) return;
    await fetch(`${API_BASE}/api/aux/${slot}/play`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename: fn, volume: decks[slot === 1 ? 'aux1' : 'aux2'].volume }),
    });
    refresh();
  };

  const handleStop = async (slot: 1 | 2) => {
    await fetch(`${API_BASE}/api/aux/${slot}/stop`, { method: 'POST' });
    refresh();
  };

  const handleVolume = async (slot: 1 | 2, vol: number) => {
    setDecks((prev) => ({
      ...prev,
      [slot === 1 ? 'aux1' : 'aux2']: { ...prev[slot === 1 ? 'aux1' : 'aux2'], volume: vol },
    }));
    await fetch(`${API_BASE}/api/aux/${slot}/volume`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ volume: vol }),
    });
  };

  return (
    <div data-testid="aux-players-panel" className="panel h-full flex flex-col p-3 gap-3 overflow-y-auto">
      {([1, 2] as const).map((slot) => {
        const deck = decks[slot === 1 ? 'aux1' : 'aux2'];
        return (
          <div key={slot} className="rounded-lg border border-studio-border bg-studio-surface-2/40 p-3 flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-studio-text">AUX {slot}</span>
              <span className={`text-[10px] px-1.5 py-0.5 rounded font-mono ${deck.playing ? 'bg-emerald-500/20 text-emerald-400' : 'bg-studio-surface-2 text-studio-text-dim'}`}>
                {deck.playing ? 'PLAYING' : 'IDLE'}
              </span>
            </div>
            <input
              type="text"
              value={inputs[slot]}
              onChange={(e) => setInputs((p) => ({ ...p, [slot]: e.target.value }))}
              placeholder="Audio filename..."
              className="w-full px-2 py-1 text-xs rounded bg-studio-bg border border-studio-border text-studio-text"
            />
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => handlePlay(slot)}
                className="px-2.5 py-1 text-xs rounded bg-studio-accent text-white hover:opacity-90"
              >
                ▶ Play
              </button>
              <button
                type="button"
                onClick={() => handleStop(slot)}
                className="px-2.5 py-1 text-xs rounded bg-studio-surface-2 text-studio-text hover:bg-red-500/20"
              >
                ⏹ Stop
              </button>
              <input
                type="range"
                min="0"
                max="1.5"
                step="0.05"
                value={deck.volume}
                onChange={(e) => handleVolume(slot, parseFloat(e.target.value))}
                className="flex-1 h-1 accent-studio-accent"
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
