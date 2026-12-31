import { describe, expect, it } from "vitest";
import {
  linkFromPushData,
  quoteIdFromLink,
  routeForNotificationLink,
  routeForPushData,
} from "./notifications";

describe("quoteIdFromLink", () => {
  it("extracts the UUID from a canonical /quotes/{id} link", () => {
    expect(quoteIdFromLink("/quotes/550e8400-e29b-41d4-a716-446655440000")).toBe(
      "550e8400-e29b-41d4-a716-446655440000"
    );
  });

  it("extracts the UUID from a legacy /quote/{id} link", () => {
    expect(quoteIdFromLink("/quote/550e8400-e29b-41d4-a716-446655440000")).toBe(
      "550e8400-e29b-41d4-a716-446655440000"
    );
  });

  it("returns null for an unrecognisable link", () => {
    expect(quoteIdFromLink("/jobs/550e8400-e29b-41d4-a716-446655440000")).toBeNull();
  });

  it("returns null when the link is missing", () => {
    expect(quoteIdFromLink(null)).toBeNull();
    expect(quoteIdFromLink(undefined)).toBeNull();
  });
});

describe("routeForNotificationLink", () => {
  describe("trade role", () => {
    it("routes /quotes/{id} to the trade quote detail", () => {
      expect(routeForNotificationLink("trade", "/quotes/550e8400-e29b-41d4-a716-446655440000")).toEqual({
        pathname: "/(trade)/quote/550e8400-e29b-41d4-a716-446655440000",
      });
    });

    it("routes legacy /quote/{id} to the trade quote detail", () => {
      expect(routeForNotificationLink("trade", "/quote/550e8400-e29b-41d4-a716-446655440000")).toEqual({
        pathname: "/(trade)/quote/550e8400-e29b-41d4-a716-446655440000",
      });
    });

    it("routes /job/{id} and /jobs/{id} to the trade job detail", () => {
      expect(routeForNotificationLink("trade", "/job/550e8400-e29b-41d4-a716-446655440000")).toEqual({
        pathname: "/(trade)/job/550e8400-e29b-41d4-a716-446655440000",
      });
      expect(routeForNotificationLink("trade", "/jobs/550e8400-e29b-41d4-a716-446655440000")).toEqual({
        pathname: "/(trade)/job/550e8400-e29b-41d4-a716-446655440000",
      });
    });

    it("routes /invoices/{id} to the trade invoice detail", () => {
      expect(routeForNotificationLink("trade", "/invoices/550e8400-e29b-41d4-a716-446655440000")).toEqual({
        pathname: "/(trade)/invoice/550e8400-e29b-41d4-a716-446655440000",
      });
    });

    it("routes /quote-requests/{id} to the trade lead detail", () => {
      expect(
        routeForNotificationLink("trade", "/quote-requests/550e8400-e29b-41d4-a716-446655440000")
      ).toEqual({
        pathname: "/(trade)/lead/550e8400-e29b-41d4-a716-446655440000",
      });
    });

    it("routes /chat/{id} to the trade messages screen with the quote request param", () => {
      expect(routeForNotificationLink("trade", "/chat/550e8400-e29b-41d4-a716-446655440000")).toEqual({
        pathname: "/(trade)/messages",
        params: { quoteRequestId: "550e8400-e29b-41d4-a716-446655440000" },
      });
    });

    it("routes /customer/chat/{id} to the trade messages screen with the quote request param", () => {
      expect(
        routeForNotificationLink("trade", "/customer/chat/550e8400-e29b-41d4-a716-446655440000")
      ).toEqual({
        pathname: "/(trade)/messages",
        params: { quoteRequestId: "550e8400-e29b-41d4-a716-446655440000" },
      });
    });

    it("returns null for unmapped links", () => {
      expect(routeForNotificationLink("trade", "/settings")).toBeNull();
      expect(routeForNotificationLink("trade", null)).toBeNull();
    });
  });

  describe("customer role", () => {
    it("routes /invoices/{id} to the customer invoice detail", () => {
      expect(
        routeForNotificationLink("customer", "/invoices/550e8400-e29b-41d4-a716-446655440000")
      ).toEqual({
        pathname: "/(customer)/invoice/550e8400-e29b-41d4-a716-446655440000",
      });
    });

    it("routes legacy /invoice/{id} to the customer invoice detail", () => {
      expect(
        routeForNotificationLink("customer", "/invoice/550e8400-e29b-41d4-a716-446655440000")
      ).toEqual({
        pathname: "/(customer)/invoice/550e8400-e29b-41d4-a716-446655440000",
      });
    });

    it("routes /quotes/{id} to the customer requests list", () => {
      expect(
        routeForNotificationLink("customer", "/quotes/550e8400-e29b-41d4-a716-446655440000")
      ).toEqual({
        pathname: "/(customer)/requests",
      });
    });

    it("routes /chat/{id} to the customer messages screen with the quote request param", () => {
      expect(
        routeForNotificationLink("customer", "/customer/chat/550e8400-e29b-41d4-a716-446655440000")
      ).toEqual({
        pathname: "/(customer)/messages",
        params: { quoteRequestId: "550e8400-e29b-41d4-a716-446655440000" },
      });
    });

    it("falls back to the invoices list for invoice-typed notifications without a parseable id", () => {
      expect(routeForNotificationLink("customer", null, "invoice_sent")).toEqual({
        pathname: "/(customer)/invoices",
      });
    });

    it("falls back to the requests list for quote-typed notifications without a parseable id", () => {
      expect(routeForNotificationLink("customer", null, "quote_ready")).toEqual({
        pathname: "/(customer)/requests",
      });
    });

    it("returns null for unmapped links", () => {
      expect(routeForNotificationLink("customer", "/settings")).toBeNull();
    });
  });
});

