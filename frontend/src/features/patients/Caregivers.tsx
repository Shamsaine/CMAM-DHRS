// CG-01: caregivers on the child record: add, edit, make primary, end with a reason.
import { useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { Button } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { Alert, EmptyState, ServerError } from "../../components/Feedback";
import { formatTimestamp } from "../../lib/dates";
import { text } from "../../lib/forms";
import { t } from "../../text/en";
import { useAccess } from "../shared/access";
import type { FieldSpec, FormValues } from "../shared/fields";
import { SpecForm } from "../shared/SpecForm";
import { addCaregiver, endCaregiver, fullName, makePrimaryCaregiver, updateCaregiver, type CaregiverLink } from "./api";

const c = t.caregivers;

const NAME_SPECS: FieldSpec[] = [
  { name: "first_name", kind: "text", label: t.register.caregiverFirst, maxLength: 100, required: true },
  { name: "middle_name", kind: "text", label: t.register.caregiverMiddle, maxLength: 100 },
  { name: "last_name", kind: "text", label: t.register.caregiverLast, maxLength: 100, required: true },
  { name: "phone_number", kind: "text", label: t.register.phone, maxLength: 40 },
];

const END_SPECS: FieldSpec[] = [{ name: "reason", kind: "longtext", label: c.endReason, maxLength: 500, required: true, noHiv: true }];

/** Edit: only the fields that changed are sent (blank clears an optional field). */
export function caregiverChanges(values: FormValues, current: CaregiverLink["caregiver"]): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const key of ["first_name", "middle_name", "last_name", "phone_number"] as const) {
    const next = text(values[key]);
    if (next !== (current[key] ?? null)) out[key] = next;
  }
  return out;
}

type Dialogs = { kind: "add" } | { kind: "edit"; link: CaregiverLink } | { kind: "end"; link: CaregiverLink } | null;

