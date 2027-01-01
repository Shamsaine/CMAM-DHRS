import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { ALL_SITES, readWorkingSite, writeWorkingSite } from "../../lib/device";

interface WorkingSite {
  /** A location id, or null for "All sites". */
  siteId: string | null;
  chosen: boolean;
  choose: (siteId: string | null) => void;
}

const Context = createContext<WorkingSite | null>(null);

export function WorkingSiteProvider({ children }: { children: ReactNode }) {
  const [stored, setStored] = useState<string | null>(() => readWorkingSite());
  const choose = useCallback((siteId: string | null) => {
    const value = siteId ?? ALL_SITES;
    writeWorkingSite(value);
    setStored(value);
  }, []);
  const value = useMemo<WorkingSite>(
    () => ({ siteId: stored && stored !== ALL_SITES ? stored : null, chosen: stored !== null, choose }),
    [stored, choose],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useWorkingSite(): WorkingSite {
  const value = useContext(Context);
  if (!value) throw new Error("WorkingSiteProvider is missing");
  return value;
}
