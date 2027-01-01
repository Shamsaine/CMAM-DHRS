import { useEffect, useRef, type ReactNode } from "react";
import type { ApiError } from "../api/errors";
import { t } from "../text/en";
import { Button } from "./Button";
import { errorSentence } from "./messages";

type Tone = "info" | "success" | "attention" | "error" | "neutral";

const tones: Record<Tone, { box: string; icon: string; word: string }> = {
  info: { box: "border-info-700 bg-info-50 text-info-800", icon: "ℹ", word: "Information" },
  success: { box: "border-ok-800 bg-ok-50 text-ok-800", icon: "✓", word: "Done" },
  attention: { box: "border-attention-300 bg-attention-50 text-attention-900", icon: "!", word: "Attention" },
  error: { box: "border-danger-700 bg-danger-50 text-danger-800", icon: "✕", word: "Problem" },
  neutral: { box: "border-slate-300 bg-white text-slate-900", icon: "•", word: "Note" },
};

export function Alert({
  tone = "info",
  title,
  children,
  focus = false,
  role,
}: {
  tone?: Tone;
  title?: ReactNode;
  children?: ReactNode;
  focus?: boolean;
  role?: "alert" | "status";
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focus) ref.current?.focus();
  }, [focus]);
  const style = tones[tone];
  return (
    <div ref={ref} tabIndex={focus ? -1 : undefined} role={role} className={`rounded-lg border-l-4 p-4 ${style.box}`}>
      <p className="flex items-start gap-2 font-semibold">
        <span aria-hidden="true">{style.icon}</span>
        <span className="sr-only">{style.word}: </span>
        <span>{title}</span>
      </p>
      {children ? <div className="mt-2 text-slate-900">{children}</div> : null}
    </div>
  );
}

export function ServerError({ error, focus = true }: { error: ApiError; focus?: boolean }) {
  return (
    <Alert tone={error.unconfirmed ? "attention" : "error"} title={errorSentence(error)} focus={focus} role="alert">
      {error.requestId ? (
        <p className="text-xs text-slate-600">
          {t.app.requestId}: {error.requestId}
        </p>
      ) : null}
    </Alert>
  );
}

export function LoadingState({ label = t.app.loading }: { label?: string }) {
  return (
    <p role="status" className="flex items-center gap-2 py-6 text-slate-700">
      <span aria-hidden="true" className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-slate-400 border-t-transparent" />
      {label}
    </p>
  );
}

/** Empty: nothing recorded. Looks different from a failure on purpose. */
export function EmptyState({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-dashed border-slate-400 bg-white p-4 text-slate-700">{children}</p>;
}

/** Failed to load: a red-edged box with the reason and a retry. */
export function ErrorState({
  error,
  onRetry,
  title = t.errors.loadFailed,
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}) {
  const apiError = error as ApiError;
  if (apiError?.kind === "forbidden") return <Alert tone="neutral" title={t.states.notAllowed} />;
  if (apiError?.kind === "not_found") return <Alert tone="neutral" title={t.errors.notFound} />;
  return (
    <Alert tone="error" title={title} role="alert">
      <p>{apiError?.kind ? errorSentence(apiError) : t.errors.unknown}</p>
      {apiError?.requestId ? (
        <p className="text-xs text-slate-600">
          {t.app.requestId}: {apiError.requestId}
        </p>
      ) : null}
      {onRetry ? (
        <Button className="mt-3" onClick={onRetry}>
          {t.app.retry}
        </Button>
      ) : null}
    </Alert>
  );
}
