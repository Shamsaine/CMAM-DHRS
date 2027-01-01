import { usePageTitle } from "../../components/Layout";
import { Alert } from "../../components/Feedback";
import { useSession } from "../../app/useSession";
import { t } from "../../text/en";
import { LoginForm } from "./LoginForm";

/** AUTH-01 */
export function LoginPage() {
  usePageTitle(t.titles.login);
  const session = useSession();
  return (
    <main id="main" className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-4 py-10">
      <div>
        <p className="text-sm font-semibold uppercase tracking-wide text-brand-800">{t.app.name}</p>
        <h1 className="text-2xl font-bold">{t.login.heading}</h1>
      </div>
      {session.notice === "elsewhere" ? <Alert tone="info" title={t.session.signedOutElsewhere} role="status" /> : null}
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <LoginForm />
      </div>
    </main>
  );
}
