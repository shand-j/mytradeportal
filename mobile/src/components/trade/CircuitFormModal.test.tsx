import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CircuitFormModal } from "./CircuitFormModal";

describe("CircuitFormModal", () => {
  it("rejects an entirely empty circuit with a clear message", () => {
    const onSave = vi.fn();
    render(<CircuitFormModal visible onSave={onSave} onCancel={vi.fn()} />);
    fireEvent.click(screen.getByTestId("circuit-form-save"));
    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByTestId("circuit-form-error")).toBeTruthy();
  });

  it("saves a circuit with a reference", () => {
    const onSave = vi.fn();
    render(<CircuitFormModal visible onSave={onSave} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByTestId("circuit-form-reference"), {
      target: { value: "1" },
    });
    fireEvent.click(screen.getByTestId("circuit-form-save"));
    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0][0].circuitReference).toBe("1");
  });
});
