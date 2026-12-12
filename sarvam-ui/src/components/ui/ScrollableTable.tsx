import { useLayoutEffect, useRef, useState, type ReactNode } from 'react';

export function ScrollableTable({
  label,
  children,
  className,
  containerClassName = '',
}: {
  label: string;
  children: ReactNode;
  className: string;
  containerClassName?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const tableRef = useRef<HTMLTableElement>(null);
  const [scrollable, setScrollable] = useState(false);

  useLayoutEffect(() => {
    const container = containerRef.current;
    const table = tableRef.current;
    if (!container || !table) return;
    const update = () => setScrollable(container.scrollWidth > container.clientWidth);
    update();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(update);
    observer.observe(container);
    observer.observe(table);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={containerRef}
      className={`min-w-0 overflow-x-auto focus-visible:-outline-offset-2 ${containerClassName}`}
      role={scrollable ? 'region' : undefined}
      aria-label={scrollable ? `${label} scroll area` : undefined}
      tabIndex={scrollable ? 0 : undefined}
    >
      <table ref={tableRef} aria-label={label} className={className}>{children}</table>
    </div>
  );
}
