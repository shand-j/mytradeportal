import { describe, expect, it } from "vitest";
import { dedupeKey, markRemotePushDelivered, shouldFireLocalAlert } from "./notificationDedupe";

const UUID = "550e8400-e29b-41d4-a716-446655440000";

describe("dedupeKey", () => {
  it("uses the explicit id when type and id are provided", () => {
    expect(dedupeKey("quote_ready", `/quotes/${UUID}`, UUID)).toBe(`quote_ready:${UUID}`);
  });

  it("extracts the entity id from the link when no explicit id is provided", () => {
    expect(dedupeKey("quote_ready", `/quotes/${UUID}`, null)).toBe(`quote_ready:${UUID}`);
    expect(dedupeKey("chat_message", `/chat/${UUID}`)).toBe(`chat_message:${UUID}`);
  });

  it("falls back to the raw link when no type/entity can be resolved", () => {
    expect(dedupeKey(null, "/some/path", null)).toBe("link:/some/path");
  });

  it("returns null when nothing identifiable is available", () => {
    expect(dedupeKey(null, null, null)).toBeNull();
  });
});

describe("shouldFireLocalAlert", () => {
  it("allows the first local alert for an entity", () => {
    const key = `quote_ready:${UUID}-first`;
    expect(shouldFireLocalAlert(key)).toBe(true);
  });

  it("suppresses duplicate local alerts for the same entity", () => {
    const key = `quote_ready:${UUID}-duplicate`;
    expect(shouldFireLocalAlert(key)).toBe(true);
    expect(shouldFireLocalAlert(key)).toBe(false);
  });

  it("suppresses the local alert when a remote push was already delivered", () => {
    const key = `quote_ready:${UUID}-pushed`;
    markRemotePushDelivered(key);
    expect(shouldFireLocalAlert(key)).toBe(false);
  });

  it("treats a null key as always allowed", () => {
    expect(shouldFireLocalAlert(null)).toBe(true);
    expect(shouldFireLocalAlert(null)).toBe(true);
  });
});
