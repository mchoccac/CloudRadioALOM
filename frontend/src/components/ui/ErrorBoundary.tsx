'use client';

import React from 'react';

interface Props {
  children: React.ReactNode;
  fallbackTitle?: string;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class ErrorBoundary extends React.Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error('[ErrorBoundary] Uncaught render error:', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="p-4 rounded-lg border border-red-500/40 bg-studio-surface text-studio-text flex flex-col gap-2"
        >
          <div className="font-semibold text-sm text-red-500">
            {this.props.fallbackTitle || 'Studio Panel Error'}
          </div>
          <p className="text-xs text-studio-text-dim font-mono break-all">
            {this.state.error?.message || 'Unexpected rendering error'}
          </p>
          <div>
            <button
              type="button"
              onClick={() => this.setState({ hasError: false, error: null })}
              className="px-3 py-1.5 text-xs rounded bg-studio-accent text-white hover:opacity-90 transition-opacity"
            >
              Recover Panel
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
