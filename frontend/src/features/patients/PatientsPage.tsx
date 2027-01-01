import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { Link } from "react-router";
import { Button, LinkButton } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { inputClass } from "../../components/Field";
import { PageHeader, Section } from "../../components/Layout";
import { formatDate } from "../../lib/dates";
import { t } from "../../text/en";
import { useAccess } from "../shared/access";
import { fullName, searchByName, searchByRegistrationNumber } from "./api";

type Mode = "name" | "number";

interface Row {
  key: string;
  to: string;
  name: string;
  sex: string;
  dateOfBirth: string;
  site: string;
  extra?: string;
}

function Results({ mode, term, page, setPage }: { mode: Mode; term: string; page: number; setPage: (n: number) => void }) {
  const query = useQuery({
    queryKey: ["patients", "search", mode, term, page],
    queryFn: async (): Promise<{ rows: Row[]; total: number; pages: number }> => {
      if (mode === "name") {
        const result = await searchByName(term, page);
        return {
          total: result.total,
          pages: Math.max(1, Math.ceil(result.total / result.page_size)),
          rows: result.items.map((child) => ({
            key: child.id,
            to: `/app/patients/${child.id}`,
            name: fullName(child),
            sex: child.sex?.label ?? "",
            dateOfBirth: formatDate(child.date_of_birth),
            site: child.registration_location.name,
          })),
        };
      }
      const result = await searchByRegistrationNumber(term);
      return {
        total: result.total,
        pages: 1,
        rows: result.items.map((admission) => ({
          key: admission.id,
          to: `/app/patients/${admission.patient.id}`,
          name: fullName(admission.patient),
          sex: admission.patient.sex?.label ?? "",
          dateOfBirth: formatDate(admission.patient.date_of_birth),
          site: admission.patient.registration_location.name,
          extra: `${t.otp.registrationNumber} ${admission.otp_registration_number ?? ""} · ${t.patients.admission} ${formatDate(admission.admission_date)}`,
        })),
      };
    },
  });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const { rows, total, pages } = query.data;
  if (rows.length === 0) return <EmptyState>{t.states.noResults}</EmptyState>;
  return (
    <div className="flex flex-col gap-3">
      <p role="status" className="text-slate-700">
        {t.app.results(total)}
      </p>
      <ul className="flex flex-col gap-2 md:hidden">
        {rows.map((row) => (
          <li key={row.key} className="rounded-lg border border-slate-200 p-3">
            <Link to={row.to} className="text-lg font-semibold text-brand-800 underline">
              {row.name}
            </Link>
            <p className="text-slate-800">
              {[row.sex, row.dateOfBirth, row.site].filter(Boolean).join(" · ")}
            </p>
            {row.extra ? <p className="text-sm text-slate-700">{row.extra}</p> : null}
          </li>
        ))}
      </ul>
      <table className="hidden w-full text-left md:table">
        <thead>
          <tr className="border-b border-slate-300 text-sm text-slate-700">
            <th className="py-2 pr-3">{t.patients.name}</th>
            <th className="py-2 pr-3">{t.patients.sex}</th>
            <th className="py-2 pr-3">{t.patients.dateOfBirth}</th>
            <th className="py-2 pr-3">{t.patients.site}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} className="border-b border-slate-200">
              <td className="py-2 pr-3">
                <Link to={row.to} className="font-semibold text-brand-800 underline">
                  {row.name}
                </Link>
                {row.extra ? <span className="block text-sm text-slate-700">{row.extra}</span> : null}
              </td>
              <td className="py-2 pr-3">{row.sex || t.app.notRecorded}</td>
              <td className="py-2 pr-3">{row.dateOfBirth || t.app.notRecorded}</td>
              <td className="py-2 pr-3">{row.site}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {pages > 1 ? (
        <div className="flex items-center gap-2">
          <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>
            {t.app.previous}
          </Button>
          <span>{t.app.page(page, pages)}</span>
          <Button disabled={page >= pages} onClick={() => setPage(page + 1)}>
            {t.app.next}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

// A search started on the home page is handed over in memory, not in the URL or history state.
let pendingSearch: string | null = null;
export function setPendingSearch(value: string): void {
  pendingSearch = value;
}

/** PAT-01. The search text lives in component state only: never in the address bar or history. */
export function PatientsPage() {
  const id = useId();
  const access = useAccess();
  const [mode, setMode] = useState<Mode>("name");
  const [handedOver] = useState(() => pendingSearch);
  useEffect(() => {
    pendingSearch = null;
  }, []);
  const [draft, setDraft] = useState(handedOver ?? "");
  const [term, setTerm] = useState<{ mode: Mode; value: string } | null>(handedOver ? { mode: "name", value: handedOver } : null);
  const [page, setPage] = useState(1);

  return (
    <>
      <PageHeader
        title={t.patients.heading}
        actions={
          access.can("patients.create") ? (
            <LinkButton to="/app/patients/new" variant="primary">
              {t.patients.register}
            </LinkButton>
          ) : null
        }
      />
      <Section>
        <form
          role="search"
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            const value = draft.trim();
            setPage(1);
            setTerm(value ? { mode, value } : null);
          }}
        >
          <fieldset className="flex flex-wrap gap-2">
            <legend className="sr-only">{t.patients.search}</legend>
            {(["name", "number"] as Mode[]).map((option) => (
              <label key={option} className="flex min-h-11 items-center gap-2 rounded-lg border border-slate-400 bg-white px-3 has-[:checked]:border-brand-700 has-[:checked]:bg-brand-50 has-[:checked]:font-semibold">
                <input type="radio" name="mode" className="h-5 w-5 accent-brand-700" checked={mode === option} onChange={() => setMode(option)} />
                {option === "name" ? t.patients.byName : t.patients.byNumber}
              </label>
            ))}
          </fieldset>
          <label htmlFor={id} className="font-semibold">
            {mode === "name" ? t.patients.nameLabel : t.patients.numberLabel}
          </label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              id={id}
              type="search"
              autoComplete="off"
              className={inputClass}
              value={draft}
              maxLength={mode === "name" ? 200 : 100}
              onChange={(event) => setDraft(event.target.value)}
              aria-describedby={`${id}-hint`}
            />
            <Button type="submit" variant="primary">
              {t.patients.search}
            </Button>
          </div>
          <p id={`${id}-hint`} className="text-sm text-slate-700">
            {t.patients.searchHint}
          </p>
        </form>
      </Section>
      <div className="mt-4">
        <Section>
          {term ? <Results mode={term.mode} term={term.value} page={page} setPage={setPage} /> : <p className="text-slate-700">{t.patients.startSearch}</p>}
        </Section>
      </div>
    </>
  );
}
