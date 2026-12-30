interface PanelProps {
  title: string;
  /** Grid area and any layout classes. */
  className?: string;
  aside?: React.ReactNode;
  children: React.ReactNode;
}

export function Panel({ title, className = "", aside, children }: PanelProps) {
  return (
    <section aria-label={title} className={`flex min-h-0 min-w-0 flex-col overflow-hidden bg-panel ${className}`}>
      <div className="flex items-center justify-between gap-3 px-3 pt-2.5 pb-1.5">
        <h2 className="font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** What a panel shows when it has nothing else to show. */
export function EmptyNote({ children }: { children: React.ReactNode }) {
  return (
    <p className="flex flex-1 items-center justify-center px-6 py-4 text-center text-balance text-muted">
      {children}
    </p>
  );
}
