// PRF-01: the account. Change password (it ends every session), sign out, sign out everywhere.
// Passwords are held by the form only while typing; never stored, logged or put in a message.
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { api, unwrap } from "../../api/client";
import { asApiError, type ApiError } from "../../api/errors";
import { signOut } from "../../api/session";
import { useSession } from "../../app/useSession";
import { Button } from "../../components/Button";
import { Alert, ServerError } from "../../components/Feedback";
import { Field } from "../../components/Field";
import { TextInput } from "../../components/inputs";
import { DataList, PageHeader, Section } from "../../components/Layout";
import { t } from "../../text/en";

const p = t.profile;

interface Values {
  current_password: string;
  new_password: string;
  confirm: string;
}

export function ProfilePage() {
  const session = useSession();
  const navigate = useNavigate();
  const [show, setShow] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const { register, handleSubmit, reset, getValues, formState } = useForm<Values>({ defaultValues: { current_password: "", new_password: "", confirm: "" } });
  const errors = formState.errors;
  const submit = handleSubmit(async (values) => {
    setError(null);
    try {
      await unwrap(api.POST("/api/v1/auth/change-password", { body: { current_password: values.current_password, new_password: values.new_password } }));
      reset();
      await signOut(false);
      navigate("/login", { replace: true });
    } catch (caught) {
      reset({ current_password: "", new_password: "", confirm: "" });
      setError(asApiError(caught));
    }
  });
  return (
    <>
      <PageHeader title={t.titles.profile} />
      <div className="flex flex-col gap-4">
        <Section>
          <DataList items={[{ term: t.login.email, value: session.account?.email ?? "" }]} />
        </Section>
        <Section title={p.changePassword}>
          <form noValidate className="flex max-w-lg flex-col gap-4" onSubmit={(event) => void submit(event)}>
            <Alert tone="info" title={p.endsSessions} />
            {error ? <ServerError error={error} /> : null}
            <Field label={p.current} error={errors.current_password?.message}>
              {({ id, describedBy, invalid }) => (
                <TextInput id={id} type={show ? "text" : "password"} autoComplete="current-password" describedBy={describedBy} invalid={invalid} maxLength={128} {...register("current_password", { required: t.errors.field.required })} />
              )}
            </Field>
            <Field label={p.next} hint={p.nextHint} error={errors.new_password?.message}>
              {({ id, describedBy, invalid }) => (
                <TextInput
                  id={id}
                  type={show ? "text" : "password"}
                  autoComplete="new-password"
                  describedBy={describedBy}
                  invalid={invalid}
                  maxLength={128}
                  {...register("new_password", { required: t.errors.field.required, minLength: { value: 15, message: p.tooShort } })}
                />
              )}
            </Field>
            <Field label={p.confirm} error={errors.confirm?.message}>
              {({ id, describedBy, invalid }) => (
                <TextInput
                  id={id}
                  type={show ? "text" : "password"}
                  autoComplete="new-password"
                  describedBy={describedBy}
                  invalid={invalid}
                  maxLength={128}
                  {...register("confirm", { validate: (value) => value === getValues("new_password") || p.mismatch })}
                />
              )}
            </Field>
            <label className="flex min-h-11 items-center gap-2">
              <input type="checkbox" className="h-5 w-5 accent-brand-700" checked={show} onChange={(event) => setShow(event.target.checked)} />
              {t.login.showPassword}
            </label>
            <div>
              <Button type="submit" variant="primary" disabled={formState.isSubmitting}>
                {formState.isSubmitting ? t.app.saving : p.submit}
              </Button>
            </div>
          </form>
        </Section>
      </div>
    </>
  );
}
