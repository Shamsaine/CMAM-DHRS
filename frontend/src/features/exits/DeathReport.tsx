// DEF-02: a death learned of after a defaulter exit. Written plainly and respectfully, in neutral
// colours. Record, correct, or withdraw with a reason.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import type { UseFormRegister } from "react-hook-form";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { Button } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { DataList, Section } from "../../components/Layout";
import { formatDate, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import { listAdmissionHomeVisits } from "../home-visits/api";
import { refreshOtpRecord } from "../otp/refresh";
import { useAccess } from "../shared/access";
import { ConflictReview, useCorrection } from "../shared/correction";
import { describeSpecValue, fromRecord, toRequest, type FieldSpec, type FormValues } from "../shared/fields";
import { SpecForm } from "../shared/SpecForm";
import { correctDeathReport, getExitById, recordDeathReport, withdrawDeathReport, type DeathReport, type DeathReportCreate, type Exit } from "./api";

const d = t.deathReport;

const REPORT_SPECS: FieldSpec[] = [
  { name: "learned_on", kind: "date", label: d.learnedOn, required: true },
  { name: "died_on", kind: "date", label: d.diedOn },
  { name: "cause_of_death_as_recorded", kind: "longtext", label: d.cause, maxLength: 500, noHiv: true },
];

const WITHDRAW_SPECS: FieldSpec[] = [
  { name: "withdrawn_on", kind: "date", label: d.withdrawnOn, required: true },
  { name: "withdrawal_reason_as_recorded", kind: "longtext", label: d.withdrawReason, maxLength: 500, required: true, noHiv: true },
];

export function toDeathReportRequest(values: FormValues): DeathReportCreate {
  return { ...(toRequest(REPORT_SPECS, values) as DeathReportCreate), otp_home_visit_id: values.otp_home_visit_id ? values.otp_home_visit_id : null };
}

function fromReport(report: DeathReport): FormValues {
  return { ...fromRecord(REPORT_SPECS, report as unknown as Record<string, unknown>), otp_home_visit_id: report.otp_home_visit_id ?? "" };
}

function HomeVisitChoice({ admissionId, register }: { admissionId: string; register: UseFormRegister<FormValues> }) {
  const visits = useQuery({ queryKey: ["otp", admissionId, "home-visits"], queryFn: () => listAdmissionHomeVisits(admissionId) });
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <label className="flex flex-col gap-1">
        <span className="font-semibold">
          {d.homeVisit} <span className="font-normal text-slate-600">– {t.app.optional}</span>
        </span>
        <select className="min-h-11 rounded-lg border border-slate-500 bg-white px-3 py-2" {...register("otp_home_visit_id")}>
          <option value="">{t.app.none}</option>
          {(visits.data ?? []).map((visit) => (
            <option key={visit.id} value={visit.id}>
              {formatDate(visit.visited_on ?? visit.requested_on)}
            </option>
          ))}
        </select>
      </label>
    </section>
  );
}

function RecordReport({ record, onDone }: { record: Exit; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (body: DeathReportCreate) => recordDeathReport(record.id, body),
    onSuccess: async (saved) => {
      queryClient.setQueryData(["otp", record.otp_admission_id, "exit"], saved);
      await refreshOtpRecord(queryClient, record.otp_admission_id);
      onDone();
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (apiError.unconfirmed) await refreshOtpRecord(queryClient, record.otp_admission_id);
    },
  });
  return (
    <SpecForm
      sections={[{ specs: REPORT_SPECS }]}
      initial={{ learned_on: utcToday(), died_on: "", cause_of_death_as_recorded: "", otp_home_visit_id: "" }}
      submitLabel={d.submit}
      state={saveState(mutation)}
      error={error}
      onSubmit={(values) => {
        if (mutation.isPending) return;
        setError(null);
        mutation.mutate(toDeathReportRequest(values));
      }}
      onCancel={onDone}
      after={(form) => <HomeVisitChoice admissionId={record.otp_admission_id} register={form.register} />}
    />
  );
}