export function CaregiversSection({ patientId, links }: { patientId: string; links: CaregiverLink[] }) {
  const queryClient = useQueryClient();
  const access = useAccess();
  const canChange = access.can("patients.update");
  const [dialog, setDialog] = useState<Dialogs>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [nothing, setNothing] = useState(false);
  const done = async (message: string) => {
    setDialog(null);
    setError(null);
    setNotice(message);
    await queryClient.invalidateQueries({ queryKey: ["patients", patientId] });
  };
  const add = useMutation({
    mutationFn: (values: FormValues & { primary?: unknown }) =>
      addCaregiver(patientId, {
        first_name: (values.first_name ?? "").trim(),
        middle_name: text(values.middle_name),
        last_name: (values.last_name ?? "").trim(),
        phone_number: text(values.phone_number),
        is_primary_contact: (values as Record<string, unknown>).is_primary_contact === true,
      }),
    onSuccess: () => done(c.added),
    onError: (caught) => setError(asApiError(caught)),
  });
  const edit = useMutation({
    mutationFn: ({ link, body }: { link: CaregiverLink; body: Record<string, string | null> }) => updateCaregiver(patientId, link.caregiver.id, body),
    onSuccess: () => done(t.app.saved),
    onError: (caught) => setError(asApiError(caught)),
  });
  const end = useMutation({
    mutationFn: ({ link, reason }: { link: CaregiverLink; reason: string }) => endCaregiver(patientId, link.caregiver.id, reason),
    onSuccess: () => done(c.endedNotice),
    onError: (caught) => setError(asApiError(caught)),
  });
  const primary = useMutation({
    mutationFn: (link: CaregiverLink) => makePrimaryCaregiver(patientId, link.caregiver.id),
    onSuccess: () => done(c.primaryNotice),
    onError: (caught) => setError(asApiError(caught)),
  });
  const open = (next: Dialogs) => {
    setError(null);
    setNothing(false);
    setNotice(null);
    setDialog(next);
  };
  const active = links.filter((link) => !link.ended_at);
  const ended = links.filter((link) => link.ended_at);
  return (
    <div className="flex flex-col gap-3">
      {notice ? <Alert tone="success" title={notice} role="status" /> : null}
      {!dialog && error ? <ServerError error={error} /> : null}
      {active.length === 0 ? <EmptyState>{c.none}</EmptyState> : null}
      <ul className="flex flex-col gap-2">
        {active.map((link) => (
          <li key={link.id} className="rounded-lg border border-slate-200 p-3">
            <p className="font-semibold">
              {fullName(link.caregiver)}
              {link.is_primary_contact ? <span className="ml-2 text-sm font-normal text-slate-700">({t.patient.primary})</span> : null}
            </p>
            {link.caregiver.phone_number ? (
              <p>
                {t.patient.phone}:{" "}
                <a href={`tel:${link.caregiver.phone_number}`} className="text-brand-800 underline">
                  {link.caregiver.phone_number}
                </a>
              </p>
            ) : null}
            {canChange ? (
              <div className="mt-2 flex flex-wrap gap-2">
                <Button onClick={() => open({ kind: "edit", link })}>{c.edit}</Button>
                {!link.is_primary_contact ? (
                  <Button disabled={primary.isPending} onClick={() => !primary.isPending && primary.mutate(link)}>
                    {c.makePrimary}
                  </Button>
                ) : null}
                <Button onClick={() => open({ kind: "end", link })}>{c.end}</Button>
              </div>
            ) : null}
          </li>
        ))}
      </ul>
      {ended.length > 0 ? (
        <details className="rounded-lg border border-slate-200 p-3">
          <summary className="min-h-11 cursor-pointer py-2 font-semibold">{c.endedList(ended.length)}</summary>
          <ul className="flex flex-col gap-2">
            {ended.map((link) => (
              <li key={link.id}>
                <span className="font-semibold">{fullName(link.caregiver)}</span>
                <span className="block text-sm text-slate-700">
                  {c.endedOn(formatTimestamp(link.ended_at))}
                  {link.end_reason ? ` · ${link.end_reason}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {canChange ? (
        <div>
          <Button onClick={() => open({ kind: "add" })}>{c.add}</Button>
        </div>
      ) : null}
      <Dialog open={dialog?.kind === "add"} title={c.add} onClose={() => setDialog(null)}>
        <SpecForm
          sections={[{ specs: NAME_SPECS }]}
          initial={{ first_name: "", middle_name: "", last_name: "", phone_number: "" }}
          submitLabel={c.addSubmit}
          state={saveState(add)}
          error={error}
          onSubmit={(values) => !add.isPending && add.mutate(values)}
          onCancel={() => setDialog(null)}
          after={(form) => (
            <label className="flex min-h-11 items-center gap-2">
              <input type="checkbox" className="h-5 w-5 accent-brand-700" {...form.register("is_primary_contact")} />
              {c.asPrimary}
            </label>
          )}
        />
      </Dialog>
      <Dialog open={dialog?.kind === "edit"} title={c.edit} onClose={() => setDialog(null)}>
        {dialog?.kind === "edit" ? (
          <SpecForm
            sections={[{ specs: NAME_SPECS }]}
            initial={{
              first_name: dialog.link.caregiver.first_name,
              middle_name: dialog.link.caregiver.middle_name ?? "",
              last_name: dialog.link.caregiver.last_name,
              phone_number: dialog.link.caregiver.phone_number ?? "",
            }}
            submitLabel={t.correction.save}
            state={saveState(edit)}
            error={error}
            nothingChanged={nothing}
            onSubmit={(values) => {
              if (edit.isPending) return;
              const body = caregiverChanges(values, dialog.link.caregiver);
              if (Object.keys(body).length === 0) {
                setNothing(true);
                return;
              }
              edit.mutate({ link: dialog.link, body });
            }}
            onCancel={() => setDialog(null)}
          />
        ) : null}
      </Dialog>
      <Dialog open={dialog?.kind === "end"} title={c.end} onClose={() => setDialog(null)}>
        {dialog?.kind === "end" ? (
          <>
            <p>{c.endIntro(fullName(dialog.link.caregiver))}</p>
            <SpecForm
              sections={[{ specs: END_SPECS }]}
              initial={{ reason: "" }}
              submitLabel={c.endSubmit}
              state={saveState(end)}
              error={error}
              onSubmit={(values) => !end.isPending && end.mutate({ link: dialog.link, reason: (values.reason ?? "").trim() })}
              onCancel={() => setDialog(null)}
            />
          </>
        ) : null}
      </Dialog>
    </div>
  );
}
