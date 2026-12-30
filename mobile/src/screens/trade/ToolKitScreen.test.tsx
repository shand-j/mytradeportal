import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ToolKitScreen } from "./ToolKitScreen";

const mockBack = vi.fn();

vi.mock("expo-router", () => ({
  useRouter: () => ({ back: mockBack }),
}));

describe("ToolKitScreen", () => {
  it("renders the tool list directly without an intermediate open button", () => {
    render(<ToolKitScreen />);

    expect(screen.getByText("Tool Kit")).toBeTruthy();
    expect(screen.getByText("EICR / certificates")).toBeTruthy();
    expect(screen.getByText("Job costs & live margin")).toBeTruthy();
    expect(screen.getByText("Testing aids")).toBeTruthy();

    expect(screen.queryByTestId("tool-kit-open-menu")).toBeNull();
    expect(screen.getByText("Open from a completed job")).toBeTruthy();
    expect(screen.getByText("Open from a job")).toBeTruthy();
  });
});
