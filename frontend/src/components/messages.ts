import type { ApiError } from "../api/errors";
import { t } from "../text/en";

/** A plain sentence for an error: our text for its code, else the server's message, else its kind. */
export function errorSentence(error: ApiError): string {
  if (error.unconfirmed && (error.kind === "offline" || error.kind === "timeout")) return t.errors.notConfirmed;
  if (error.code && t.errors.codes[error.code]) return t.errors.codes[error.code] as string;
  if (error.serverMessage) return error.serverMessage;
  switch (error.kind) {
    case "offline":
      return t.errors.offline;
    case "timeout":
      return t.errors.timeout;
    case "unauthorised":
      return t.errors.unauthorised;
    case "forbidden":
      return t.errors.forbidden;
    case "not_found":
      return t.errors.notFound;
    case "conflict":
      return t.errors.conflict;
    case "invalid":
      return t.errors.invalid;
    case "rate_limited":
      return t.errors.rateLimited;
    default:
      return t.errors.server;
  }
}
