import { useState } from "react";
import { useForm } from "react-hook-form";
import { isApiError, type ApiError } from "../../api/errors";
import { signIn } from "../../api/session";
import { Alert } from "../../components/Feedback";
import { Button } from "../../components/Button";
import { Field } from "../../components/Field";
import { TextInput } from "../../components/inputs";
import { t } from "../../text/en";

interface Values {
  email: string;
  password: string;
}

function loginMessage(error: ApiError): string {
  if (error.kind === "rate_limited") {
    const minutes = Math.max(1, Math.ceil((error.retryAfterSeconds ?? 60) / 60));
    return t.login.rateLimited(minutes);
  }
  if (error.code === "AUTH_UNAVAILABLE" || error.status === 503) return t.login.unavailable;
  if (error.kind === "offline" || error.kind === "timeout") return t.errors.offline;
  if (error.code === "AUTH_CSRF_REJECTED") return t.errors.codes.AUTH_CSRF_REJECTED as string;
  if (error.status === 401 || error.status === 403 || error.kind === "invalid") return t.login.wrongDetails;
  return t.errors.server;
}

/** The password is held by the form only while typing; it is never stored or logged. */
export function LoginForm({ onSignedIn }: { onSignedIn?: (result: "same" | "other") => void }) {
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const {
    register,
    handleSubmit,
    resetField,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ defaultValues: { email: "", password: "" } });

  const submit = handleSubmit(async (values) => {
    setError(null);
    try {
      const result = await signIn(values.email.trim(), values.password);
      resetField("password");
      onSignedIn?.(result);
    } catch (caught) {
      resetField("password");
      setError(isApiError(caught) ? caught : null);
    }
  });

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      {error ? <Alert tone="error" title={loginMessage(error)} focus role="alert" /> : null}
      <Field label={t.login.email} error={errors.email?.message}>
        {({ id, describedBy, invalid }) => (
          <TextInput
            id={id}
            type="email"
            autoComplete="username"
            describedBy={describedBy}
            invalid={invalid}
            {...register("email", { required: t.errors.field.required })}
          />
        )}
      </Field>
      <Field label={t.login.password} error={errors.password?.message}>
        {({ id, describedBy, invalid }) => (
          <TextInput
            id={id}
            type={showPassword ? "text" : "password"}
            autoComplete="current-password"
            describedBy={describedBy}
            invalid={invalid}
            {...register("password", { required: t.errors.field.required })}
          />
        )}
      </Field>
      <label className="flex min-h-11 items-center gap-3">
        <input
          type="checkbox"
          className="h-5 w-5 accent-brand-700"
          checked={showPassword}
          onChange={(event) => setShowPassword(event.target.checked)}
        />
        {t.login.showPassword}
      </label>
      <Button type="submit" variant="primary" disabled={isSubmitting}>
        {isSubmitting ? t.login.submitting : t.login.submit}
      </Button>
    </form>
  );
}
