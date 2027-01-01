// PAT-05: correct the child's identity. Only the changed fields are sent.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { ErrorState, LoadingState } from "../../components/Feedback";
import { PageHeader } from "../../components/Layout";
import { useLeaveAllowed } from "../../components/UnsavedChanges";
import { t } from "../../text/en";
import { changedFields } from "../../lib/forms";
import { fromRecord, toRequest, type FieldSpec, type FormValues } from "../shared/fields";
import { SpecForm } from "../shared/SpecForm";
import { getPatient, updatePatient, type PatientDetail, type PatientPatch } from "./api";

export const IDENTITY_SPECS: FieldSpec[] = [
  { name: "first_name", kind: "text", label: t.register.firstName, maxLength: 100, required: true },
  { name: "middle_name", kind: "text", label: t.register.middleName, maxLength: 100 },
  { name: "last_name", kind: "text", label: t.register.lastName, maxLength: 100, required: true },
  { name: "sex_code", kind: "choice", label: t.register.sex, set: "sex", recordKey: "sex" },
  { name: "date_of_birth", kind: "date", label: t.register.dateOfBirth, hint: t.register.dobHelp },
];

/** The PATCH body: only what changed. Blank clears an optional field (null). */
export function toPatientPatch(values: FormValues, current: PatientDetail): PatientPatch {
  const next = toRequest(IDENTITY_SPECS, values);
  const before = toRequest(IDENTITY_SPECS, fromRecord(IDENTITY_SPECS, current as unknown as Record<string, unknown>));
  return changedFields(next, before) as PatientPatch;
}

export function PatientEditPage() {
  const { patientId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const patient = useQuery({ queryKey: ["patients", patientId], queryFn: () => getPatient(patientId) });
  const allowLeaveRef = useLeaveAllowed();
  const [error, setError] = useState<ApiError | null>(null);
  const [nothing, setNothing] = useState(false);
  const mutation = useMutation({
    mutationFn: (body: PatientPatch) => updatePatient(patientId, body),
    onSuccess: async (saved) => {
      allowLeaveRef.current = true;
      queryClient.setQueryData(["patients", patientId], saved);
      await queryClient.invalidateQueries({ queryKey: ["patients"] });
      await queryClient.invalidateQueries({ queryKey: ["otp"] });
      navigate(`/app/patients/${patientId}`);
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  if (patient.isPending) return <LoadingState />;
  if (patient.isError) return <ErrorState error={patient.error} onRetry={() => void patient.refetch()} />;
  return (
    <>
      <PageHeader title={t.titles.patientEdit} />
      <SpecForm
        sections={[{ specs: IDENTITY_SPECS }]}
        initial={fromRecord(IDENTITY_SPECS, patient.data as unknown as Record<string, unknown>)}
        submitLabel={t.correction.save}
        state={saveState(mutation)}
        error={error}
        nothingChanged={nothing}
        allowLeave={allowLeaveRef}
        onSubmit={(values) => {
          if (mutation.isPending) return;
          setError(null);
          const body = toPatientPatch(values, patient.data);
          if (Object.keys(body).length === 0) {
            setNothing(true);
            return;
          }
          setNothing(false);
          mutation.mutate(body);
        }}
        onCancel={() => navigate(`/app/patients/${patientId}`)}
      />
    </>
  );
}