function CorrectReport({ record, report, onDone }: { record: Exit; report: DeathReport; onDone: () => void }) {
  const queryClient = useQueryClient();
  const correction = useCorrection<DeathReport, DeathReportCreate>({
    record: report,
    toRequest: (latest) => toDeathReportRequest(fromReport(latest)),
    reload: async () => {
      const latest = await getExitById(record.id);
      if (!latest.death_report) throw new Error("gone");
      return latest.death_report;
    },
    send: async (body) => {
      const saved = await correctDeathReport(record.id, body);
      queryClient.setQueryData(["otp", record.otp_admission_id, "exit"], saved);
      if (!saved.death_report) throw new Error("gone");
      return saved.death_report;
    },
    onSaved: async () => {
      await refreshOtpRecord(queryClient, record.otp_admission_id);
      onDone();
    },
  });
  const byName = Object.fromEntries(REPORT_SPECS.map((spec) => [spec.name, spec]));
  return (
    <>
      <SpecForm
        sections={[{ specs: REPORT_SPECS }]}
        initial={fromReport(report)}
        submitLabel={t.correction.save}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        onSubmit={(values) => correction.submit(toDeathReportRequest(values))}
        onCancel={onDone}
        after={(form) => <HomeVisitChoice admissionId={record.otp_admission_id} register={form.register} />}
      />
      <ConflictReview
        conflict={correction.conflict}
        label={(key) => byName[key as string]?.label ?? d.homeVisit}
        describe={(key, value) => describeSpecValue(byName[key as string], value)}
        onResolve={(keep) => void correction.resolve(keep)}
        onCancel={correction.cancelConflict}
      />
    </>
  );
}

function WithdrawReport({ record, report, open, onClose }: { record: Exit; report: DeathReport; open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (values: FormValues) =>
      withdrawDeathReport(record.id, {
        withdrawn_on: values.withdrawn_on ?? "",
        withdrawal_reason_as_recorded: (values.withdrawal_reason_as_recorded ?? "").trim(),
        expected_updated_at: report.updated_at,
      }),
    onSuccess: async (saved) => {
      queryClient.setQueryData(["otp", record.otp_admission_id, "exit"], saved);
      await refreshOtpRecord(queryClient, record.otp_admission_id);
      onClose();
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  return (
    <Dialog open={open} title={d.withdrawHeading} onClose={onClose}>
      <p>{d.withdrawIntro}</p>
      <SpecForm
        sections={[{ specs: WITHDRAW_SPECS }]}
        initial={{ withdrawn_on: utcToday(), withdrawal_reason_as_recorded: "" }}
        submitLabel={d.withdraw}
        state={saveState(mutation)}
        error={error}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(values);
        }}
        onCancel={onClose}
      />
    </Dialog>
  );
}

function ReportView({ report }: { report: DeathReport }) {
  return (
    <DataList
      items={[
        { term: d.learnedOn, value: formatDate(report.learned_on) },
        { term: d.diedOn, value: formatDate(report.died_on) },
        { term: d.cause, value: report.cause_of_death_as_recorded ?? "" },
        ...(report.withdrawn_on ? [{ term: d.withdrawnOn, value: formatDate(report.withdrawn_on) }, { term: d.withdrawReason, value: report.withdrawal_reason_as_recorded ?? "" }] : []),
      ]}
    />
  );
}

export function DeathReportSection({ record }: { record: Exit }) {
  const access = useAccess();
  const [mode, setMode] = useState<"view" | "record" | "correct">("view");
  const [withdrawing, setWithdrawing] = useState(false);
  const active = record.death_report && !record.death_report.withdrawn_on ? record.death_report : null;
  const canChange = access.can("otp.exits.correct");
  return (
    <Section title={d.heading}>
      <div className="flex flex-col gap-3">
        {mode === "record" ? <RecordReport record={record} onDone={() => setMode("view")} /> : null}
        {mode === "correct" && active ? <CorrectReport record={record} report={active} onDone={() => setMode("view")} /> : null}
        {mode === "view" && active ? (
          <>
            <ReportView report={active} />
            {canChange ? (
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => setMode("correct")}>{t.correction.correct}</Button>
                <Button onClick={() => setWithdrawing(true)}>{d.withdraw}</Button>
              </div>
            ) : null}
            <WithdrawReport record={record} report={active} open={withdrawing} onClose={() => setWithdrawing(false)} />
          </>
        ) : null}
        {mode === "view" && !active ? (
          <>
            <p className="text-slate-800">{d.none}</p>
            {canChange ? (
              <div>
                <Button onClick={() => setMode("record")}>{d.record}</Button>
              </div>
            ) : null}
          </>
        ) : null}
        {record.withdrawn_death_reports.length > 0 ? (
          <details className="rounded-lg border border-slate-300 p-3">
            <summary className="min-h-11 cursor-pointer py-2 font-semibold">{d.withdrawnList(record.withdrawn_death_reports.length)}</summary>
            <ul className="flex flex-col gap-3">
              {record.withdrawn_death_reports.map((report) => (
                <li key={report.id}>
                  <ReportView report={report} />
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </div>
    </Section>
  );
}
