import type { ReactNode } from 'react';

export function WorkspaceOverview({
  id, title, description, metrics, action,
}: {
  id: string;
  title: string;
  description: string;
  metrics: { label: string; value: number | null }[];
  action?: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="grid min-w-0 items-center gap-5 rounded-2xl bg-[#171942] p-5 text-white sm:p-6 xl:grid-cols-[minmax(0,1fr)_minmax(330px,0.88fr)]">
      <div className="min-w-0">
        <h2 id={id} className="text-[clamp(1.65rem,3.5vw,2.5rem)] leading-tight font-semibold tracking-tight">{title}</h2>
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-indigo-100 sm:text-base">{description}</p>
        {action && <div className="mt-4">{action}</div>}
      </div>
      <dl className="grid grid-cols-3 gap-2 rounded-xl border border-indigo-300/30 bg-white/10 p-3 sm:gap-4 sm:p-4">
        {metrics.map(({ label, value }) => (
          <div key={label} className="min-w-0 border-indigo-300/30 ps-2 first:ps-0 not-first:border-s sm:ps-4">
            <dt className="wrap-break-word text-xs leading-snug text-indigo-100 sm:text-sm">{label}</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums sm:text-3xl">{value?.toLocaleString('en-IN') ?? '—'}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function WorkspaceFilters<T extends string>({
  label, options, selected, onChange,
}: {
  label: string;
  options: ReadonlyArray<{ id: T; label: string }>;
  selected: T;
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1 rounded-lg border border-portal-border bg-portal-bg p-1">
      {options.map((option) => (
        <button key={option.id} type="button" aria-pressed={selected === option.id} onClick={() => onChange(option.id)}
          className={`min-h-11 rounded-md px-2.5 text-sm font-semibold ${selected === option.id ? 'bg-white text-sr-indigo-900 shadow-xs' : 'text-tx-secondary hover:text-tx'}`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
