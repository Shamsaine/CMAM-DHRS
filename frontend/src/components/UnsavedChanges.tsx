import { useEffect, useRef, type RefObject } from "react";
import { useBeforeUnload, useBlocker } from "react-router";
import { t } from "../text/en";
import { Button } from "./Button";
import { Dialog } from "./Dialog";

/** A page sets this to true just before it moves on after saving, so the guard lets it pass. */
export function useLeaveAllowed(): RefObject<boolean> {
  return useRef(false);
}

/** Warns before unsaved work is left (P53). Nothing is stored. */
export function UnsavedChanges({ when, allowed }: { when: boolean; allowed?: RefObject<boolean> }) {
  const whenRef = useRef(when);
  useEffect(() => {
    whenRef.current = when;
  }, [when]);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      whenRef.current && !allowed?.current && currentLocation.pathname !== nextLocation.pathname,
  );
  useBeforeUnload((event) => {
    if (whenRef.current && !allowed?.current) event.preventDefault();
  });
  return (
    <Dialog open={blocker.state === "blocked"} title={t.forms.unsavedTitle} onClose={() => blocker.reset?.()}>
      <p>{t.forms.unsavedBody}</p>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" onClick={() => blocker.reset?.()}>
          {t.forms.stay}
        </Button>
        <Button variant="danger" onClick={() => blocker.proceed?.()}>
          {t.forms.leave}
        </Button>
      </div>
    </Dialog>
  );
}
