'use client';

import { useState, useRef, useCallback, useEffect } from 'react';
import { useI18n } from '../../lib/I18nContext';

interface ResizablePanelProps {
  /** Initial width in pixels */
  defaultWidth: number;
  /** Minimum width in pixels */
  minWidth: number;
  /** Maximum width in pixels */
  maxWidth: number;
  /** Side of the panel where the resize handle appears */
  side: 'left' | 'right';
  /** Children to render inside the panel */
  children: React.ReactNode;
  /** Optional className */
  className?: string;
  /** Whether the panel is collapsed */
  collapsed?: boolean;
  /** Called when the collapse toggle is clicked */
  onToggleCollapse?: () => void;
  /** Width when collapsed (default 36px) */
  collapsedWidth?: number;
  /** Optional localStorage key to persist panel width */
  storageKey?: string;
  /** Optional server-persisted width (PostgreSQL) */
  persistedWidth?: number;
  /** Called when resize drag finishes */
  onWidthChange?: (width: number) => void;
}

/**
 * A panel that can be resized by dragging a handle on its left or right edge.
 * Also supports collapsing/expanding via a toggle button.
 */
export function ResizablePanel({
  defaultWidth,
  minWidth,
  maxWidth,
  side,
  children,
  className = '',
  collapsed = false,
  onToggleCollapse,
  collapsedWidth = 36,
  storageKey,
  persistedWidth,
  onWidthChange,
}: ResizablePanelProps) {
  const { dict } = useI18n();
  const [width, setWidth] = useState(() => {
    if (storageKey && typeof window !== 'undefined') {
      const saved = localStorage.getItem(storageKey);
      const parsed = saved ? parseInt(saved, 10) : NaN;
      if (!isNaN(parsed) && parsed >= minWidth && parsed <= maxWidth) return parsed;
    }
    return defaultWidth;
  });
  const [isResizing, setIsResizing] = useState(false);
  const startXRef = useRef(0);
  const startWidthRef = useRef(0);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (
      typeof persistedWidth === 'number' &&
      !isNaN(persistedWidth) &&
      persistedWidth >= minWidth &&
      persistedWidth <= maxWidth
    ) {
      setWidth(persistedWidth);
    }
  }, [persistedWidth, minWidth, maxWidth]);

  const handleMouseDown = useCallback(
    (e: React.MouseEvent) => {
      if (collapsed) return;
      e.preventDefault();
      setIsResizing(true);
      startXRef.current = e.clientX;
      startWidthRef.current = width;
    },
    [width, collapsed]
  );

  const handleMouseMove = useCallback(
    (e: MouseEvent) => {
      if (!isResizing) return;
      const delta = e.clientX - startXRef.current;
      let newWidth: number;

      if (side === 'right') {
        // Handle on the right side: dragging right increases width
        newWidth = startWidthRef.current + delta;
      } else {
        // Handle on the left side: dragging left increases width
        newWidth = startWidthRef.current - delta;
      }

      newWidth = Math.max(minWidth, Math.min(maxWidth, newWidth));
      setWidth(newWidth);
    },
    [isResizing, side, minWidth, maxWidth]
  );

  const handleMouseUp = useCallback(() => {
    setIsResizing(false);
    onWidthChange?.(width);
    if (storageKey && typeof window !== 'undefined') {
      try {
        localStorage.setItem(storageKey, String(width));
      } catch {}
    }
  }, [storageKey, width, onWidthChange]);

  useEffect(() => {
    if (isResizing) {
      document.addEventListener('mousemove', handleMouseMove);
      document.addEventListener('mouseup', handleMouseUp);
      // Prevent text selection while dragging
      document.body.style.userSelect = 'none';
      document.body.style.cursor = 'col-resize';
    }

    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
      document.body.style.userSelect = '';
      document.body.style.cursor = '';
    };
  }, [isResizing, handleMouseMove, handleMouseUp]);

  const handleStyle = side === 'right'
    ? 'right-0 translate-x-1/2'
    : 'left-0 -translate-x-1/2';

  const toggleIcon = collapsed
    ? (side === 'right' ? '▶' : '◀')
    : (side === 'right' ? '◀' : '▶');

  return (
    <div
      ref={panelRef}
      className={`relative shrink-0 ${className}`}
      style={{ width: collapsed ? `${collapsedWidth}px` : `${width}px` }}
    >
      {/* Collapsed state: just a thin bar with toggle button */}
      {collapsed ? (
        <div
          className="h-full flex items-center justify-center bg-studio-surface-2 border-x border-studio-border cursor-pointer hover:bg-studio-surface-3 transition-colors"
          onClick={onToggleCollapse}
          title={dict.common.expandPanel}
        >
          <span className="text-lg text-studio-text-dim">{toggleIcon}</span>
        </div>
      ) : (
        <>
          {children}

          {/* Resize Handle with collapse toggle */}
          <div
            className={`absolute top-0 ${handleStyle} w-5 h-full z-10 cursor-col-resize
              group flex items-center justify-center`}
            onMouseDown={handleMouseDown}
          >
            {/* Visual bar */}
            <div
              className={`w-[2px] h-full rounded-full transition-colors duration-150
                ${isResizing
                  ? 'bg-studio-accent'
                  : 'bg-studio-border/60 group-hover:bg-studio-accent/70'
                }`}
            />
            {/* Collapse toggle button */}
            <button
              className="absolute top-2 w-6 h-8 flex items-center justify-center
                rounded bg-studio-surface-2 hover:bg-studio-surface-3
                text-sm text-studio-text-dim hover:text-studio-text
                opacity-0 group-hover:opacity-100 transition-opacity z-20
                border border-studio-border shadow-md"
              onClick={(e) => {
                e.stopPropagation();
                onToggleCollapse?.();
              }}
              title={dict.common.collapsePanel}
            >
              {toggleIcon}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
