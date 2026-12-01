'use client';

import { useEffect, useState, useCallback, useRef } from 'react';
import { Folder, Music, X, Play, Square } from 'lucide-react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface AuxDeckState {
  slot: number;
  filename: string | null;
  volume: number;
  playing: boolean;
}

interface BrowseItem {
  type: 'dir' | 'file';
  name: string;
  path: string;
}

export function AuxPlayersPanel() {
  const [decks, setDecks] = useState<{ aux1: AuxDeckState; aux2: AuxDeckState }>({
    aux1: { slot: 1, filename: null, volume: 0.8, playing: false },
    aux2: { slot: 2, filename: null, volume: 0.8, playing: false },
  });
  const [inputs, setInputs] = useState<{ 1: string; 2: string }>({ 1: '', 2: '' });
  const [suggestions, setSuggestions] = useState<{ 1: BrowseItem[]; 2: BrowseItem[] }>({ 1: [], 2: [] });
  const [openSlot, setOpenSlot] = useState<1 | 2 | null>(null);
  const [activeIdx, setActiveIdx] = useState<number>(-1);
  const debounceRef = useRef<{ 1?: ReturnType<typeof setTimeout>; 2?: ReturnType<typeof setTimeout> }>({});
  const abortRef = useRef<{ 1?: AbortController; 2?: AbortController }>({});

  const fetchSuggestions = useCallback(async (slot: 1 | 2, query: string) => {
    abortRef.current[slot]?.abort();
    const controller = new AbortController();
    abortRef.current[slot] = controller;
    try {
      const res = await fetch(
        `${API_BASE}/api/aux/browse?q=${encodeURIComponent(query)}&limit=30`,
        { signal: controller.signal }
      );
      if (res.ok) {
        const data = await res.json();
        setSuggestions((prev) => ({ ...prev, [slot]: data.items || [] }));
        setActiveIdx(-1);
      }
    } catch {
      // Ignore AbortError or transient network errors while typing
    }
  }, []);

  const scheduleFetch = useCallback(
    (slot: 1 | 2, query: string, immediate = false) => {
      if (debounceRef.current[slot]) {
        clearTimeout(debounceRef.current[slot]);
      }
      if (immediate) {
        void fetchSuggestions(slot, query);
        return;
      }
      debounceRef.current[slot] = setTimeout(() => {
        void fetchSuggestions(slot, query);
      }, 150);
    },
    [fetchSuggestions]
  );

  const handleSelectSuggestion = (slot: 1 | 2, item: BrowseItem) => {
    setInputs((p) => ({ ...p, [slot]: item.path }));
    if (item.type === 'dir') {
      setOpenSlot(slot);
      scheduleFetch(slot, item.path, true);
    } else {
      setOpenSlot(null);
      setActiveIdx(-1);
    }
  };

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
      <p className="text-[11px] text-studio-text-dim px-1">
        Tip: Type <code className="px-1 py-0.5 rounded bg-studio-surface-2 text-studio-text font-mono">/</code> to browse folders or type a song/artist name to autocomplete.
      </p>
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
            <div className="relative">
              <div className="relative flex items-center">
                <input
                  type="text"
                  data-testid={`aux-${slot}-input`}
                  value={inputs[slot]}
                  onFocus={() => {
                    setOpenSlot(slot);
                    scheduleFetch(slot, inputs[slot], true);
                  }}
                  onBlur={() => {
                    setTimeout(() => {
                      setOpenSlot((cur) => (cur === slot ? null : cur));
                    }, 120);
                  }}
                  onChange={(e) => {
                    const val = e.target.value;
                    setInputs((p) => ({ ...p, [slot]: val }));
                    setOpenSlot(slot);
                    scheduleFetch(slot, val, val === '/' || val.endsWith('/'));
                  }}
                  onKeyDown={(e) => {
                    const list = suggestions[slot];
                    if (openSlot !== slot || list.length === 0) {
                      if (e.key === 'Enter') {
                        void handlePlay(slot);
                      }
                      return;
                    }
                    if (e.key === 'ArrowDown') {
                      e.preventDefault();
                      setActiveIdx((i) => (i + 1) % list.length);
                    } else if (e.key === 'ArrowUp') {
                      e.preventDefault();
                      setActiveIdx((i) => (i <= 0 ? list.length - 1 : i - 1));
                    } else if (e.key === 'Enter') {
                      e.preventDefault();
                      if (activeIdx >= 0 && activeIdx < list.length) {
                        handleSelectSuggestion(slot, list[activeIdx]);
                      } else {
                        setOpenSlot(null);
                      }
                    } else if (e.key === 'Escape') {
                      setOpenSlot(null);
                    }
                  }}
                  placeholder="Type / for folders or search track..."
                  className="w-full pl-2 pr-6 py-1 text-xs rounded bg-studio-bg border border-studio-border text-studio-text focus:outline-none focus:border-studio-accent"
                />
                {inputs[slot] && (
                  <button
                    type="button"
                    aria-label="Clear"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => {
                      if (deck.playing) {
                        void handleStop(slot);
                      }
                      setInputs((p) => ({ ...p, [slot]: '' }));
                      setSuggestions((p) => ({ ...p, [slot]: [] }));
                      setOpenSlot(null);
                      setActiveIdx(-1);
                    }}
                    className="absolute right-1.5 text-studio-text-dim hover:text-studio-text"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              {openSlot === slot && suggestions[slot].length > 0 && (
                <div
                  data-testid={`aux-${slot}-suggestions`}
                  className="absolute left-0 right-0 top-full mt-1 z-50 max-h-48 overflow-y-auto rounded-md border border-studio-border bg-studio-surface shadow-xl py-1"
                >
                  {suggestions[slot].map((item, idx) => (
                    <button
                      key={`${item.type}:${item.path}`}
                      type="button"
                      onMouseDown={(e) => {
                        e.preventDefault();
                        handleSelectSuggestion(slot, item);
                      }}
                      className={`w-full flex items-center gap-2 px-2.5 py-1.5 text-left text-xs transition-colors ${
                        idx === activeIdx
                          ? 'bg-studio-accent/20 text-studio-text'
                          : 'text-studio-text hover:bg-studio-surface-2'
                      }`}
                    >
                      {item.type === 'dir' ? (
                        <Folder className="w-3.5 h-3.5 shrink-0 text-amber-400" />
                      ) : (
                        <Music className="w-3.5 h-3.5 shrink-0 text-studio-accent" />
                      )}
                      <span className="truncate flex-1">{item.name}</span>
                      <span className="text-[10px] text-studio-text-dim font-mono truncate max-w-[110px]">
                        {item.path}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => handlePlay(slot)}
                className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded bg-studio-accent text-white hover:opacity-90"
              >
                <Play className="w-3 h-3" />
                <span>Play</span>
              </button>
              <button
                type="button"
                onClick={() => handleStop(slot)}
                className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded bg-studio-surface-2 text-studio-text hover:bg-red-500/20"
              >
                <Square className="w-3 h-3" />
                <span>Stop</span>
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
