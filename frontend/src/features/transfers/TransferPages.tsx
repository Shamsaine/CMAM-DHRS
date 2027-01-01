// REF-01 new transfer, REF-02 transfers list, TRF-01 slip with its actions, TRF-02 receive into OTP,
// TRF-03 return to OTP, TRF-04 correct. Status rules come from the server: an action that cannot
// succeed is hidden, and its error is still handled.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { useFacilities } from "../../app/AppLayout";
import { Button, LinkButton } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { Alert, EmptyState, ErrorState, LoadingState } from "../../components/Feedback";
import { DataList, PageHeader, Section } from "../../components/Layout";
import { useLeaveAllowed } from "../../components/UnsavedChanges";
import { formatDate, formatTimestamp, utcToday } from "../../lib/dates";
import { displayDecimal } from "../../lib/decimals";
import { t } from "../../text/en";
import { GuidancePanel } from "../otp/GuidancePanel";
import { careStatus, useAdmission, useVisits } from "../otp/OtpRecordPage";
import { refreshOtpRecord } from "../otp/refresh";
import { fullName } from "../patients/api";
import { useAccess } from "../shared/access";
import { ConflictReview, describeValue, useCorrection } from "../shared/correction";
import { type FieldSpec } from "../shared/fields";
import { useReferenceSet } from "../shared/reference";
import { SpecForm } from "../shared/SpecForm";
import { useWorkingSite } from "../shared/workingSite";
import {
  cancelTransfer,
  correctTransfer,
  getTransfer,
  listAllTransfers,
  listTransfers,
  recordArrival,
  recordDeathInTransit,
  recordNotArrived,
  recordRefusal,
  recordReturnToOtp,
  recordTransfer,
  transferGuidance,
  type TransferCorrection,
  type TransferCreate,
  type TransferListItem,
  type TransferSlip,
  type TransferStatus,
} from "./api";
import { emptyTransfer, fromSlip, reasonSetOf, REASON_SET, toTransferCorrection, toTransferRequest, TRANSFER_LABELS, TransferForm, type TransferValues } from "./TransferForm";

const r = t.transfer;

function componentName(code: string): string {
  return r.components[code] ?? code;
}

function useGuidance() {
  return useQuery({ queryKey: ["guidance", "transfer"], queryFn: transferGuidance, staleTime: Infinity });
}

type Kind = "to_inpatient" | "to_otp" | "refusal";

