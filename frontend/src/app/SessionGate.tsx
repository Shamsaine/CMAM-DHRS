import { useEffect } from "react";
import { Navigate, Outlet, useLocation } from "react-router";
import { retryStart, startSession } from "../api/session";
import { Button } from "../components/Button";
import { Alert, LoadingState } from "../components/Feedback";
import { SessionDialog } from "../features/auth/SessionDialog";
import { t } from "../text/en";
import { useSession } from "./useSession";

export function SessionGate() {
  const session = useSession();
  const location = useLocation();
  useEffect(() => {
    void startSession();
  }, []);
  const inApp = location.pathname.startsWith("/app");

  if (session.status === "starting") {
    return (
      <main id="main" className="mx-auto max-w-md px-4 py-16">
        <LoadingState label={t.login.restoring} />
      </main>
    );
  }
  if (session.status === "unreachable") {
    return (
      <main id="main" className="mx-auto flex max-w-md flex-col gap-4 px-4 py-16">
        <Alert tone="error" title={t.login.restoreFailed} role="alert">
          <p>{t.errors.offline}</p>
        </Alert>
        <Button variant="primary" onClick={() => void retryStart()}>
          {t.app.retry}
        </Button>
      </main>
    );
  }
  if (session.status === "signed_out") {
    return inApp || location.pathname === "/" ? <Navigate to="/login" replace /> : <Outlet />;
  }
  if (!inApp) return <Navigate to="/app" replace />;
  return (
    <>
      <Outlet />
      <SessionDialog open={session.status === "ended"} />
    </>
  );
}
