import React from 'react';

interface ErrorBoundaryProps {
  children: React.ReactNode;
  fallback?: React.ReactNode;
  title?: string;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string | null;
}

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, errorMessage: null };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error?.message || 'An unexpected interface error occurred.',
    };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    if (typeof console !== 'undefined' && typeof console.error === 'function') {
      console.error('UI ErrorBoundary caught:', error, info.componentStack);
    }
  }

  private handleReset = () => {
    this.setState({ hasError: false, errorMessage: null });
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    if (this.props.fallback) {
      return this.props.fallback;
    }

    return (
      <div
        role="alert"
        className="mx-auto my-8 max-w-lg rounded-2xl border border-portal-border bg-white p-6 text-center shadow-xs space-y-3"
      >
        <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-sr-indigo-800">
          Workspace Recovery
        </p>
        <h2 className="font-matter font-semibold text-base text-tx">
          {this.props.title || 'Something interrupted this view'}
        </h2>
        <p className="text-xs text-tx-secondary leading-relaxed">
          {this.state.errorMessage}
        </p>
        <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
          <button
            type="button"
            onClick={this.handleReset}
            className="h-9 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-xs font-medium cursor-pointer transition-colors"
          >
            Try Again
          </button>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="h-9 px-4 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg text-xs font-medium text-tx cursor-pointer transition-colors"
          >
            Reload Page
          </button>
        </div>
      </div>
    );
  }
}
