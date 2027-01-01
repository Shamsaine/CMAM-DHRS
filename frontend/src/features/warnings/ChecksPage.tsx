import { useParams } from "react-router";
import { LinkButton } from "../../components/Button";
import { PageHeader } from "../../components/Layout";
import { t } from "../../text/en";
import { ChecksPanel } from "./ChecksPanel";

/** WRN-01 on its own page. */
export function ChecksPage() {
  const { admissionId = "" } = useParams();
  return (
    <>
      <PageHeader title={t.titles.checks} actions={<LinkButton to={`/app/otp/${admissionId}`}>{t.app.back}</LinkButton>} />
      <ChecksPanel admissionId={admissionId} />
    </>
  );
}
