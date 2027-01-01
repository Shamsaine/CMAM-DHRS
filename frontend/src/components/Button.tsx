import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link, type LinkProps } from "react-router";
import type { SaveState } from "../api/saveState";
import { t } from "../text/en";

type Variant = "primary" | "secondary" | "quiet" | "danger";

const base =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2 text-base font-semibold " +
  "disabled:cursor-not-allowed disabled:opacity-60 text-center";
const variants: Record<Variant, string> = {
  primary: "bg-brand-700 text-white hover:bg-brand-800",
  secondary: "border border-slate-400 bg-white text-slate-900 hover:bg-slate-100",
  quiet: "text-brand-800 underline-offset-2 hover:underline",
  danger: "border border-danger-700 bg-white text-danger-800 hover:bg-danger-50",
};

export function buttonClass(variant: Variant = "secondary", extra = ""): string {
  return `${base} ${variants[variant]} ${extra}`;
}

export function Button({
  variant = "secondary",
  className = "",
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <button type={type} className={buttonClass(variant, className)} {...props} />;
}

export function LinkButton({
  variant = "secondary",
  className = "",
  children,
  ...props
}: LinkProps & { variant?: Variant; children: ReactNode }) {
  return (
    <Link className={buttonClass(variant, className)} {...props}>
      {children}
    </Link>
  );
}

/** The Save button of a form: disabled while sending, so a second press sends nothing. */
export function SaveButton({ state, label, className = "" }: { state: SaveState; label: string; className?: string }) {
  const saving = state === "saving";
  return (
    <Button type="submit" variant="primary" disabled={saving} aria-disabled={saving || undefined} className={className}>
      {saving ? t.app.saving : label}
    </Button>
  );
}
