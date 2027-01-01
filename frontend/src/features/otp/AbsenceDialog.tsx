import { useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { Button, SaveButton } from "../../components/Button";
import { saveState } from "../../api/saveState";
import { refreshOtpRecord } from "./refresh";
import { Dialog } from "../../components/Dialog";
import { ServerError } from "../../components/Feedback";
import { Field } from "../../components/Field";
import { DateInput, NumberInput } from "../../components/inputs";
import { utcToday } from "../../lib/dates";
import { integer } from "../../lib/forms";
import { t } from "../../text/en";
import { rules } from "../shared/formRules";
import { recordAbsence, type Visit } from "./api";

interface Values {
  absence_date: string;
  visit_number: string;
}

export function toAbsenceCreate(values: Values) {
  return { absence_date: values.absence_date, visit_number: integer(values.visit_number) };
}

/** ABS-01 */
export function AbsenceDialog({
  admissionId,
  visits,
  open,
  onClose,
  onSaved,
}: {
  admissionId: string;
  visits: Visit[];
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<ApiError | null>(null);
  const { register, handleSubmit, getValues, reset, formState } = useForm<Values>({
    defaultValues: { absence_date: utcToday(), visit_number: "" },
  });
  const mutation = useMutation({
    mutationFn: (values: Values) => recordAbsence(admissionId, toAbsenceCreate(values)),
    onSuccess: async () => {
      reset({ absence_date: utcToday(), visit_number: "" });
      await refreshOtpRecord(queryClient, admissionId);
      onSaved();
    },
    onError: async (caught) => {
      const apiError = asApiError(caught);
      setError(apiError);
      if (apiError.unconfirmed) await queryClient.invalidateQueries({ queryKey: ["otp", admissionId] });
    },
  });
  const taken = error?.code === "OTP_VISIT_DATE_TAKEN" ? visits.find((visit) => visit.visit_date === getValues("absence_date")) : undefined;
  return (
    <Dialog open={open} title={t.absence.heading} onClose={onClose}>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={handleSubmit((values) => {
          if (mutation.isPending) return;
          setError(null);
          mutation.mutate(values);
        })}
      >
        {error ? <ServerError error={error} /> : null}
        {taken ? (
          <Link to={`/app/otp/${admissionId}/visits/${taken.id}`} className="text-brand-800 underline">
            {t.absence.openExisting}
          </Link>
        ) : null}
        <Field label={t.absence.date} error={formState.errors.absence_date?.message}>
          {({ id, describedBy, invalid }) => (
            <DateInput id={id} max={utcToday()} describedBy={describedBy} invalid={invalid} {...register("absence_date", { validate: rules.pastDate(true) })} />
          )}
        </Field>
        <Field label={t.absence.number} optional error={formState.errors.visit_number?.message}>
          {({ id, describedBy, invalid }) => <NumberInput id={id} describedBy={describedBy} invalid={invalid} {...register("visit_number", { validate: rules.integer })} />}
        </Field>
        <div className="flex flex-wrap gap-2">
          <SaveButton state={saveState(mutation)} label={t.absence.submit} />
          <Button onClick={onClose}>{t.app.cancel}</Button>
        </div>
      </form>
    </Dialog>
  );
}
