import { describe, expect, it } from "vitest";
import { readFileSync } from "fs";
import { join } from "path";

const appConfig = JSON.parse(readFileSync(join(process.cwd(), "app.json"), "utf-8"));

const privacy = appConfig.expo.ios.privacyManifests;

describe("iOS privacy manifest (PrivacyInfo.xcprivacy)", () => {
  it("declares no tracking", () => {
    expect(privacy.NSPrivacyTracking).toBe(false);
    expect(privacy.NSPrivacyTrackingDomains).toEqual([]);
  });

  it("declares required-reason APIs actually used by Expo/RN SDKs", () => {
    const accessed = new Set(
      privacy.NSPrivacyAccessedAPITypes.map((entry: any) => entry.NSPrivacyAccessedAPIType)
    );
    expect(accessed).toContain("NSPrivacyAccessedAPICategoryUserDefaults");
    expect(accessed).toContain("NSPrivacyAccessedAPICategoryFileTimestamp");
    expect(accessed).toContain("NSPrivacyAccessedAPICategoryDiskSpace");
  });

  it("does not declare any collected data type as tracking", () => {
    for (const entry of privacy.NSPrivacyCollectedDataTypes) {
      expect(entry.NSPrivacyCollectedDataTypeTracking).toBe(false);
    }
  });

  it("covers the data practices supported by current mobile code", () => {
    const collected = new Set(
      privacy.NSPrivacyCollectedDataTypes.map((entry: any) => entry.NSPrivacyCollectedDataType)
    );
    expect(collected).toContain("NSPrivacyCollectedDataTypeName");
    expect(collected).toContain("NSPrivacyCollectedDataTypeEmailAddress");
    expect(collected).toContain("NSPrivacyCollectedDataTypePhoneNumber");
    expect(collected).toContain("NSPrivacyCollectedDataTypePhysicalAddress");
    expect(collected).toContain("NSPrivacyCollectedDataTypePhotosorVideos");
    expect(collected).toContain("NSPrivacyCollectedDataTypeAudioData");
    expect(collected).toContain("NSPrivacyCollectedDataTypePaymentInfo");
    expect(collected).toContain("NSPrivacyCollectedDataTypeUserID");
    expect(collected).toContain("NSPrivacyCollectedDataTypeDeviceID");
    expect(collected).toContain("NSPrivacyCollectedDataTypeOtherUserContent");
    expect(collected).toContain("NSPrivacyCollectedDataTypeOtherDiagnosticData");
  });
});
