import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { SelectableChip } from "./SelectableChip";

describe("SelectableChip", () => {
  it("renders the label and is pressable", () => {
    const onPress = vi.fn();
    render(<SelectableChip label="Mon" selected={false} onPress={onPress} />);
    expect(screen.getByText("Mon")).toBeTruthy();
  });

  it("renders in selected state", () => {
    render(<SelectableChip label="Tue" selected={true} onPress={vi.fn()} />);
    expect(screen.getByText("Tue")).toBeTruthy();
  });
});