/** REF-01: from the OTP record. The form opens empty: no reason is pre-selected. */
export function TransferNewPage() {
  const { admissionId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const admission = useAdmission(admissionId);
  const visits = useVisits(admissionId);
  const guidance = useGuidance();
  const facilities = useFacilities();
  const allowLeaveRef = useLeaveAllowed();
  const [kind, setKind] = useState<Kind | "">("");
  const [pending, setPending] = useState<TransferValues | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (values: TransferValues) => {
      const body = toTransferRequest(values, kind as Kind);
      return kind === "refusal" ? recordRefusal(admissionId, body as never) : recordTransfer(admissionId, body as TransferCreate);
    },
    onSuccess: async (slip) => {
      allowLeaveRef.current = true;
      setPending(null);
      await refreshOtpRecord(queryClient, admissionId);
      await queryClient.invalidateQueries({ queryKey: ["transfers"] });
      await queryClient.invalidateQueries({ queryKey: ["home"] });
      queryClient.setQueryData(["transfer", slip.id], slip);
      navigate(`/app/transfers/${slip.id}`);
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setPending(null);
      setError(apiError);
      if (apiError.unconfirmed) await refreshOtpRecord(queryClient, admissionId);
    },
  });
  if (admission.isPending || visits.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  if (careStatus(admission.data) !== "active") {
    return (
      <>
        <PageHeader title={t.titles.transferNew} />
        <Alert tone="neutral" title={t.otp.endedNote} />
      </>
    );
  }
  const siteName = (id: string) => facilities.data?.items.find((site) => site.id === id)?.name ?? "";
  return (
    <>
      <PageHeader title={t.titles.transferNew}>
        <p className="text-lg text-slate-800">{fullName(admission.data.patient)}</p>
      </PageHeader>
      <fieldset className="mb-4 flex flex-col gap-2">
        <legend className="mb-1 font-semibold">{r.kind}</legend>
        {(["to_inpatient", "to_otp", "refusal"] as const).map((value) => (
          <label key={value} className="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg border border-slate-400 bg-white p-3 has-[:checked]:border-brand-700 has-[:checked]:bg-brand-50">
            <input type="radio" name="transfer-kind" className="mt-0.5 h-5 w-5 accent-brand-700" checked={kind === value} onChange={() => { setKind(value); setError(null); }} />
            <span>
              <span className="font-semibold">{r.kinds[value]}</span>
              <span className="block text-sm text-slate-700">{r.kindHelp[value]}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {kind ? (
        <TransferForm
          key={kind}
          movement={kind}
          reasonSet={REASON_SET[kind]}
          initial={emptyTransfer()}
          visits={visits.data}
          submitLabel={r.review}
          state={saveState(mutation)}
          error={error}
          allowLeave={allowLeaveRef}
          beforeSave={kind === "refusal" ? r.refusalNote : r.endsNote}
          aside={<GuidancePanel title={r.guidance} query={guidance} />}
          errorExtra={
            error?.code === "TRANSFER_ALREADY_RECORDED" || error?.code === "TRANSFER_UNRESOLVED" ? (
              <LinkButton to={`/app/otp/${admissionId}/transfers`}>{r.openTransfers}</LinkButton>
            ) : null
          }
          onSubmit={(values) => {
            setError(null);
            setPending(values);
          }}
          onCancel={() => navigate(`/app/otp/${admissionId}`)}
        />
      ) : null}
      <Dialog open={pending !== null} title={r.summaryHeading} onClose={() => setPending(null)}>
        {pending ? (
          <>
            <DataList
              items={[
                { term: r.kind, value: kind ? r.kinds[kind] : "" },
                { term: r.date, value: formatDate(pending.transfer_date) },
                { term: r.destination, value: pending.destination_mode === "registered" ? siteName(pending.destination_location_id) : pending.destination_name_as_recorded },
              ]}
            />
            <p className="font-semibold">{kind === "refusal" ? r.refusalNote : r.endsOn(formatDate(pending.transfer_date))}</p>
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={mutation.isPending} onClick={() => pending && !mutation.isPending && mutation.mutate(pending)}>
                {mutation.isPending ? t.app.saving : kind === "refusal" ? r.saveRefusal : r.save}
              </Button>
              <Button onClick={() => setPending(null)}>{r.backToForm}</Button>
            </div>
          </>
        ) : null}
      </Dialog>
    </>
  );
}

const TABS: { key: "pending" | "not_arrived" | "arrived" | "all"; status: TransferStatus | null }[] = [
  { key: "pending", status: "pending" },
  { key: "not_arrived", status: "not_arrived" },
  { key: "arrived", status: "arrived" },
  { key: "all", status: null },
];

function TransferRow({ item }: { item: TransferListItem }) {
  return (
    <li className="flex flex-col gap-1 py-3 md:grid md:grid-cols-5 md:items-baseline md:gap-3">
      <Link to={`/app/transfers/${item.id}`} className="font-semibold text-brand-800 underline md:col-span-1">
        {fullName(item.child)}
      </Link>
      <span className="text-slate-800">
        <span className="text-sm text-slate-700 md:hidden">{r.from}: </span>
        {item.origin.name}
      </span>
      <span className="text-slate-800">
        <span className="text-sm text-slate-700 md:hidden">{r.to}: </span>
        {item.destination?.name ?? componentName(item.to_component_code)}
      </span>
      <span className="text-slate-800">
        {formatDate(item.transfer_date)}
        {item.days_since_transfer !== null ? ` · ${r.daysSince(item.days_since_transfer)}` : ""}
      </span>
      <span className="text-sm font-semibold">{r.status[item.status] ?? item.status}</span>
    </li>
  );
}

/** REF-02 */
export function TransfersPage() {
  const { siteId } = useWorkingSite();
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("pending");
  const [page, setPage] = useState(1);
  const status = TABS.find((entry) => entry.key === tab)?.status ?? null;
  // With a working site: every page of the status, filtered here by origin or destination.
  const all = useQuery({
    queryKey: ["transfers", "all", status],
    queryFn: () => listAllTransfers({ status }),
    enabled: siteId !== null,
  });
  const paged = useQuery({
    queryKey: ["transfers", "page", status, page],
    queryFn: () => listTransfers({ status }, page),
    enabled: siteId === null,
  });
  const query = siteId ? all : paged;
  const items = siteId ? (all.data ?? []).filter((item) => item.origin.location_id === siteId || item.destination?.location_id === siteId) : (paged.data?.items ?? []);
  const total = siteId ? items.length : (paged.data?.total ?? 0);
  const pages = siteId ? 1 : Math.max(1, Math.ceil(total / 25));
  return (
    <>
      <PageHeader title={t.titles.transfers} />
      <div role="tablist" aria-label={r.tabsLabel} className="mb-4 flex flex-wrap gap-2">
        {TABS.map((entry) => (
          <button
            key={entry.key}
            role="tab"
            type="button"
            aria-selected={tab === entry.key}
            className={`min-h-11 rounded-lg border px-4 font-semibold ${tab === entry.key ? "border-brand-700 bg-brand-50 text-brand-900" : "border-slate-400 bg-white text-slate-800"}`}
            onClick={() => {
              setTab(entry.key);
              setPage(1);
            }}
          >
            {r.tabs[entry.key]}
          </button>
        ))}
      </div>
      <Section>
        {query.isPending ? <LoadingState /> : null}
        {query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> : null}
        {query.data ? (
          <>
            <p className="mb-2 text-sm text-slate-700">{siteId ? r.siteCount(total) : t.app.total(total)}</p>
            {items.length === 0 ? (
              <EmptyState>{r.none}</EmptyState>
            ) : (
              <>
                <div className="hidden border-b border-slate-300 pb-1 text-sm font-semibold text-slate-700 md:grid md:grid-cols-5 md:gap-3" aria-hidden="true">
                  <span>{r.child}</span>
                  <span>{r.from}</span>
                  <span>{r.to}</span>
                  <span>{r.date}</span>
                  <span>{r.statusLabel}</span>
                </div>
                <ul className="divide-y divide-slate-200">
                  {items.map((item) => (
                    <TransferRow key={item.id} item={item} />
                  ))}
                </ul>
              </>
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
          </>
        ) : null}
      </Section>
    </>
  );
}

/** The transfers of one admission, from what the admission record shows. */
export function AdmissionTransfersPage() {
  const { admissionId = "" } = useParams();
  const access = useAccess();
  const admission = useAdmission(admissionId);
  if (admission.isPending) return <LoadingState />;
  if (admission.isError) return <ErrorState error={admission.error} onRetry={() => void admission.refetch()} />;
  const record = admission.data;
  const out = "transfers_out" in record ? record.transfers_out : [];
  const inbound = "inbound_transfer_id" in record ? record.inbound_transfer_id : null;
  const active = careStatus(record) === "active";
  return (
    <>
      <PageHeader
        title={t.titles.transfers}
        actions={
          <>
            {active && access.can("transfers.create") ? (
              <LinkButton to={`/app/otp/${admissionId}/transfers/new`} variant="primary">
                {t.otp.transfer}
              </LinkButton>
            ) : null}
            <LinkButton to={`/app/otp/${admissionId}`}>{t.otp.backToRecord}</LinkButton>
          </>
        }
      >
        <p className="text-lg text-slate-800">{fullName(record.patient)}</p>
      </PageHeader>
      <div className="flex flex-col gap-4">
        {inbound ? (
          <Section title={r.inbound}>
            <Link to={`/app/transfers/${inbound}`} className="text-brand-800 underline">
              {r.openSlip}
            </Link>
          </Section>
        ) : null}
        <Section title={r.outbound}>
          {out.length === 0 ? (
            <EmptyState>{r.noneForAdmission}</EmptyState>
          ) : (
            <ul className="flex flex-col divide-y divide-slate-200">
              {out.map((transfer) => (
                <li key={transfer.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                  <Link to={`/app/transfers/${transfer.id}`} className="font-semibold text-brand-800 underline">
                    {formatDate(transfer.transfer_date)} · {componentName(transfer.to_component_code)}
                  </Link>
                  <span className="text-sm font-semibold">{r.status[transfer.status] ?? transfer.status}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
    </>
  );
}

type Outcome = "arrival" | "not_arrived" | "death" | "cancel";

const OUTCOME_SPECS: Record<Outcome, FieldSpec[]> = {
  arrival: [{ name: "arrived_on", kind: "date", label: r.arrivedOn, required: true }],
  not_arrived: [{ name: "recorded_on", kind: "date", label: r.recordedOn }],
  death: [
    { name: "died_on", kind: "date", label: r.diedOn, required: true },
    { name: "cause_of_death_as_recorded", kind: "longtext", label: r.causeOfDeath, maxLength: 500, noHiv: true },
  ],
  cancel: [
    { name: "cancelled_on", kind: "date", label: r.cancelledOn, required: true },
    { name: "cancellation_reason_as_recorded", kind: "longtext", label: r.cancelReason, maxLength: 500, required: true, noHiv: true },
  ],
};

function OutcomeDialog({ slip, outcome, onClose }: { slip: TransferSlip; outcome: Outcome | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (values: Record<string, string>) => {
      const text = (value: string | undefined) => (value ?? "").trim() || null;
      switch (outcome) {
        case "arrival":
          return recordArrival(slip.id, values.arrived_on ?? "");
        case "not_arrived":
          return recordNotArrived(slip.id, values.recorded_on || null);
        case "death":
          return recordDeathInTransit(slip.id, { died_on: values.died_on ?? "", cause_of_death_as_recorded: text(values.cause_of_death_as_recorded) });
        default:
          return cancelTransfer(slip.id, { cancelled_on: values.cancelled_on ?? "", cancellation_reason_as_recorded: (values.cancellation_reason_as_recorded ?? "").trim() });
      }
    },
    onSuccess: async (saved) => {
      queryClient.setQueryData(["transfer", slip.id], saved);
      await queryClient.invalidateQueries({ queryKey: ["transfers"] });
      await queryClient.invalidateQueries({ queryKey: ["home"] });
      await queryClient.invalidateQueries({ queryKey: ["otp"] });
      onClose();
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (apiError.unconfirmed) await queryClient.invalidateQueries({ queryKey: ["transfer", slip.id] });
    },
  });
  if (!outcome) return null;
  const specs = OUTCOME_SPECS[outcome];
  return (
    <Dialog open title={r.outcomes[outcome]} onClose={onClose}>
      {outcome === "death" ? <p>{r.deathIntro}</p> : null}
      <SpecForm
        sections={[{ specs }]}
        initial={Object.fromEntries(specs.map((spec) => [spec.name, spec.kind === "date" && spec.required ? utcToday() : ""]))}
        submitLabel={r.outcomeSubmit[outcome]}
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

/** Which actions fit the slip's status and movement (the server still decides). */
export function slipActions(slip: Pick<TransferSlip, "status" | "from_component_code" | "to_component_code" | "destination" | "parent_transfer_id">) {
  const unresolved = slip.status === "pending" || slip.status === "not_arrived";
  const toRegisteredOtp = slip.to_component_code === "outpatient_care" && Boolean(slip.destination?.registered);
  return {
    receive: unresolved && toRegisteredOtp,
    arrival: unresolved && !toRegisteredOtp,
    notArrived: slip.status === "pending",
    death: unresolved,
    cancel: unresolved,
    returnToOtp: slip.status === "arrived" && slip.from_component_code === "outpatient_care" && slip.to_component_code === "inpatient_care",
  };
}

function Condition({ slip }: { slip: TransferSlip }) {
  const c = slip.condition_on_transfer;
  return (
    <DataList
      items={[
        { term: t.admission.weight, value: c.weight_kg ? `${displayDecimal(c.weight_kg)} kg` : "" },
        { term: t.admission.height, value: c.height_length_cm ? `${displayDecimal(c.height_length_cm)} cm` : "" },
        { term: t.admission.muac, value: c.muac_mm !== null ? `${c.muac_mm} mm` : "" },
        { term: t.admission.oedema, value: c.oedema?.label ?? "" },
        { term: t.admission.wfh, value: c.wfh_value ? `${displayDecimal(c.wfh_value)}${c.wfh_reference_standard ? ` (${t.admission.wfhStandards[c.wfh_reference_standard]})` : ""}` : "" },
        { term: t.visit.rutfTest, value: c.appetite_test?.label ?? "" },
      ]}
    />
  );
}

/** TRF-01: the transfer slip. */
export function TransferSlipPage() {
  const { transferId = "" } = useParams();
  const access = useAccess();
  // Reading a slip can write an audit event: it is read when opened, never prefetched or refetched on focus.
  const query = useQuery({ queryKey: ["transfer", transferId], queryFn: () => getTransfer(transferId), staleTime: Infinity, refetchOnWindowFocus: false });
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const slip = query.data;
  const actions = slipActions(slip);
  const canOutcome = access.can("transfers.record_outcome") || access.can("transfers.receive");
  return (
    <>
      <PageHeader
        title={t.titles.transferSlip}
        actions={
          <>
            {actions.receive && access.can("transfers.receive") ? (
              <LinkButton to={`/app/transfers/${slip.id}/receive`} variant="primary">
                {r.receive}
              </LinkButton>
            ) : null}
            {actions.returnToOtp && access.can("transfers.create") ? (
              <LinkButton to={`/app/transfers/${slip.id}/return`} variant="primary">
                {r.returnToOtp}
              </LinkButton>
            ) : null}
            {actions.arrival && canOutcome ? (
              <Button variant="primary" onClick={() => setOutcome("arrival")}>
                {r.outcomes.arrival}
              </Button>
            ) : null}
            {actions.notArrived && canOutcome ? <Button onClick={() => setOutcome("not_arrived")}>{r.outcomes.not_arrived}</Button> : null}
            {actions.death && canOutcome ? <Button onClick={() => setOutcome("death")}>{r.outcomes.death}</Button> : null}
            {actions.cancel && access.can("transfers.record_outcome") ? <Button onClick={() => setOutcome("cancel")}>{r.outcomes.cancel}</Button> : null}
            {access.can("transfers.correct") ? <LinkButton to={`/app/transfers/${slip.id}/correct`}>{t.correction.correct}</LinkButton> : null}
          </>
        }
      >
        <p className="text-lg text-slate-800">{fullName(slip.child)}</p>
        <p className="mt-1 inline-block rounded-full border border-slate-400 px-3 py-0.5 text-sm font-semibold">{r.status[slip.status] ?? slip.status}</p>
      </PageHeader>
      <div className="flex flex-col gap-4">
        {slip.hints.length > 0 ? (
          <Alert tone="neutral" title={r.hints}>
            <ul className="flex flex-col gap-1">
              {slip.hints.map((hint) => (
                <li key={hint.code}>{hint.message}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Section title={r.sectionTransfer}>
            <DataList
              items={[
                { term: r.movement, value: `${componentName(slip.from_component_code)} → ${componentName(slip.to_component_code)}` },
                { term: r.from, value: slip.origin.name },
                { term: r.to, value: slip.destination ? `${slip.destination.name}${slip.destination.registered ? "" : ` (${r.notInSystem})`}` : "" },
                { term: r.date, value: formatDate(slip.transfer_date) },
                { term: r.daysSinceLabel, value: slip.days_since_transfer !== null ? String(slip.days_since_transfer) : "" },
                { term: r.outcomeDate, value: formatDate(slip.outcome_date) },
                { term: r.reasons, value: slip.reasons.map((reason) => reason.label).join(", ") },
                { term: r.otherReason, value: slip.other_reason_as_recorded ?? "" },
                ...(slip.status === "refused" ? [{ term: r.refusalReason, value: slip.refusal_reason_as_recorded ?? "" }] : []),
                ...(slip.status === "cancelled" ? [{ term: r.cancelReason, value: slip.cancellation_reason_as_recorded ?? "" }] : []),
              ]}
            />
          </Section>
          <Section title={r.childSection}>
            <DataList
              items={[
                { term: t.patients.sex, value: slip.child.sex?.label ?? "" },
                { term: t.patients.dateOfBirth, value: formatDate(slip.child.date_of_birth) },
                { term: t.admission.ageMonths, value: slip.child.age_months_at_otp_admission !== null ? t.otp.ageAtAdmission(slip.child.age_months_at_otp_admission) : "" },
                { term: t.admission.registrationNumber, value: slip.otp_registration_number ?? "" },
                { term: t.admission.date, value: formatDate(slip.otp_admission_date) },
              ]}
            />
          </Section>
          <Section title={r.sectionCondition}>
            <Condition slip={slip} />
          </Section>
          <Section title={r.sectionTreatment}>
            <DataList
              items={[
                { term: r.treatmentGiven, value: slip.treatment_given_as_recorded ?? "" },
                { term: r.comments, value: slip.comments_as_recorded ?? "" },
                { term: r.transport, value: slip.transport_as_recorded ?? "" },
                { term: r.called, value: slip.receiving_facility_called === true ? t.app.yes : slip.receiving_facility_called === false ? t.app.no : "" },
              ]}
            />
            {slip.routine_medicines.length > 0 ? (
              <>
                <h3 className="mt-3 font-semibold">{r.medicines}</h3>
                <ul className="list-disc pl-6">
                  {slip.routine_medicines.map((medicine, index) => (
                    <li key={index}>
                      {medicine.medication.label}, {formatDate(medicine.given_on)}
                      {medicine.dosage_as_recorded ? ` · ${medicine.dosage_as_recorded}` : ""}
                    </li>
                  ))}
                </ul>
              </>
            ) : null}
          </Section>
        </div>
        {slip.parent_transfer_id ? (
          <p>
            <Link to={`/app/transfers/${slip.parent_transfer_id}`} className="text-brand-800 underline">
              {r.openParent}
            </Link>
          </p>
        ) : null}
        <p className="text-xs text-slate-600">{formatTimestamp(slip.updated_at)}</p>
      </div>
      <OutcomeDialog slip={slip} outcome={outcome} onClose={() => setOutcome(null)} />
    </>
  );
}

/** TRF-03: from stabilisation care back to OTP, under an arrived referral. */
export function ReturnToOtpPage() {
  const { transferId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const parent = useQuery({ queryKey: ["transfer", transferId], queryFn: () => getTransfer(transferId), staleTime: Infinity });
  const guidance = useGuidance();
  const allowLeaveRef = useLeaveAllowed();
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (values: TransferValues) => recordReturnToOtp(transferId, toTransferRequest(values, "return_to_otp") as never),
    onSuccess: async (slip) => {
      allowLeaveRef.current = true;
      await queryClient.invalidateQueries({ queryKey: ["transfers"] });
      await queryClient.invalidateQueries({ queryKey: ["home"] });
      queryClient.setQueryData(["transfer", slip.id], slip);
      navigate(`/app/transfers/${slip.id}`);
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  if (parent.isPending) return <LoadingState />;
  if (parent.isError) return <ErrorState error={parent.error} onRetry={() => void parent.refetch()} />;
  return (
    <>
      <PageHeader title={t.titles.returnToOtp}>
        <p className="text-lg text-slate-800">{fullName(parent.data.child)}</p>
      </PageHeader>
      <TransferForm
        movement="return_to_otp"
        reasonSet={REASON_SET.return_to_otp}
        initial={emptyTransfer()}
        submitLabel={r.saveReturn}
        state={saveState(mutation)}
        error={error}
        allowLeave={allowLeaveRef}
        aside={<GuidancePanel title={r.guidance} query={guidance} />}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(values);
        }}
        onCancel={() => navigate(`/app/transfers/${transferId}`)}
      />
    </>
  );
}

/** TRF-04: correct a slip. */
export function TransferCorrectPage() {
  const { transferId = "" } = useParams();
  const query = useQuery({ queryKey: ["transfer", transferId], queryFn: () => getTransfer(transferId), staleTime: Infinity });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <CorrectSlip slip={query.data} />;
}

function CorrectSlip({ slip }: { slip: TransferSlip }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const facilities = useFacilities();
  const reasons = useReferenceSet(reasonSetOf(slip) ?? "");
  const oedema = useReferenceSet("ng_otp_oedema_grade");
  const rutf = useReferenceSet("ng_otp_rutf_test");
  const correction = useCorrection<TransferSlip, Record<string, unknown>>({
    record: slip,
    toRequest: (latest) => toTransferCorrection(fromSlip(latest), latest),
    reload: () => getTransfer(slip.id),
    send: (body) => correctTransfer(slip.id, body as unknown as TransferCorrection),
    onSaved: async (saved) => {
      queryClient.setQueryData(["transfer", slip.id], saved);
      await queryClient.invalidateQueries({ queryKey: ["transfers"] });
      await queryClient.invalidateQueries({ queryKey: ["otp"] });
      navigate(`/app/transfers/${slip.id}`);
    },
  });
  const names = Object.fromEntries(
    [...(reasons.data ?? []), ...(oedema.data ?? []), ...(rutf.data ?? []), ...(facilities.data?.items ?? []).map((site) => ({ code: site.id, label: site.name }))].map((item) => [item.code, item.label]),
  );
  return (
    <>
      <PageHeader title={t.titles.transferCorrect}>
        <p className="text-lg text-slate-800">{fullName(slip.child)}</p>
      </PageHeader>
      <TransferForm
        movement="correction"
        reasonSet={reasonSetOf(slip)}
        status={slip.status}
        initial={fromSlip(slip)}
        submitLabel={t.correction.save}
        state={correction.state}
        error={correction.error}
        nothingChanged={correction.nothingChanged}
        onSubmit={(values) => correction.submit(toTransferCorrection(values, slip))}
        onCancel={() => navigate(`/app/transfers/${slip.id}`)}
      />
      <ConflictReview
        conflict={correction.conflict}
        label={(key) => TRANSFER_LABELS[key as string] ?? String(key)}
        describe={(_key, value) => describeValue(value, names)}
        onResolve={(keep) => void correction.resolve(keep)}
        onCancel={correction.cancelConflict}
      />
    </>
  );
}
