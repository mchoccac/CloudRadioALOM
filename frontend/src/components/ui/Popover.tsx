'use client';

import { useState, useRef, useEffect, useCallback } from 'react';

interface PopoverItem {
  label: string;
  onClick: () => void;
  icon?: string;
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
 * A simple popover/dropdown component with studio dark theme.
 * Opens below the trigger element on click, closes on click outside.
 */
export function Popover({ trigger, items, className = '' }: PopoverProps) {
  const [open, setOpen] = useState(false);
  const popoverRef = useRef<HTMLDivElement>(null);

  const handleClickOutside = useCallback((e: MouseEvent) => {
    if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
      setOpen(false);
    }
  }, []);

  useEffect(() => {
    if (open) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [open, handleClickOutside]);

  return (
    <div ref={popoverRef} className="relative inline-block">
      {/* Trigger */}
      <div onClick={() => setOpen((prev) => !prev)} className="cursor-pointer">
        {trigger}
      </div>

      {/* Popover Content */}
      {open && (
        <div
          className={`absolute right-0 top-full mt-1 z-[9999] min-w-[240px] 
            bg-studio-surface border border-studio-border rounded-lg shadow-2xl
            animate-fade-in overflow-hidden ${className}`}
        >
          {items.map((item, idx) => (
            <button
              key={idx}
              onClick={() => {
                item.onClick();
                setOpen(false);
              }}
              className="w-full flex items-center gap-3 px-4 py-3 text-sm text-studio-text 
                         hover:bg-studio-surface-2 transition-colors text-left"
            >
              {item.icon && <span className="text-studio-text-dim">{item.icon}</span>}
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
