import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMutation } from "../../lib/mutation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router";
import { asApiError, type ApiError } from "../../api/errors";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState, ServerError } from "../../components/Feedback";
import { Field } from "../../components/Field";
import { TextInput } from "../../components/inputs";
import { PageHeader, Section } from "../../components/Layout";
import { inputClass } from "../../components/Field";
import { text } from "../../lib/forms";
import { t } from "../../text/en";
import { useAccess } from "../shared/access";
import { addSite, getAncestors, getSite, listSites, renameSite, typesUnder, type Location, type LocationType } from "./api";

function AddSite({ parent, onDone }: { parent: Location | null; onDone: () => void }) {
  const queryClient = useQueryClient();
  const types = typesUnder(parent);
  const [error, setError] = useState<ApiError | null>(null);
  const { register, handleSubmit, reset, formState } = useForm<{ type: LocationType; name: string; code: string }>({
    defaultValues: { type: types[0], name: "", code: "" },
  });
  const mutation = useMutation({
    mutationFn: addSite,
    onSuccess: async () => {
      reset();
      await queryClient.invalidateQueries({ queryKey: ["locations"] });
      onDone();
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  const submit = handleSubmit((values) => {
    if (mutation.isPending) return;
    setError(null);
    mutation.mutate({ type: values.type, name: values.name.trim(), code: text(values.code), parent_id: parent?.id ?? null });
  });
  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-3">
      {error ? <ServerError error={error} /> : null}
      <Field label={t.sites.type}>
        {({ id }) => (
          <select id={id} className={inputClass} {...register("type")}>
            {types.map((type) => (
              <option key={type} value={type}>
                {t.sites.types[type]}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label={t.sites.name} error={formState.errors.name?.message}>
        {({ id, describedBy, invalid }) => (
          <TextInput
            id={id}
            describedBy={describedBy}
            invalid={invalid}
            maxLength={150}
            {...register("name", { validate: (v) => v.trim() !== "" || t.errors.field.required })}
          />
        )}
      </Field>
      <Field label={t.sites.code} optional>
        {({ id }) => <TextInput id={id} maxLength={100} {...register("code")} />}
      </Field>
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={mutation.isPending}>
          {mutation.isPending ? t.app.saving : t.sites.saveSite}
        </Button>
        <Button onClick={onDone}>{t.app.cancel}</Button>
      </div>
    </form>
  );
}

function SiteRow({ site, canManage }: { site: Location; canManage: boolean }) {
  const queryClient = useQueryClient();
  const [renaming, setRenaming] = useState(false);
  const [name, setName] = useState(site.name);
  const [error, setError] = useState<ApiError | null>(null);
  const mutation = useMutation({
    mutationFn: (value: string) => renameSite(site.id, value),
    onSuccess: async () => {
      setRenaming(false);
      await queryClient.invalidateQueries({ queryKey: ["locations"] });
    },
    onError: (caught) => setError(asApiError(caught)),
  });
  return (
    <li className="flex flex-col gap-2 border-b border-slate-200 py-3 last:border-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <span className="mr-2 rounded bg-slate-100 px-2 py-0.5 text-sm text-slate-800">{t.sites.types[site.type]}</span>
          {site.type === "facility" ? (
            <span className="font-semibold">{site.name}</span>
          ) : (
            <Link to={`/app/sites?in=${site.id}`} className="font-semibold text-brand-800 underline" aria-label={t.sites.open(site.name)}>
              {site.name}
            </Link>
          )}
          {site.code ? <span className="ml-2 text-sm text-slate-700">{site.code}</span> : null}
          {!site.is_active ? <span className="ml-2 text-sm font-semibold text-slate-700">({t.sites.inactive})</span> : null}
        </div>
        {canManage && !renaming ? (
          <Button variant="quiet" onClick={() => setRenaming(true)}>
            {t.sites.rename}
          </Button>
        ) : null}
      </div>
      {renaming ? (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (mutation.isPending || name.trim() === "") return;
            setError(null);
            mutation.mutate(name.trim());
          }}
        >
          {error ? <ServerError error={error} /> : null}
          <Field label={t.sites.name}>
            {({ id }) => <TextInput id={id} value={name} maxLength={150} onChange={(event) => setName(event.target.value)} />}
          </Field>
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={mutation.isPending}>
              {mutation.isPending ? t.app.saving : t.app.save}
            </Button>
            <Button onClick={() => setRenaming(false)}>{t.app.cancel}</Button>
          </div>
        </form>
      ) : null}
    </li>
  );
}

/** ALOC-01 */
export function SitesPage() {
  const [params] = useSearchParams();
  const parentId = params.get("in");
  const access = useAccess();
  const canManage = access.can("locations.manage");
  const [adding, setAdding] = useState(false);
  const parent = useQuery({ queryKey: ["locations", "one", parentId], queryFn: () => getSite(parentId as string), enabled: Boolean(parentId) });
  const trail = useQuery({ queryKey: ["locations", "ancestors", parentId], queryFn: () => getAncestors(parentId as string), enabled: Boolean(parentId) });
  const list = useQuery({ queryKey: ["locations", "children", parentId], queryFn: () => listSites(parentId) });
  const parentSite = parent.data ?? null;

  return (
    <>
      <PageHeader title={t.sites.heading}>
        <p className="text-slate-700">{t.sites.intro}</p>
      </PageHeader>
      <nav aria-label="Breadcrumb" className="mb-3 text-sm">
        <ol className="flex flex-wrap gap-1">
          <li>
            <Link to="/app/sites" className="text-brand-800 underline">
              {t.sites.top}
            </Link>
          </li>
          {(trail.data?.items ?? []).map((item) => (
            <li key={item.id}>
              <span aria-hidden="true"> › </span>
              <Link to={`/app/sites?in=${item.id}`} className="text-brand-800 underline">
                {item.name}
              </Link>
            </li>
          ))}
          {parentSite ? (
            <li aria-current="page">
              <span aria-hidden="true"> › </span>
              <span className="font-semibold">{parentSite.name}</span>
            </li>
          ) : null}
        </ol>
      </nav>
      <Section
        title={parentSite ? `${t.sites.types[parentSite.type]}: ${parentSite.name}` : t.sites.top}
        actions={
          canManage && !adding && (!parentSite || parentSite.type !== "facility") ? (
            <Button variant="primary" onClick={() => setAdding(true)}>
              {parentSite ? t.sites.addUnder(parentSite.name) : t.sites.add}
            </Button>
          ) : null
        }
      >
        {adding ? (
          <div className="mb-4 rounded-lg bg-slate-50 p-3">
            <AddSite parent={parentSite} onDone={() => setAdding(false)} />
          </div>
        ) : null}
        {list.isPending ? <LoadingState /> : null}
        {list.isError ? <ErrorState error={list.error} onRetry={() => void list.refetch()} /> : null}
        {list.data && list.data.length === 0 ? <EmptyState>{t.sites.empty}</EmptyState> : null}
        {list.data && list.data.length > 0 ? (
          <ul>
            {list.data.map((site) => (
              <SiteRow key={`${site.id}-${site.updated_at}`} site={site} canManage={canManage} />
            ))}
          </ul>
        ) : null}
      </Section>
    </>
  );
}
