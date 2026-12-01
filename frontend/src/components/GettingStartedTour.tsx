'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { useI18n } from '../lib/I18nContext';

interface Props {
  open: boolean;
  onClose: (completed?: boolean) => void;
  onPrepareStep?: (stepIndex: number) => void;
}

interface TargetRect {
  top: number;
  left: number;
  width: number;
  height: number;
}

type Placement = 'bottom' | 'top' | 'right' | 'left';

const TOUR_SELECTORS = [
  '[data-tour="now-playing"]',
  '[data-tour="playlist-queue"]',
  '[data-tour="cart-wall"]',
  '[data-tour="music-library"]',
  '[data-tour="scheduler"]',
  '[data-tour="settings-menu"]',
];

const TOOLTIP_WIDTH = 360;
const TOOLTIP_HEIGHT = 210;
const SPOTLIGHT_PAD = 6;
const GAP = 16;

export function GettingStartedTour({ open, onClose, onPrepareStep }: Props) {
  const { dict } = useI18n();
  const [step, setStep] = useState(0);
  const [targetRect, setTargetRect] = useState<TargetRect | null>(null);
  const [viewport, setViewport] = useState({ width: 1280, height: 800 });
  const prepareRef = useRef(onPrepareStep);
  prepareRef.current = onPrepareStep;

  const steps = dict.tourSteps;
  const current = steps[step] || steps[0];
  const isLast = step === steps.length - 1;

  // Reset to step 0 whenever the tour is opened
  useEffect(() => {
    if (open) {
      setStep(0);
    }
  }, [open]);

  const measureTarget = useCallback(() => {
    if (typeof window === 'undefined') return;
    setViewport({ width: window.innerWidth, height: window.innerHeight });

    const selector = TOUR_SELECTORS[step];
    const el = selector ? (document.querySelector(selector) as HTMLElement | null) : null;
    if (!el) {
      setTargetRect(null);
      return;
    }

    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) {
      setTargetRect(null);
      return;
    }

    setTargetRect({
      top: r.top,
      left: r.left,
      width: r.width,
      height: r.height,
    });
  }, [step]);

  // Prepare panels/tabs for current step, scroll target into view, and track geometry
  useEffect(() => {
    if (!open) return;

    prepareRef.current?.(step);

    let resizeObs: ResizeObserver | null = null;
    let rafId = 0;
    const attachAndMeasure = () => {
      const selector = TOUR_SELECTORS[step];
      const el = selector ? (document.querySelector(selector) as HTMLElement | null) : null;
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' });
        resizeObs = new ResizeObserver(() => measureTarget());
        resizeObs.observe(el);
      }
      measureTarget();
    };

    rafId = requestAnimationFrame(() => {
      attachAndMeasure();
    });
    const settleTimer1 = setTimeout(attachAndMeasure, 120);
    const settleTimer2 = setTimeout(attachAndMeasure, 360);

    window.addEventListener('resize', measureTarget);
    window.addEventListener('scroll', measureTarget, true);

    return () => {
      cancelAnimationFrame(rafId);
      clearTimeout(settleTimer1);
      clearTimeout(settleTimer2);
      window.removeEventListener('resize', measureTarget);
      window.removeEventListener('scroll', measureTarget, true);
      if (resizeObs) resizeObs.disconnect();
    };
  }, [open, step, measureTarget]);

  // Keyboard navigation
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose(false);
      } else if (e.key === 'ArrowRight' || e.key === 'Enter') {
        e.preventDefault();
        if (step >= steps.length - 1) {
          setStep(0);
          onClose(true);
        } else {
          setStep((s) => Math.min(steps.length - 1, s + 1));
        }
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        setStep((s) => Math.max(0, s - 1));
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, step, steps.length, onClose]);

  if (!open) return null;

  // Compute tooltip position and arrow direction relative to targetRect
  const computeTooltipLayout = () => {
    if (!targetRect) {
      return {
        top: Math.max(16, (viewport.height - TOOLTIP_HEIGHT) / 2),
        left: Math.max(16, (viewport.width - TOOLTIP_WIDTH) / 2),
        placement: 'bottom' as Placement,
        hasTarget: false,
      };
    }

    const spaceBelow = viewport.height - (targetRect.top + targetRect.height);
    const spaceAbove = targetRect.top;
    const spaceRight = viewport.width - (targetRect.left + targetRect.width);
    const spaceLeft = targetRect.left;

    let placement: Placement = 'bottom';
    if (spaceBelow >= TOOLTIP_HEIGHT + GAP) {
      placement = 'bottom';
    } else if (spaceAbove >= TOOLTIP_HEIGHT + GAP) {
      placement = 'top';
    } else if (spaceRight >= TOOLTIP_WIDTH + GAP) {
      placement = 'right';
    } else if (spaceLeft >= TOOLTIP_WIDTH + GAP) {
      placement = 'left';
    } else {
      placement = spaceBelow >= spaceAbove ? 'bottom' : 'top';
    }

    let top = 16;
    let left = 16;

    if (placement === 'bottom') {
      top = targetRect.top + targetRect.height + GAP;
      left = targetRect.left + targetRect.width / 2 - TOOLTIP_WIDTH / 2;
    } else if (placement === 'top') {
      top = targetRect.top - TOOLTIP_HEIGHT - GAP;
      left = targetRect.left + targetRect.width / 2 - TOOLTIP_WIDTH / 2;
    } else if (placement === 'right') {
      top = targetRect.top + targetRect.height / 2 - TOOLTIP_HEIGHT / 2;
      left = targetRect.left + targetRect.width + GAP;
    } else {
      top = targetRect.top + targetRect.height / 2 - TOOLTIP_HEIGHT / 2;
      left = targetRect.left - TOOLTIP_WIDTH - GAP;
    }

    // Clamp to viewport
    const clampedLeft = Math.max(16, Math.min(viewport.width - TOOLTIP_WIDTH - 16, left));
    const clampedTop = Math.max(16, Math.min(viewport.height - TOOLTIP_HEIGHT - 16, top));

    return { top: clampedTop, left: clampedLeft, placement, hasTarget: true };
  };

  const layout = computeTooltipLayout();
  const spotlightBox = targetRect
    ? {
        x: Math.max(0, targetRect.left - SPOTLIGHT_PAD),
        y: Math.max(0, targetRect.top - SPOTLIGHT_PAD),
        w: targetRect.width + SPOTLIGHT_PAD * 2,
        h: targetRect.height + SPOTLIGHT_PAD * 2,
      }
    : null;

  return (
    <div
      data-testid="getting-started-tour"
      className="fixed inset-0 z-[9998] pointer-events-auto"
    >
      {/* SVG Spotlight Mask Overlay */}
      <svg
        className="fixed inset-0 w-full h-full pointer-events-none"
        width={viewport.width}
        height={viewport.height}
      >
        <defs>
          <mask id="tour-spotlight-mask">
            <rect x="0" y="0" width="100%" height="100%" fill="white" />
            {spotlightBox && (
              <rect
                x={spotlightBox.x}
                y={spotlightBox.y}
                width={spotlightBox.w}
                height={spotlightBox.h}
                rx="12"
                ry="12"
                fill="black"
              />
            )}
          </mask>
        </defs>
        <rect
          x="0"
          y="0"
          width="100%"
          height="100%"
          fill="rgba(0, 0, 0, 0.68)"
          mask="url(#tour-spotlight-mask)"
        />
      </svg>

      {/* Highlighted Target Ring + Click Beacon */}
      {spotlightBox && (
        <div
          data-testid="tour-spotlight"
          data-step={step}
          className="fixed pointer-events-none rounded-xl border-2 border-studio-accent shadow-[0_0_25px_rgba(6,182,212,0.55)] transition-all duration-200"
          style={{
            top: `${spotlightBox.y}px`,
            left: `${spotlightBox.x}px`,
            width: `${spotlightBox.w}px`,
            height: `${spotlightBox.h}px`,
          }}
        >
          <span className="absolute -top-2 -right-2 flex h-4 w-4">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-studio-accent opacity-75" />
            <span className="relative inline-flex rounded-full h-4 w-4 bg-studio-accent border-2 border-white" />
          </span>
        </div>
      )}

      {/* Positioned Tooltip Card */}
      <div
        data-testid="tour-tooltip"
        data-placement={layout.placement}
        className="fixed bg-studio-surface border border-studio-accent/60 rounded-xl shadow-2xl p-5 space-y-3 transition-all duration-300 z-[9999]"
        style={{
          top: `${layout.top}px`,
          left: `${layout.left}px`,
          width: `${TOOLTIP_WIDTH}px`,
          maxWidth: 'calc(100vw - 32px)',
        }}
      >
        {/* Directional Pointer Arrow */}
        {layout.hasTarget && (
          <div
            className={`absolute w-3 h-3 bg-studio-surface border-studio-accent/60 rotate-45 ${
              layout.placement === 'bottom'
                ? '-top-1.5 left-1/2 -translate-x-1/2 border-l border-t'
                : layout.placement === 'top'
                ? '-bottom-1.5 left-1/2 -translate-x-1/2 border-r border-b'
                : layout.placement === 'right'
                ? '-left-1.5 top-1/2 -translate-y-1/2 border-l border-b'
                : '-right-1.5 top-1/2 -translate-y-1/2 border-r border-t'
            }`}
          />
        )}

        <div className="flex items-center justify-between">
          <span className="text-[11px] font-mono uppercase tracking-wider text-studio-accent">
            {dict.tourStepOf
              .replace('{current}', String(step + 1))
              .replace('{total}', String(steps.length))}
          </span>
          <button
            type="button"
            onClick={() => onClose(false)}
            className="text-xs text-studio-text-dim hover:text-studio-text"
          >
            {dict.skip}
          </button>
        </div>

        <h3 className="text-base font-bold text-studio-text">{current.title}</h3>
        <p className="text-xs text-studio-text-dim leading-relaxed">{current.body}</p>

        <div className="flex items-center justify-between pt-2">
          <button
            type="button"
            disabled={step === 0}
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            className="px-3 py-1.5 text-xs rounded bg-studio-surface-2 text-studio-text disabled:opacity-40"
          >
            {dict.previous}
          </button>
          <div className="flex gap-1">
            {steps.map((_, idx) => (
              <span
                key={idx}
                className={`w-2 h-2 rounded-full ${
                  idx === step ? 'bg-studio-accent' : 'bg-studio-border'
                }`}
              />
            ))}
          </div>
          {isLast ? (
            <button
              type="button"
              onClick={() => {
                setStep(0);
                onClose(true);
              }}
              className="px-4 py-1.5 text-xs font-semibold rounded bg-studio-accent text-white hover:bg-studio-accent/80"
            >
              {dict.finish}
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setStep((s) => Math.min(steps.length - 1, s + 1))}
              className="px-4 py-1.5 text-xs font-semibold rounded bg-studio-accent text-white hover:bg-studio-accent/80"
            >
              {dict.next}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
