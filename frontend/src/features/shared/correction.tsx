// The "Correct" flow shared by every record that can be corrected.
// - The PATCH carries only the changed fields and the exact version string.
// - On a version conflict the current record is loaded and shown beside what the user typed; the
//   user decides field by field. Nothing is sent again until the user says so.
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState, type SaveState } from "../../api/saveState";
import { Button } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { conflictingKeys, correctionBody, isVersionConflict, resolvedBody, type RequestValues, type Versioned } from "../../lib/corrections";
import { t } from "../../text/en";

export type CorrectionBody<Req> = Partial<Req> & { expected_updated_at: string };

export interface CorrectionOptions<R extends Versioned, Req extends RequestValues> {
  record: R;
  toRequest: (record: R) => Req;
  reload: () => Promise<R>;
  send: (body: CorrectionBody<Req>) => Promise<R>;
  onSaved: (record: R) => void | Promise<void>;
}

export interface Conflict<R, Req> {
  latest: R;
  /** The latest record, in request form. */
  saved: Req;
  /** What the user changed. */
  mine: Partial<Req>;
  /** The changed fields whose saved value now differs from what the user typed. */
  keys: (keyof Req)[];
}

function withoutVersion<Req>(body: CorrectionBody<Req>): Partial<Req> {
  const changes: Record<string, unknown> = { ...body };
  delete changes.expected_updated_at;
  return changes as Partial<Req>;
}

export function useCorrection<R extends Versioned, Req extends RequestValues>(options: CorrectionOptions<R, Req>) {
  const [base, setBase] = useState<R>(options.record);
  const [conflict, setConflict] = useState<Conflict<R, Req> | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [nothingChanged, setNothingChanged] = useState(false);

  const mutation = useMutation({
    mutationFn: options.send,
    onSuccess: async (saved) => {
      setBase(saved);
      await options.onSaved(saved);
    },
    // The changes come from the body that was sent: state read here could be from an earlier render.
    onError: async (caught, body) => {
      const apiError = asApiError(caught);
      if (!isVersionConflict(apiError)) {
        setError(apiError);
        return;
      }
      try {
        const mine = withoutVersion(body);
        const latest = await options.reload();
        const saved = options.toRequest(latest);
        setConflict({ latest, saved, mine, keys: conflictingKeys(mine, saved) });
      } catch (reloadError) {
        setError(asApiError(reloadError));
      }
    },
  });

  function submit(next: Req) {
    if (mutation.isPending) return;
    setError(null);
    setNothingChanged(false);
    const body = correctionBody(next, options.toRequest(base), base.updated_at);
    if (!body) {
      setNothingChanged(true);
      return;
    }
    mutation.mutate(body);
  }

  async function resolve(keepMine: (keyof Req)[]) {
    if (!conflict || mutation.isPending) return;
    const body = resolvedBody(conflict.mine, conflict.saved, keepMine, conflict.latest.updated_at);
    setBase(conflict.latest);
    setConflict(null);
    if (!body) {
      await options.onSaved(conflict.latest);
      return;
    }
    mutation.mutate(body);
  }

  const state: SaveState = saveState(mutation);
  return { submit, resolve, conflict, error, nothingChanged, state, base, cancelConflict: () => setConflict(null) };
}

/** The conflict review: what the user typed beside what is saved now, one choice per field. */
export function ConflictReview<R, Req extends RequestValues>({
  conflict,
  label,
  describe,
  onResolve,
  onCancel,
}: {
  conflict: Conflict<R, Req> | null;
  label: (key: keyof Req) => string;
  describe: (key: keyof Req, value: unknown) => string;
  onResolve: (keepMine: (keyof Req)[]) => void;
  onCancel: () => void;
}) {
  return (
    <Dialog open={conflict !== null} title={t.correction.conflictHeading} onClose={onCancel}>
      {conflict ? <ConflictChoices conflict={conflict} label={label} describe={describe} onResolve={onResolve} onCancel={onCancel} /> : null}
    </Dialog>
  );
}

function ConflictChoices<R, Req extends RequestValues>({
  conflict,
  label,
  describe,
  onResolve,
  onCancel,
}: {
  conflict: Conflict<R, Req>;
  label: (key: keyof Req) => string;
  describe: (key: keyof Req, value: unknown) => string;
  onResolve: (keepMine: (keyof Req)[]) => void;
  onCancel: () => void;
}) {
  // Nothing is chosen for the user.
  const [choices, setChoices] = useState<Partial<Record<keyof Req, "mine" | "saved">>>({});
  const allChosen = conflict.keys.every((key) => choices[key]);
  return (
    <div className="flex flex-col gap-4">
      <p>{conflict.keys.length === 0 ? t.correction.conflictNoOverlap : t.correction.conflictIntro}</p>
      {conflict.keys.map((key) => {
        const name = `conflict-${String(key)}`;
        return (
          <fieldset key={String(key)} className="rounded-lg border border-slate-300 p-3">
            <legend className="px-1 font-semibold">{label(key)}</legend>
            <div className="flex flex-col gap-2">
              <label className="flex min-h-11 items-start gap-2">
                <input type="radio" name={name} className="mt-1 h-5 w-5 accent-brand-700" checked={choices[key] === "mine"} onChange={() => setChoices({ ...choices, [key]: "mine" })} />
                <span>
                  <span className="block text-sm text-slate-700">{t.correction.yours}</span>
                  <span className="font-semibold">{describe(key, conflict.mine[key])}</span>
                </span>
              </label>
              <label className="flex min-h-11 items-start gap-2">
                <input type="radio" name={name} className="mt-1 h-5 w-5 accent-brand-700" checked={choices[key] === "saved"} onChange={() => setChoices({ ...choices, [key]: "saved" })} />
                <span>
                  <span className="block text-sm text-slate-700">{t.correction.savedNow}</span>
                  <span className="font-semibold">{describe(key, conflict.saved[key])}</span>
                </span>
              </label>
            </div>
          </fieldset>
        );
      })}
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" disabled={!allChosen} onClick={() => onResolve(conflict.keys.filter((key) => choices[key] === "mine"))}>
          {conflict.keys.length === 0 ? t.correction.saveMine : t.correction.saveChoices}
        </Button>
        <Button onClick={onCancel}>{t.app.cancel}</Button>
      </div>
    </div>
  );
}

/** A plain description of a request value for the conflict review. */
export function describeValue(value: unknown, labels?: Record<string, string>): string {
  if (value === null || value === undefined || value === "") return t.app.notRecorded;
  if (value === true) return t.app.yes;
  if (value === false) return t.app.no;
  if (Array.isArray(value)) return value.length === 0 ? t.app.none : value.map((item) => describeValue(item, labels)).join(", ");
  if (typeof value === "string" && labels?.[value]) return labels[value] as string;
  return String(value);
}
