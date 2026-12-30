import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ToolKitMenu } from "./ToolKitMenu";

describe("ToolKitMenu", () => {
  it("fires EICR and costs handlers and closes the menu", () => {
    const onEicr = vi.fn();
    const onCosts = vi.fn();
    const onClose = vi.fn();

    render(
      <ToolKitMenu
        visible
        jobStatus="completed"
        onEicr={onEicr}
        onCosts={onCosts}
        onClose={onClose}
      />
    );

    expect(screen.getByText("EICR / certificates")).toBeTruthy();
    expect(screen.getByText("Job costs & live margin")).toBeTruthy();
    expect(screen.getByText("Testing aids")).toBeTruthy();

    fireEvent.click(screen.getByTestId("tool-kit-eicr"));
    expect(onEicr).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("tool-kit-costs"));
    expect(onCosts).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByTestId("tool-kit-cancel"));
    expect(onClose).toHaveBeenCalledTimes(3);
  });

  it("does not fire EICR when the job is not completed", () => {
    const onEicr = vi.fn();
    const onClose = vi.fn();

    render(<ToolKitMenu visible jobStatus="in_progress" onEicr={onEicr} onClose={onClose} />);

    fireEvent.click(screen.getByTestId("tool-kit-eicr"));
    expect(onEicr).not.toHaveBeenCalled();
  });

  it("does not fire costs when no handler is provided", () => {
    const onClose = vi.fn();

    render(<ToolKitMenu visible jobStatus="completed" onClose={onClose} />);

    fireEvent.click(screen.getByTestId("tool-kit-costs"));
    expect(onClose).not.toHaveBeenCalled();
  });

  it("shows clear unavailable labels when tools are not available", () => {
    render(<ToolKitMenu visible onClose={vi.fn()} />);

    expect(screen.getByText("Open from a completed job")).toBeTruthy();
    expect(screen.getByText("Open from a job")).toBeTruthy();
    expect(screen.getByText("Testing aids")).toBeTruthy();
  });
});
