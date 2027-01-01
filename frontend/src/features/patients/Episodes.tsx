// CMAM episodes on the child record. An SFP enrollment is one plain line (P58). An episode may be
// closed only where the API allows it: open, with no active care.
import { useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { asApiError, type ApiError } from "../../api/errors";
import { saveState } from "../../api/saveState";
import { Button } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { EmptyState } from "../../components/Feedback";
import { formatDate, utcToday } from "../../lib/dates";
import { t } from "../../text/en";
import { useAccess } from "../shared/access";
import { SpecForm } from "../shared/SpecForm";
import { closeEpisode, type EpisodeDetail } from "./api";

const ep = t.episodes;

export function canClose(episode: Pick<EpisodeDetail, "status" | "active_enrollment_count">): boolean {
  return episode.status === "open" && (episode.active_enrollment_count ?? 0) === 0;
}

export function Episodes({ patientId, episodes }: { patientId: string; episodes: EpisodeDetail[] }) {
  const queryClient = useQueryClient();
  const access = useAccess();
  const [closing, setClosing] = useState<EpisodeDetail | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: ({ id, date }: { id: string; date: string }) => closeEpisode(id, date),
    onSuccess: async () => {
      setClosing(null);
      await queryClient.invalidateQueries({ queryKey: ["patients", patientId] });
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  if (episodes.length === 0) return <EmptyState>{ep.none}</EmptyState>;
  return (
    <>
      <ul className="flex flex-col gap-2">
        {episodes.map((episode) => (
          <li key={episode.id} className="rounded-lg border border-slate-200 p-3">
            <p className="font-semibold">
              {ep.opened(formatDate(episode.opened_on), episode.opened_location.name)}
              <span className="ml-2 rounded-full border border-slate-400 px-2 text-sm font-normal">{ep.status[episode.status]}</span>
            </p>
            {episode.closed_on ? <p className="text-sm text-slate-700">{ep.closedOn(formatDate(episode.closed_on))}</p> : null}
            <ul className="mt-1 text-sm text-slate-800">
              {(episode.enrollments ?? []).map((enrollment) => (
                <li key={enrollment.id}>
                  {enrollment.component_code === "supplementary_feeding"
                    ? t.patient.sfpLine
                    : `${enrollment.component_name}, ${enrollment.service_location.name}: ${formatDate(enrollment.enrolled_on)}${enrollment.ended_on ? ` – ${formatDate(enrollment.ended_on)}` : ""}`}
                </li>
              ))}
            </ul>
            {canClose(episode) && access.can("cmam.episodes.close") ? (
              <Button
                className="mt-2"
                onClick={() => {
                  setError(null);
                  setClosing(episode);
                }}
              >
                {ep.close}
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      <Dialog open={closing !== null} title={ep.close} onClose={() => setClosing(null)}>
        <p>{ep.closeIntro}</p>
        {closing ? (
          <SpecForm
            sections={[{ specs: [{ name: "closed_on", kind: "date", label: ep.closedOnLabel, required: true }] }]}
            initial={{ closed_on: utcToday() }}
            submitLabel={ep.closeSubmit}
            state={saveState(mutation)}
            error={error}
            onSubmit={(values) => !mutation.isPending && mutation.mutate({ id: closing.id, date: values.closed_on ?? "" })}
            onCancel={() => setClosing(null)}
          />
        ) : null}
      </Dialog>
    </>
  );
}
