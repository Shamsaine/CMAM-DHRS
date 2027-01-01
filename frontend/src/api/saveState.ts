import { isApiError } from "./errors";

/**
 * Every state a save can be in, named in one place. Work kept on the device for later sending
 * would add one more state here ("waiting to send") without changing the screens.
 */
export const SAVE_STATES = ["idle", "saving", "saved", "not_confirmed", "refused"] as const;
export type SaveState = (typeof SAVE_STATES)[number];

interface MutationLike {
  isPending: boolean;
  isSuccess: boolean;
  isError: boolean;
  error: unknown;
}

/** Saving, saved, not confirmed (the connection was lost: it may or may not be saved) or refused. */
export function saveState(mutation: MutationLike): SaveState {
  if (mutation.isPending) return "saving";
  if (mutation.isSuccess) return "saved";
  if (mutation.isError) return isApiError(mutation.error) && mutation.error.unconfirmed ? "not_confirmed" : "refused";
  return "idle";
}
