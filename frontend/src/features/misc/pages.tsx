import { LinkButton } from "../../components/Button";
import { Alert } from "../../components/Feedback";
import { PageHeader, Section } from "../../components/Layout";
import { t } from "../../text/en";

/** DEV-01 (P55) */
export function InDevelopmentPage() {
  return (
    <>
      <PageHeader title={t.inDevelopment.heading}>
        <p className="text-slate-700">{t.inDevelopment.intro}</p>
      </PageHeader>
      <Section>
        <ul className="list-disc pl-6">
          {t.inDevelopment.items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </Section>
    </>
  );
}

/** ERR-01 */
export function NotFoundPage() {
  return (
    <>
      <PageHeader title={t.titles.notFound} />
      <Alert tone="neutral" title={t.states.notFound}>
        <LinkButton to="/app" className="mt-2">
          {t.nav.home}
        </LinkButton>
      </Alert>
    </>
  );
}
