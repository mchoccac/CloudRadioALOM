'use client';

import { useState, useRef, useEffect, useCallback } from 'react';

interface PopoverItem {
  label: string;
  onClick: () => void;
  icon?: string;
  category?: string;
}

interface PopoverProps {
  /** The trigger element */
  trigger: React.ReactNode;
  /** Items to show in the popover */
  items: PopoverItem[];
  /** Optional className for the popover content */
  className?: string;
}

/**
 * Scrollable, searchable popover/dropdown component.
 */
export function Popover({ trigger, items, className = '' }: PopoverProps) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState('');
  const popoverRef = useRef<HTMLDivElement>(null);

  const handleClickOutside = useCallback((e: MouseEvent) => {
    if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
      setOpen(false);
    }
  }, []);

  useEffect(() => {
    if (open) {
      document.addEventListener('mousedown', handleClickOutside);
    } else {
      setFilter('');
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [open, handleClickOutside]);

  const filteredItems = filter.trim()
    ? items.filter((it) => it.label.toLowerCase().includes(filter.trim().toLowerCase()))
    : items;

  return (
    <div ref={popoverRef} className="relative inline-block">
      {/* Trigger */}
      <div onClick={() => setOpen((prev) => !prev)} className="cursor-pointer">
        {trigger}
      </div>

      {/* Popover Content */}
      {open && (
        <div
          className={`absolute right-0 top-full mt-1 z-[9999] min-w-[260px] max-h-[75vh] flex flex-col
            bg-studio-surface border border-studio-border rounded-lg shadow-2xl
            animate-fade-in overflow-hidden ${className}`}
        >
          {items.length > 6 && (
            <div className="p-2 border-b border-studio-border bg-studio-surface-2/40 shrink-0">
              <input
                type="text"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder="Filter..."
                className="w-full px-2.5 py-1 text-xs rounded bg-studio-bg border border-studio-border text-studio-text outline-none focus:border-studio-accent"
              />
            </div>
          )}
          <div className="overflow-y-auto divide-y divide-studio-border/30">
            {filteredItems.map((item, idx) => (
              <button
                key={idx}
                onClick={() => {
                  item.onClick();
                  setOpen(false);
                }}
                className="w-full flex items-center gap-3 px-4 py-2.5 text-sm text-studio-text 
                           hover:bg-studio-surface-2 transition-colors text-left"
              >
                {item.icon && <span className="shrink-0">{item.icon}</span>}
                <span className="truncate">{item.label}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
