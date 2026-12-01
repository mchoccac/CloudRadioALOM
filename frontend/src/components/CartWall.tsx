'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { motion } from 'framer-motion';
import { useI18n } from '../lib/I18nContext';
import { ConfirmDialog } from './ui/ConfirmDialog';
import { LayoutGrid } from 'lucide-react';

// ─── Types ──────────────────────────────────────────────────────────────

interface CartCell {
  id: string;
  name: string;
  filename: string;
  color: string;
  key: string;
}

interface CartWallConfig {
  id: string;
  name: string;
  rows: number;
  columns: number;
  cells: CartCell[];
  created_at: string;
  updated_at: string;
}

interface Props {
  onPlay: (filename: string) => void;
}

// ─── Helpers ────────────────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const DEFAULT_COLORS = [
  '#3b82f6', '#10b981', '#f59e0b', '#ef4444',
  '#8b5cf6', '#ec4899', '#14b8a6', '#f97316',
  '#6366f1', '#84cc16', '#06b6d4', '#d946ef',
  '#0ea5e9', '#22c55e', '#eab308', '#fb923c',
];

function generateId(): string {
  return Math.random().toString(36).substring(2, 10);
}

function createEmptyGrid(rows: number, cols: number): CartCell[] {
  const cells: CartCell[] = [];
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const idx = r * cols + c;
      cells.push({
        id: generateId(),
        name: '',
        filename: '',
        color: DEFAULT_COLORS[idx % DEFAULT_COLORS.length],
        key: '',
      });
    }
  }
  return cells;
}

// ─── Component ──────────────────────────────────────────────────────────

