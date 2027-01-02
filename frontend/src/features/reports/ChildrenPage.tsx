// RPT-02: the children behind one number of the monthly report. The total is the server's, and
// always equals the number in the report. The address holds the line code only (for deaths the
// neutral "e2"), never a name; the title names the line, never a child.
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Button, LinkButton } from "../../components/Button";
import { Alert, EmptyState } from "../../components/Feedback";
import { PageHeader, Section } from "../../components/Layout";
import { formatDate, formatMonth } from "../../lib/dates";
import { pageCount } from "../../lib/paging";
import { t } from "../../text/en";
import { isLine, useChildren, useReportChoice, type Line } from "./api";
import { ReportState } from "./parts";
import { useListHref } from "./ReportPage";

const r = t.reports;
const PAGE_SIZE = 25;

function ChildrenList({ line }: { line: Line }) {
  const choice = useReportChoice();
  const [page, setPage] = useState(1);
  const query = useChildren(choice.month, choice.place, line, page);
  const back = `/app/reports?${new URLSearchParams({ month: choice.month, place: choice.place ?? "all" }).toString()}`;
  const pages = query.data ? pageCount(query.data.total, PAGE_SIZE) : 1;
  return (
    <>
      <PageHeader title={r.childrenTitle} actions={<LinkButton to={back}>{r.backToReport}</LinkButton>}>
        <p className="text-slate-700">{r.childrenIntro(r.lines[line] ?? line, formatMonth(choice.month))}</p>
      </PageHeader>
      <ReportState query={query}>
        {query.data ? (
          <Section>
            <p className="text-sm text-slate-700">{t.app.total(query.data.total)}</p>
            {query.data.items.length === 0 ? (
              <div className="mt-2">
                <EmptyState>{r.noChildren}</EmptyState>
              </div>
            ) : (
              <ul className="divide-y divide-slate-200">
                {query.data.items.map((item) => (
                  <li key={`${item.admission_id}-${item.date}`} className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <Link to={`/app/otp/${item.admission_id}`} className="font-semibold text-brand-800 underline">
                        {[item.first_name, item.middle_name, item.last_name].filter(Boolean).join(" ")}
                      </Link>
                      <p className="text-sm text-slate-700">
                        {r.registrationNumber}: {item.registration_number ?? r.notRecorded} · {r.site}: {item.site.name}
                      </p>
                    </div>
                    <p className="text-sm text-slate-800">
                      {r.childDate[line]} {formatDate(item.date)}
                    </p>
                  </li>
                ))}
              </ul>
            )}
            {pages > 1 ? (
              <div className="mt-3 flex items-center gap-2">
                <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>
                  {t.app.previous}
                </Button>
                <span>{t.app.page(page, pages)}</span>
                <Button disabled={page >= pages} onClick={() => setPage(page + 1)}>
                  {t.app.next}
                </Button>
              </div>
            ) : null}
          </Section>
        ) : null}
      </ReportState>
    </>
  );
}

export function ChildrenPage() {
  const [params] = useSearchParams();
  const line = params.get("line");
  const choice = useReportChoice();
  const allowed = useListHref(choice.query);
  if (!isLine(line)) {
    return (
      <>
        <PageHeader title={r.childrenTitle} />
        <Alert tone="neutral" title={t.states.notFound} />
      </>
    );
  }
  if (allowed(line) === null) {
    return (
      <>
        <PageHeader title={r.childrenTitle} />
        <Alert tone="neutral" title={r.listNotAllowed} />
      </>
    );
  }
  return <ChildrenList key={`${choice.month}-${choice.place}-${line}`} line={line} />;
}
