import type { components } from "../api/schema";

type AccessView = components["schemas"]["AccessView"];

/** A permission counts when it is held globally or in any location scope. The server still decides. */
export function hasPermission(access: AccessView | undefined, code: string): boolean {
  if (!access) return false;
  if (access.permissions.includes(code)) return true;
  return (access.location_scopes ?? []).some((scope) => scope.permissions.includes(code));
}
