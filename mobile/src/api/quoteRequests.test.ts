import { describe, expect, it, vi } from "vitest";
import { standaloneQuotes, CustomerRequest } from "./quoteRequests";
import type { Quote } from "../types";

vi.mock("../lib/apiClient", () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() },
}));

const quote = (id: string): Quote => ({ id }) as Quote;
const request = (id: string, quoteId?: string): CustomerRequest =>
  ({
    id,
    title: "Request",
    postcode: "",
    status: "open",
    createdAt: "",
    preferredDates: [],
    quote: quoteId ? quote(quoteId) : undefined,
  }) as CustomerRequest;

describe("standaloneQuotes (#695)", () => {
  it("keeps sent quotes with no customer request so they can be viewed/accepted", () => {
    expect(standaloneQuotes([], [quote("q1")]).map((q) => q.id)).toEqual(["q1"]);
  });

  it("dedupes quotes already shown via their request", () => {
    const result = standaloneQuotes([request("r1", "q1")], [quote("q1"), quote("q2")]);
    expect(result.map((q) => q.id)).toEqual(["q2"]);
  });
});
