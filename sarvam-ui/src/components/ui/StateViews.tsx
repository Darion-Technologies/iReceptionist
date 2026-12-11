import React from 'react';

export function ErrorBanner({
  message,
  onRetry,
  onDismiss,
  className = '',
}: {
  message: string;
  onRetry?: () => void;
  onDismiss?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={`rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-900 flex flex-wrap items-center justify-between gap-2 ${className}`}
    >
      <span>{message}</span>
      <div className="flex items-center gap-3 shrink-0">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="font-semibold underline hover:text-red-950 cursor-pointer"
          >
            Retry
          </button>
        )}
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            className="underline hover:text-red-950 cursor-pointer"
          >
            Dismiss
          </button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  className = '',
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`py-10 px-4 text-center space-y-2 ${className}`}>
      <p className="font-matter font-medium text-sm text-tx">{title}</p>
      {description && (
        <p className="text-xs text-tx-tertiary max-w-md mx-auto leading-relaxed">{description}</p>
      )}
      {action && <div className="pt-2">{action}</div>}
    </div>
  );
}

export function SkeletonBlock({
  className = '',
  lines = 3,
}: {
  className?: string;
  lines?: number;
}) {
  return (
    <div className={`space-y-2.5 animate-pulse ${className}`} aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }).map((_, idx) => (
        <div
          key={idx}
          className={`h-3.5 rounded-md bg-portal-subtle ${
            idx === 0 ? 'w-2/3' : idx === lines - 1 ? 'w-1/2' : 'w-full'
          }`}
        />
      ))}
    </div>
  );
}
