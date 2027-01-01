import { useEffect, useRef } from "react";
import { t } from "../text/en";

export interface SummaryItem {
  name: string;
  message: string;
}

/** The list of field errors at the top of a form. It receives focus and links to each field. */
export function ErrorSummary({ items, onSelect }: { items: SummaryItem[]; onSelect: (name: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const count = items.length;
  useEffect(() => {
    if (count > 0) ref.current?.focus();
  }, [count]);
  if (count === 0) return null;
  return (
    <div ref={ref} tabIndex={-1} role="alert" className="rounded-lg border-2 border-danger-700 bg-danger-50 p-4">
      <h2 className="font-semibold text-danger-800">{t.errors.heading}</h2>
      <p className="text-slate-900">{t.errors.fixFields(count)}</p>
      <ul className="mt-2 list-disc pl-6">
        {items.map((item) => (
          <li key={item.name}>
            <a
              href={`#field-${item.name}`}
              className="text-danger-800 underline"
              onClick={(event) => {
                event.preventDefault();
                onSelect(item.name);
              }}
            >
              {item.message}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
