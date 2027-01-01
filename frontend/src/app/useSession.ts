import { useSyncExternalStore } from "react";
import { getSession, subscribe } from "../api/session";

export function useSession() {
  return useSyncExternalStore(subscribe, getSession, getSession);
}
