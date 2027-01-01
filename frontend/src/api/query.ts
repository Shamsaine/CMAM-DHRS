// Query string building. OpenAPI describes list filters as one object parameter named "filters",
// but the server reads them flat (?service_location_id=...&page=1). Every request goes through this.

type Primitive = string | number | boolean;

function append(params: URLSearchParams, key: string, value: unknown): void {
  if (value === null || value === undefined || value === "") return;
  if (Array.isArray(value)) {
    for (const item of value) append(params, key, item);
    return;
  }
  if (typeof value === "object") {
    for (const [inner, innerValue] of Object.entries(value as Record<string, unknown>)) {
      append(params, inner, innerValue);
    }
    return;
  }
  params.append(key, String(value as Primitive));
}

export function flattenQuery(query: Record<string, unknown> | undefined): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) append(params, key, value);
  return params.toString();
}