describe("linkFromPushData", () => {
  it("rebuilds quote links from type + id", () => {
    expect(linkFromPushData("quote_ready", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/quotes/550e8400-e29b-41d4-a716-446655440000"
    );
    expect(linkFromPushData("quote_failed", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/quotes/550e8400-e29b-41d4-a716-446655440000"
    );
    expect(linkFromPushData("quote_sent", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/quotes/550e8400-e29b-41d4-a716-446655440000"
    );
    expect(linkFromPushData("quote_accepted", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/quotes/550e8400-e29b-41d4-a716-446655440000"
    );
  });

  it("rebuilds chat links from type + id", () => {
    expect(linkFromPushData("chat_reply", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/chat/550e8400-e29b-41d4-a716-446655440000"
    );
    expect(linkFromPushData("chat_message", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/chat/550e8400-e29b-41d4-a716-446655440000"
    );
  });

  it("rebuilds job links from type + id", () => {
    expect(linkFromPushData("job_scheduled", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/job/550e8400-e29b-41d4-a716-446655440000"
    );
  });

  it("rebuilds invoice links from type + id", () => {
    expect(linkFromPushData("invoice_paid", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/invoices/550e8400-e29b-41d4-a716-446655440000"
    );
    expect(linkFromPushData("invoice_sent", "550e8400-e29b-41d4-a716-446655440000")).toBe(
      "/invoices/550e8400-e29b-41d4-a716-446655440000"
    );
  });

  it("returns null for unknown or incomplete push data", () => {
    expect(linkFromPushData("unknown", "550e8400-e29b-41d4-a716-446655440000")).toBeNull();
    expect(linkFromPushData("quote_ready", null)).toBeNull();
    expect(linkFromPushData(null, "550e8400-e29b-41d4-a716-446655440000")).toBeNull();
  });
});

describe("routeForPushData", () => {
  it("prefers the payload link when present", () => {
    expect(
      routeForPushData("trade", {
        link: "/jobs/550e8400-e29b-41d4-a716-446655440000",
        type: "quote_ready",
        id: "11111111-1111-1111-1111-111111111111",
      })
    ).toEqual({
      pathname: "/(trade)/job/550e8400-e29b-41d4-a716-446655440000",
    });
  });

  it("falls back to type + id reconstruction when link is absent", () => {
    expect(routeForPushData("trade", { type: "job_scheduled", id: "550e8400-e29b-41d4-a716-446655440000" })).toEqual({
      pathname: "/(trade)/job/550e8400-e29b-41d4-a716-446655440000",
    });
  });

  it("falls back to type-only routing for customer invoice notifications", () => {
    expect(routeForPushData("customer", { type: "invoice_sent" })).toEqual({
      pathname: "/(customer)/invoices",
    });
  });

  it("returns null when the payload cannot be resolved", () => {
    expect(routeForPushData("trade", { type: "unknown", id: "550e8400-e29b-41d4-a716-446655440000" })).toBeNull();
    expect(routeForPushData("customer", {})).toBeNull();
  });

  it("ignores non-string payload fields", () => {
    expect(routeForPushData("trade", { link: 123, type: "quote_ready", id: "550e8400-e29b-41d4-a716-446655440000" })).toEqual({
      pathname: "/(trade)/quote/550e8400-e29b-41d4-a716-446655440000",
    });
  });
});
