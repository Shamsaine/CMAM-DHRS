import { useNavigate } from "react-router";
import { Dialog } from "../../components/Dialog";
import { t } from "../../text/en";
import { LoginForm } from "./LoginForm";

/**
 * The session ended while the user was working. The sign-in form opens over the page, which stays
 * mounted: what was typed is kept. The same account continues; another account starts at home.
 */
export function SessionDialog({ open }: { open: boolean }) {
  const navigate = useNavigate();
  return (
    <Dialog open={open} title={t.login.sessionEndedHeading} onClose={() => undefined} dismissable={false}>
      <p>{t.login.sessionEndedBody}</p>
      <LoginForm
        onSignedIn={(result) => {
          if (result === "other") navigate("/app", { replace: true });
        }}
      />
    </Dialog>
  );
}
