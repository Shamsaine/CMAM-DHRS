import { useEffect, useState, type ReactNode } from "react";
import { t } from "../text/en";

/** Sets the page title. It names the page, never the child. */
export function usePageTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} – ${t.app.name}`;
  }, [title]);
}

export function PageHeader({ title, actions, children }: { title: string; actions?: ReactNode; children?: ReactNode }) {
  usePageTitle(title);
  return (
    <header className="flex flex-col gap-3 pb-4 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold text-slate-900 md:text-3xl">{title}</h1>
        {children}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </header>
  );
}

export function Section({
  title,
  children,
  actions,
  id,
}: {
  title?: ReactNode;
  children: ReactNode;
  actions?: ReactNode;
  id?: string;
}) {
  return (
    <section id={id} aria-labelledby={id ? `${id}-title` : undefined} className="rounded-xl border border-slate-200 bg-white p-4 md:p-5">
      {title || actions ? (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title ? (
            <h2 id={id ? `${id}-title` : undefined} className="text-lg font-bold text-slate-900">
              {title}
            </h2>
          ) : null}
          {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/** Sticky on phones so that Save stays in reach; inline on larger screens. */
export function SaveBar({ children }: { children: ReactNode }) {
  return (
    <div className="sticky bottom-16 z-10 -mx-4 flex flex-wrap gap-2 border-t border-slate-200 bg-white/95 px-4 py-3 md:static md:mx-0 md:border-0 md:bg-transparent md:px-0">
      {children}
    </div>
  );
}

export function DataList({ items }: { items: { term: string; value: ReactNode }[] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
      {items.map((item) => (
        <div key={item.term} className="min-w-0">
          <dt className="text-sm text-slate-700">{item.term}</dt>
          <dd className="break-words font-semibold">{item.value === "" || item.value === null || item.value === undefined ? <span className="font-normal text-slate-600">{t.app.notRecorded}</span> : item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** True on screens at least as wide as a tablet (768 px), read once when a form opens. */
function wideScreen(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(min-width: 768px)").matches;
}

/**
 * A form section that can be closed, on a native <details>. On a phone it starts closed unless
 * `startOpen`; on wider screens it starts open. Closed, it says how many of its fields are filled
 * in. A section with an error opens by itself, so the error can be seen and reached.
 */
export function CollapsibleSection({
  title,
  children,
  startOpen = false,
  filled,
  total,
  hasError = false,
}: {
  title: string;
  children: ReactNode;
  startOpen?: boolean;
  filled: number;
  total: number;
  hasError?: boolean;
}) {
  const [open, setOpen] = useState(() => startOpen || wideScreen());
  const shown = open || hasError;
  return (
    <details
      open={shown}
      onToggle={(event) => {
        const next = event.currentTarget.open;
        if (next !== shown) setOpen(next);
      }}
      className="rounded-xl border border-slate-200 bg-white p-4 md:p-5"
    >
      <summary className="flex min-h-11 cursor-pointer flex-wrap items-center justify-between gap-2 text-lg font-bold text-slate-900">
        <span>{title}</span>
        <span className="text-sm font-normal text-slate-700">
          {hasError ? t.app.hasProblem : t.app.filledIn(filled, total)}
        </span>
      </summary>
      <div className="mt-3">{children}</div>
    </details>
  );
}