export function CartWall({ onPlay }: Props) {
  const { dict } = useI18n();
  const [configs, setConfigs] = useState<CartWallConfig[]>([]);
  const [config, setConfig] = useState<CartWallConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [loopMode, setLoopMode] = useState(false);
  const [editingCell, setEditingCell] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [confirmClearCellId, setConfirmClearCellId] = useState<string | null>(null);
  const [gridSize, setGridSize] = useState({ rows: 4, cols: 4 });
  const [showGridConfig, setShowGridConfig] = useState(false);
  const [dragOverId, setDragOverId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const pendingCellIdRef = useRef<string | null>(null);

  // ─── Load config from API ──────────────────────────────────────────

  const loadConfig = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/cartwall/configs`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const configs: CartWallConfig[] = await res.json();
      setConfigs(configs);
      if (configs.length > 0) {
        setConfig(configs[0]);
        setGridSize({ rows: configs[0].rows, cols: configs[0].columns });
      } else {
        // Create default config
        await createDefaultConfig();
      }
    } catch (err) {
      console.error('[CartWall] Failed to load config:', err);
      // Use local defaults if API fails
      setConfig(null);
    } finally {
      setLoading(false);
    }
  }, []);

  const createDefaultConfig = useCallback(async () => {
    const cells = createEmptyGrid(4, 4);
    try {
      const res = await fetch(`${API_BASE}/api/cartwall/configs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: 'Cart Wall',
          rows: 4,
          columns: 4,
          cells,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const newConfig: CartWallConfig = await res.json();
      setConfig(newConfig);
      setGridSize({ rows: newConfig.rows, cols: newConfig.columns });
    } catch (err) {
      console.error('[CartWall] Failed to create default config:', err);
    }
  }, []);

  useEffect(() => {
    loadConfig();
  }, [loadConfig]);

  // ─── Save cells to API ─────────────────────────────────────────────

  const saveCells = useCallback(async (cells: CartCell[]) => {
    if (!config) return;
    try {
      await fetch(`${API_BASE}/api/cartwall/configs/${config.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cells }),
      });
    } catch (err) {
      console.error('[CartWall] Failed to save:', err);
    }
  }, [config]);

  // ─── Play cell ─────────────────────────────────────────────────────

  const handlePlay = (cell: CartCell) => {
    if (!cell.filename) return;

    if (playingId === cell.id) {
      // Stop current cart
      onPlay('stopall');
      setPlayingId(null);
    } else {
      onPlay(cell.filename);
      setPlayingId(cell.id);
    }
  };

  // ─── Edit cell name ────────────────────────────────────────────────

  const handleStartEdit = (cell: CartCell) => {
    setEditingCell(cell.id);
    setEditName(cell.name);
  };

  const handleSaveName = () => {
    if (!config || !editingCell) return;
    const newCells = config.cells.map(c =>
      c.id === editingCell ? { ...c, name: editName } : c
    );
    setConfig({ ...config, cells: newCells });
    saveCells(newCells);
    setEditingCell(null);
  };

  // ─── Assign file to cell ───────────────────────────────────────────

  const handleAssignFile = (cellId: string, filename: string) => {
    if (!config) return;
    const newCells = config.cells.map(c =>
      c.id === cellId
        ? { ...c, filename, name: c.name || filename.split('/').pop()?.replace(/\.[^/.]+$/, '') || 'Audio' }
        : c
    );
    setConfig({ ...config, cells: newCells });
    saveCells(newCells);
  };

  // ─── Clear cell ────────────────────────────────────────────────────

  const handleClearCell = (cellId: string) => {
    if (!config) return;

    // Stop playback if this cell is currently playing
    if (playingId === cellId) {
      onPlay('stopall');
      setPlayingId(null);
    }

    const newCells = config.cells.map(c =>
      c.id === cellId ? { ...c, filename: '', name: '' } : c
    );
    setConfig({ ...config, cells: newCells });
    saveCells(newCells);
  };

  // ─── Change cell color ─────────────────────────────────────────────

  const handleColorChange = (cellId: string, color: string) => {
    if (!config) return;
    const newCells = config.cells.map(c =>
      c.id === cellId ? { ...c, color } : c
    );
    setConfig({ ...config, cells: newCells });
    saveCells(newCells);
  };

  // ─── Resize grid ───────────────────────────────────────────────────

  const handleResizeGrid = async (rows: number, cols: number) => {
    if (!config) return;
    const newCells = createEmptyGrid(rows, cols);
    // Preserve existing cells where possible
    for (let r = 0; r < Math.min(rows, config.rows); r++) {
      for (let c = 0; c < Math.min(cols, config.columns); c++) {
        const oldIdx = r * config.columns + c;
        const newIdx = r * cols + c;
        if (oldIdx < config.cells.length && newIdx < newCells.length) {
          newCells[newIdx] = { ...config.cells[oldIdx] };
        }
      }
    }
    setGridSize({ rows, cols });
    try {
      const res = await fetch(`${API_BASE}/api/cartwall/configs/${config.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rows, columns: cols, cells: newCells }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const updated: CartWallConfig = await res.json();
      setConfig(updated);
    } catch (err) {
      console.error('[CartWall] Failed to resize:', err);
    }
    setShowGridConfig(false);
  };

  // ─── Drag & Drop handlers ──────────────────────────────────────────

  const handleDragOver = (e: React.DragEvent, cellId: string) => {
    e.preventDefault();
    e.stopPropagation();
    setDragOverId(cellId);
  };

  const handleDragLeave = () => {
    setDragOverId(null);
  };

  const handleDrop = (e: React.DragEvent, cellId: string) => {
    e.preventDefault();
    e.stopPropagation();
    setDragOverId(null);

    // Try to get filepath from drag data
    const filepath = e.dataTransfer.getData('text/plain');
    if (filepath) {
      handleAssignFile(cellId, filepath);
      return;
    }

    // Try to get from text
    const text = e.dataTransfer.getData('text');
    if (text && (text.endsWith('.mp3') || text.endsWith('.wav') || text.endsWith('.flac') || text.endsWith('.ogg'))) {
      handleAssignFile(cellId, text);
    }
  };

  // ─── File picker for cell ──────────────────────────────────────────

  const handleFilePickerClick = (cellId: string) => {
    pendingCellIdRef.current = cellId;
    fileInputRef.current?.click();
  };

  const handleFileSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file && pendingCellIdRef.current) {
      // For local files, we'd need to upload. For now, use the filename
      handleAssignFile(pendingCellIdRef.current, file.name);
    }
    pendingCellIdRef.current = null;
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  // ─── Keyboard shortcuts ────────────────────────────────────────────

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (!config) return;
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable)
      ) {
        return;
      }
      // F1-F12 for first 12 cells — always preventDefault so F5 never refreshes live studio
      const match = /^F(\d+)$/.exec(e.key || '');
      if (match) {
        const fNum = parseInt(match[1], 10);
        if (fNum >= 1 && fNum <= 12) {
          e.preventDefault();
          const idx = fNum - 1;
          if (idx < config.cells.length && config.cells[idx].filename) {
            handlePlay(config.cells[idx]);
          }
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [config, playingId]);

  // ─── Render ─────────────────────────────────────────────────────────

  if (loading) {
    return (
      <div data-tour="cart-wall" className="panel flex-1 flex items-center justify-center">
        <div className="flex flex-col items-center gap-2 text-studio-text-dim">
          <div className="w-6 h-6 border-2 border-studio-accent/30 border-t-studio-accent rounded-full animate-spin" />
          <span className="text-xs">Loading Cart Wall...</span>
        </div>
      </div>
    );
  }

  const cells = config?.cells || createEmptyGrid(gridSize.rows, gridSize.cols);

  return (
    <div data-tour="cart-wall" className="panel flex-1 min-h-0 flex flex-col">
      {/* Header */}
      <div className="panel-header flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5">
          <LayoutGrid className="w-3.5 h-3.5 text-studio-accent" strokeWidth={1.75} />
          {dict.cartWall.title}
        </span>
        <div className="flex items-center gap-1.5">
          {configs.length > 1 && (
            <div className="flex items-center gap-1">
              {configs.map((b, bIdx) => (
                <button
                  key={b.id}
                  type="button"
                  onClick={() => {
                    setConfig(b);
                    setGridSize({ rows: b.rows, cols: b.columns });
                  }}
                  className={`text-[10px] px-1.5 py-0.5 rounded transition-colors ${config?.id === b.id
                    ? 'bg-studio-accent text-white'
                    : 'bg-studio-surface-2 text-studio-text-dim hover:text-studio-text'
                    }`}
                >
                  B{bIdx + 1}
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            data-testid="cartwall-loop-btn"
            onClick={() => setLoopMode((v) => !v)}
            className={`text-[10px] px-1.5 py-0.5 rounded transition-colors ${loopMode
              ? 'bg-amber-500/20 text-amber-400 border border-amber-500/40'
              : 'bg-studio-surface-2 text-studio-text-dim hover:text-studio-text'
              }`}
            title="Toggle Loop Mode"
          >
            🔁
          </button>
          <span className="text-[10px] text-studio-text-dim">
            {gridSize.rows}×{gridSize.cols}
          </span>
          <button
            onClick={() => setShowGridConfig(!showGridConfig)}
            className="text-xs px-2 py-0.5 rounded bg-studio-surface-2 hover:bg-studio-surface-3 text-studio-text-dim hover:text-studio-text transition-colors"
            title={dict.cartWall.configureGrid}
          >
            ⚙️
          </button>
        </div>
      </div>

      {/* Grid Config */}
      {showGridConfig && (
        <div className="px-3 py-2 bg-studio-surface-2 border-b border-studio-border text-xs space-y-2">
          <div className="text-studio-text-dim mb-1">{dict.cartWall.gridSize}</div>
          <div className="flex items-center gap-2">
            {[3, 4, 5, 6].map(n => (
              <button
                key={n}
                onClick={() => handleResizeGrid(n, n)}
                className={`px-2 py-1 rounded transition-colors ${gridSize.rows === n
                  ? 'bg-studio-accent/20 text-studio-accent border border-studio-accent/30'
                  : 'bg-studio-surface-3 text-studio-text-dim hover:text-studio-text border border-transparent'
                  }`}
              >
                {n}×{n}
              </button>
            ))}
          </div>
          <div className="text-[10px] text-studio-text-dim mt-1">
            💡 {dict.cartWall.gridTip}
          </div>
        </div>
      )}

      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="audio/*"
        className="hidden"
        onChange={handleFileSelected}
      />

      {/* Cart Grid */}
      <div className="flex-1 overflow-y-auto p-2">
        <div
          className="grid gap-1.5"
          style={{
            gridTemplateColumns: `repeat(${gridSize.cols}, 1fr)`,
            gridAutoRows: `minmax(68px, 1fr)`,
          }}
        >
          {cells.map((cell, index) => {
            const isPlaying = playingId === cell.id;
            const isAssigned = !!cell.filename;
            const isDragOver = dragOverId === cell.id;

            return (
              <motion.div
                key={cell.id}
                whileTap={isAssigned ? { scale: 0.96 } : undefined}
                className={`
                  group relative flex flex-col items-center justify-center min-w-0
                  rounded-md border cursor-pointer
                  transition-colors duration-150 select-none
                  min-h-[68px] px-1.5
                  ${isDragOver ? 'ring-2 ring-studio-accent border-studio-accent' : ''}
                  ${isPlaying ? 'ring-1 ring-white/60 bg-studio-surface-2' : ''}
                  ${isAssigned
                    ? 'bg-studio-surface-2/70 hover:bg-studio-surface-2 border-studio-border'
                    : 'bg-studio-bg/40 border-dashed border-studio-border/60 text-studio-text-dim/50 hover:border-studio-border hover:text-studio-text-dim'}
                `}
                style={
                  isAssigned
                    ? {
                        borderTopWidth: '3px',
                        borderTopColor: cell.color,
                        borderColor: isPlaying ? cell.color : isDragOver ? '#38bdf8' : undefined,
                      }
                    : undefined
                }
                onClick={() => {
                  if (isAssigned) handlePlay(cell);
                }}
                onDoubleClick={() => {
                  if (isAssigned) {
                    handlePlay(cell);
                  } else {
                    handleFilePickerClick(cell.id);
                  }
                }}
                onDragOver={(e) => handleDragOver(e, cell.id)}
                onDragLeave={handleDragLeave}
                onDrop={(e) => handleDrop(e, cell.id)}
                onContextMenu={(e) => {
                  e.preventDefault();
                  if (isAssigned) {
                    handleStartEdit(cell);
                  }
                }}
                title={
                  isAssigned
                    ? `${cell.name || 'Audio'}\n${cell.filename}\nClick: Play | Right-click: Rename`
                    : 'Drop audio file here or double-click to assign'
                }
              >
                {/* Cell Name / Edit */}
                {index < 12 && (
                  <span className="absolute top-0.5 left-1 text-[9px] font-mono text-studio-text-dim/70 pointer-events-none">
                    F{index + 1}
                  </span>
                )}
                {editingCell === cell.id ? (
                  <input
                    type="text"
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    onBlur={handleSaveName}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') handleSaveName();
                      if (e.key === 'Escape') setEditingCell(null);
                    }}
                    className="w-full text-center text-xs bg-studio-surface-2 border border-studio-accent rounded px-1 py-0.5 outline-none"
                    autoFocus
                    onClick={(e) => e.stopPropagation()}
                  />
                ) : (
                  <>
                    <span className="text-xs font-bold leading-tight text-center pointer-events-none px-1 truncate max-w-full overflow-hidden">
                      {cell.name || (isAssigned ? '🎵' : '+')}
                    </span>
                    {isAssigned && (
                      <span className="text-[10px] opacity-70 font-mono mt-1 px-1 pointer-events-none truncate w-[90%] text-center">
                        {cell.filename.split('/').pop()}
                      </span>
                    )}
                  </>
                )}

                {/* Playing indicator */}
                {isPlaying && (
                  <div className="flex gap-[2px] items-end h-2.5 mt-1">
                    <div className="w-[3px] bg-white/70 rounded-full animate-pulse" style={{ height: '60%' }} />
                    <div className="w-[3px] bg-white/70 rounded-full animate-pulse" style={{ height: '100%', animationDelay: '0.15s' }} />
                    <div className="w-[3px] bg-white/70 rounded-full animate-pulse" style={{ height: '40%', animationDelay: '0.3s' }} />
                  </div>
                )}

                {/* Clear button - always visible when assigned */}
                {isAssigned && (
                  <button
                    className="absolute top-0.5 right-0.5 w-4 h-4 flex items-center justify-center
                               rounded-full bg-black/40 hover:bg-studio-danger text-white text-[9px]
                               opacity-60 hover:opacity-100 transition-opacity z-10"
                    onClick={(e) => {
                      e.stopPropagation();
                      setConfirmClearCellId(cell.id);
                    }}
                    title="Clear cell (remove audio)"
                  >
                    ✕
                  </button>
                )}

                {/* Color dot */}
                <div
                  className="absolute bottom-0.5 left-0.5 w-2 h-2 rounded-full opacity-50 cursor-pointer hover:opacity-100"
                  style={{ backgroundColor: cell.color }}
                  onClick={(e) => {
                    e.stopPropagation();
                    const colors = DEFAULT_COLORS;
                    const currentIdx = colors.indexOf(cell.color);
                    const nextColor = colors[(currentIdx + 1) % colors.length];
                    handleColorChange(cell.id, nextColor);
                  }}
                  title="Click to change color"
                />
              </motion.div>
            );
          })}
        </div>
      </div>

      {/* Footer */}
      <div className="px-3 py-1.5 border-t border-studio-border text-[10px] text-studio-text-dim flex items-center justify-between shrink-0">
        <span>💡 {dict.cartWall.footerTip}</span>
        <span>{dict.cartWall.shortcuts}</span>
      </div>

      <ConfirmDialog
        open={confirmClearCellId !== null}
        title={dict.common?.confirm || 'Confirm'}
        message={dict.cartWall.clearConfirm || 'Remove audio assignment from this Cart Wall pad?'}
        confirmLabel={dict.common?.delete || 'Clear'}
        cancelLabel={dict.common?.cancel || 'Cancel'}
        onCancel={() => setConfirmClearCellId(null)}
        onConfirm={() => {
          if (confirmClearCellId !== null) {
            handleClearCell(confirmClearCellId);
          }
          setConfirmClearCellId(null);
        }}
      />
    </div>
  );
}
