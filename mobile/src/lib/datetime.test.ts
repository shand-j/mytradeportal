import { describe, expect, it } from "vitest";
import { parseServerDate, toLocalIsoDate, wallClockSlotParts } from "./datetime";

describe("wallClockSlotParts", () => {
  it("extracts working-day wall-clock time verbatim, no timezone shift", () => {
    expect(wallClockSlotParts("2027-01-04T08:00:00")).toEqual({
      date: "2027-01-04",
      time: "08:00",
    });
    expect(wallClockSlotParts("2027-06-04T08:00:00")?.time).toBe("08:00");
  });

  it("returns null for missing or malformed slots", () => {
    expect(wallClockSlotParts(null)).toBeNull();
    expect(wallClockSlotParts(undefined)).toBeNull();
    expect(wallClockSlotParts("08:00")).toBeNull();
  });
});

describe("parseServerDate", () => {
  it("pins naive server datetimes to UTC", () => {
    expect(parseServerDate("2027-01-04T08:00:00")?.toISOString()).toBe(
      "2027-01-04T08:00:00.000Z"
    );
  });

  it("buckets a UTC-midnight job into the local calendar day", () => {
    const start = parseServerDate("2027-01-04T08:00:00");
    expect(start).not.toBeNull();
    expect(toLocalIsoDate(start as Date)).toMatch(/2027-01-0[34]/);
  });
});
