import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useForm } from "react-hook-form";
import { describe, expect, it } from "vitest";
import { triState, type TriState } from "../lib/forms";
import { TriStateField } from "./TriState";

function Harness({ onValue }: { onValue: (value: boolean | null) => void }) {
  const { register, watch } = useForm<{ dehydrated: TriState }>({ defaultValues: { dehydrated: "" } });
  onValue(triState(watch("dehydrated")));
  return <TriStateField label="Dehydrated" registration={register("dehydrated")} />;
}

describe("three-state fields", () => {
  it("show Yes, No and Not recorded, with Not recorded chosen at first", async () => {
    const values: (boolean | null)[] = [];
    render(<Harness onValue={(value) => values.push(value)} />);
    const group = screen.getByRole("group", { name: "Dehydrated" });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Not recorded" })).toBeChecked();
    expect(values.at(-1)).toBeNull();
    await userEvent.click(screen.getByRole("radio", { name: "No" }));
    expect(values.at(-1)).toBe(false);
    await userEvent.click(screen.getByRole("radio", { name: "Yes" }));
    expect(values.at(-1)).toBe(true);
    await userEvent.click(screen.getByRole("radio", { name: "Not recorded" }));
    expect(values.at(-1)).toBeNull();
  });
});
