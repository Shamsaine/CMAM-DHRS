import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { api, unwrap } from "../api/client";
import { signOut } from "../api/session";
import { Button } from "../components/Button";
import { Alert } from "../components/Feedback";
import { inputClass } from "../components/Field";
import { useAccess } from "../features/shared/access";
import { useWorkingSite } from "../features/shared/workingSite";
import { t } from "../text/en";
import { useSession } from "./useSession";

interface NavItem {
  to: string;
  label: string;
  icon: string;
  permission?: string;
  phone?: boolean;
  end?: boolean;
}

const items: NavItem[] = [
  { to: "/app", label: t.nav.home, icon: "⌂", phone: true, end: true },
  { to: "/app/patients", label: t.nav.patients, icon: "☺", permission: "patients.read", phone: true },
  { to: "/app/follow-up", label: t.nav.followUp, icon: "↻", permission: "otp.admissions.read", phone: true },
  { to: "/app/transfers", label: t.nav.transfers, icon: "⇄", permission: "transfers.read", phone: true },
  { to: "/app/defaulters", label: t.nav.defaulters, icon: "?", permission: "otp.exits.read" },
  { to: "/app/reports", label: t.nav.reports, icon: "▤", permission: "reports.read" },
  { to: "/app/sites", label: t.nav.sites, icon: "▦", permission: "locations.read" },
];

export function useFacilities() {
  return useQuery({
    queryKey: ["locations", "facilities"],
    queryFn: () => unwrap(api.GET("/api/v1/locations", { params: { query: { type: "facility", page_size: 100 } } })),
  });
}

function WorkingAt() {
  const id = useId();
  const { siteId, choose } = useWorkingSite();
  const facilities = useFacilities();
  return (
    <div className="flex min-w-0 items-center gap-2">
      <label htmlFor={id} className="shrink-0 text-sm font-semibold text-slate-800">
        {t.nav.workingAt}
      </label>
      <select
        id={id}
        className={`${inputClass} max-w-56 py-1`}
        value={siteId ?? ""}
        onChange={(event) => choose(event.target.value || null)}
      >
        <option value="">{t.nav.allSites}</option>
        {(facilities.data?.items ?? [])
          .filter((site) => site.is_active)
          .map((site) => (
            <option key={site.id} value={site.id}>
              {site.name}
            </option>
          ))}
      </select>
    </div>
  );
}

function AccountActions({ onDone }: { onDone?: () => void }) {
  const navigate = useNavigate();
  const [failed, setFailed] = useState(false);
  async function leave(everywhere: boolean) {
    const reached = await signOut(everywhere);
    setFailed(!reached);
    onDone?.();
    navigate("/login", { replace: true });
  }
  return (
    <div className="flex flex-col gap-1">
      <NavLink to="/app/profile" className="rounded-lg px-3 py-2 hover:bg-slate-100" onClick={onDone}>
        {t.nav.changePassword}
      </NavLink>
      <NavLink to="/app/in-development" className="rounded-lg px-3 py-2 hover:bg-slate-100" onClick={onDone}>
        {t.nav.inDevelopment}
      </NavLink>
      <button type="button" className="min-h-11 rounded-lg px-3 py-2 text-left hover:bg-slate-100" onClick={() => void leave(false)}>
        {t.nav.signOut}
      </button>
      <button type="button" className="min-h-11 rounded-lg px-3 py-2 text-left hover:bg-slate-100" onClick={() => void leave(true)}>
        {t.nav.signOutEverywhere}
      </button>
      {failed ? <p className="text-sm text-slate-700">{t.session.signOutFailed}</p> : null}
    </div>
  );
}

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `flex min-h-11 items-center gap-3 rounded-lg px-3 py-2 ${
    isActive ? "bg-brand-100 font-semibold text-brand-900" : "text-slate-800 hover:bg-slate-100"
  }`;

export function AppLayout() {
  const session = useSession();
  const access = useAccess();
  const location = useLocation();
  // The "More" menu belongs to the page it was opened on; moving to another page closes it.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const moreOpen = openOn === location.pathname;
  const setMoreOpen = (open: boolean | ((was: boolean) => boolean)) =>
    setOpenOn((typeof open === "function" ? open(moreOpen) : open) ? location.pathname : null);
  const visible = items.filter((item) => !item.permission || !access.data || access.can(item.permission));
  const phoneItems = visible.filter((item) => item.phone);
  const moreItems = visible.filter((item) => !item.phone);

  return (
    <div className="min-h-screen md:flex">
      <a href="#main" className="print:hidden sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:p-2">
        {t.app.skipToContent}
      </a>
      <aside className="hidden print:hidden w-60 shrink-0 flex-col gap-4 border-r border-slate-200 bg-white p-4 md:flex">
        <p className="px-3 text-lg font-bold text-brand-900">{t.app.name}</p>
        <nav aria-label={t.nav.label} className="flex flex-col gap-1">
          {visible.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className={linkClass}>
              <span aria-hidden="true" className="w-5 text-center">
                {item.icon}
              </span>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto border-t border-slate-200 pt-3">
          <p className="px-3 text-sm text-slate-700">{session.account?.email}</p>
          <AccountActions />
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-2 print:hidden border-b border-slate-200 bg-white px-4 py-2">
          <p className="text-lg font-bold text-brand-900 md:hidden">{t.app.name}</p>
          <WorkingAt />
        </header>
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 pb-28 pt-4 md:pb-10 print:max-w-none print:p-0">
          {session.notice === "other_account" ? (
            <div className="mb-4">
              <Alert tone="info" title={t.login.otherAccount} role="status" />
            </div>
          ) : null}
          <Outlet />
        </main>
      </div>
      <nav aria-label={t.nav.label} className="print:hidden fixed inset-x-0 bottom-0 z-20 border-t border-slate-200 bg-white md:hidden">
        <ul className="grid grid-cols-5">
          {phoneItems.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex min-h-14 flex-col items-center justify-center text-xs ${isActive ? "font-bold text-brand-800" : "text-slate-700"}`
                }
              >
                <span aria-hidden="true" className="text-lg leading-none">
                  {item.icon}
                </span>
                {item.label}
              </NavLink>
            </li>
          ))}
          <li>
            <button
              type="button"
              aria-expanded={moreOpen}
              aria-controls="more-menu"
              className="flex min-h-14 w-full flex-col items-center justify-center text-xs text-slate-700"
              onClick={() => setMoreOpen((open) => !open)}
            >
              <span aria-hidden="true" className="text-lg leading-none">
                ≡
              </span>
              {t.nav.more}
            </button>
          </li>
        </ul>
        {moreOpen ? (
          <div id="more-menu" className="absolute inset-x-0 bottom-14 max-h-[70vh] overflow-y-auto border-t border-slate-200 bg-white p-3 shadow-lg">
            <div className="flex flex-col gap-1">
              {moreItems.map((item) => (
                <NavLink key={item.to} to={item.to} className={linkClass}>
                  {item.label}
                </NavLink>
              ))}
            </div>
            <p className="mt-3 px-3 text-sm text-slate-700">{session.account?.email}</p>
            <AccountActions onDone={() => setMoreOpen(false)} />
            <Button variant="quiet" className="mt-2 w-full" onClick={() => setMoreOpen(false)}>
              {t.app.close}
            </Button>
          </div>
        ) : null}
      </nav>
    </div>
  );
}
