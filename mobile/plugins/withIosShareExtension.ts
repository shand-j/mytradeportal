import {
  ConfigPlugin,
  withXcodeProject,
  withEntitlementsPlist,
  withInfoPlist,
} from "@expo/config-plugins";
import {
  addBuildSourceFileToGroup,
  getBuildConfigurationsForListId,
} from "@expo/config-plugins/build/ios/utils/Xcodeproj";
import * as fs from "fs";
import * as path from "path";

const EXTENSION_NAME = "MyTradePortalShareExtension";
const EXTENSION_BUNDLE_SUFFIX = ".share-extension";
const APP_GROUP = "group.com.mytradeportal.mobile";

/**
 * Expo config plugin that adds an iOS Share Extension target to the My Trade
 * Portal app. The extension accepts shared text, URLs and images and writes
 * them to the shared App Group container; the main app reads them via the
 * local `share-in` Expo Module.
 *
 * This plugin is CTO-gated because it adds a native target, an App Group
 * entitlement, and an EAS provisioning profile change.
 */
const withIosShareExtension: ConfigPlugin = (config) => {
  config = withShareExtensionXcodeProject(config);
  config = withShareExtensionEntitlements(config);
  config = withMainAppGroupEntitlement(config);
  config = withShareExtensionUrlScheme(config);
  return config;
};

function withShareExtensionXcodeProject(config: any) {
  return withXcodeProject(config, (config) => {
    const project = config.modResults;
    const iosRoot = config.modRequest.platformProjectRoot;

    if (project.pbxItemByComment(EXTENSION_NAME, "PBXNativeTarget")) {
      return config;
    }

    const extensionDir = path.join(iosRoot, EXTENSION_NAME);
    fs.mkdirSync(extensionDir, { recursive: true });

    const pluginDir = path.join(
      config.modRequest.projectRoot,
      "plugins",
      "share-extension"
    );
    fs.copyFileSync(
      path.join(pluginDir, "ShareViewController.swift"),
      path.join(extensionDir, "ShareViewController.swift")
    );
    fs.copyFileSync(
      path.join(pluginDir, "Info.plist"),
      path.join(extensionDir, `${EXTENSION_NAME}-Info.plist`)
    );

    const mainBundleId =
      config.ios?.bundleIdentifier ?? "com.mytradeportal.mobile";
    const extensionBundleId = `${mainBundleId}${EXTENSION_BUNDLE_SUFFIX}`;
    const target = project.addTarget(
      EXTENSION_NAME,
      "app_extension",
      EXTENSION_NAME,
      extensionBundleId
    );

    project.addBuildPhase(
      [],
      "PBXSourcesBuildPhase",
      "Sources",
      target.uuid
    );

    addBuildSourceFileToGroup({
      filepath: path.join(EXTENSION_NAME, "ShareViewController.swift"),
      groupName: "My Trade Portal",
      project,
      targetUuid: target.uuid,
    });

    const configs = getBuildConfigurationsForListId(
      project,
      target.pbxNativeTarget.buildConfigurationList
    );
    const appVersion = config.version ?? "1.0.0";
    const buildNumber = config.ios?.buildNumber ?? "1";
    for (const [, buildConfig] of configs) {
      buildConfig.buildSettings = {
        ...buildConfig.buildSettings,
        INFOPLIST_FILE: path.join(EXTENSION_NAME, `${EXTENSION_NAME}-Info.plist`),
        PRODUCT_BUNDLE_IDENTIFIER: extensionBundleId,
        PRODUCT_NAME: EXTENSION_NAME,
        EXECUTABLE_NAME: EXTENSION_NAME,
        PRODUCT_MODULE_NAME: EXTENSION_NAME,
        PRODUCT_BUNDLE_PACKAGE_TYPE: '"XPC!"',
        MARKETING_VERSION: appVersion,
        CURRENT_PROJECT_VERSION: buildNumber,
        DEVELOPMENT_LANGUAGE: "en",
        CODE_SIGN_ENTITLEMENTS: path.join(
          EXTENSION_NAME,
          `${EXTENSION_NAME}.entitlements`
        ),
        SWIFT_VERSION: "5.0",
        TARGETED_DEVICE_FAMILY: ["1", "2"],
        IPHONEOS_DEPLOYMENT_TARGET: "15.0",
        // Use a single quoted string rather than an array. The xcode writer
        // serialises arrays with commas, but CocoaPods' Nanaimo parser in
        // EAS builds has rejected the generated array as missing commas for
        // this target. The string form is the default used by the xcode
        // package for extension targets and is parsed correctly by Nanaimo.
        LD_RUNPATH_SEARCH_PATHS:
          '"$(inherited) @executable_path/Frameworks @executable_path/../../Frameworks"',
      };
    }

    return config;
  });
}

function withShareExtensionEntitlements(config: any) {
  return withEntitlementsPlist(config, (config) => {
    const entitlementsPath = path.join(
      config.modRequest.platformProjectRoot,
      EXTENSION_NAME,
      `${EXTENSION_NAME}.entitlements`
    );
    fs.mkdirSync(path.dirname(entitlementsPath), { recursive: true });
    const contents = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>com.apple.security.application-groups</key>
  <array>
    <string>${APP_GROUP}</string>
  </array>
</dict>
</plist>`;
    fs.writeFileSync(entitlementsPath, contents);
    return config;
  });
}

function withMainAppGroupEntitlement(config: any) {
  return withEntitlementsPlist(config, (config) => {
    const groups = (config.modResults[
      "com.apple.security.application-groups"
    ] ?? []) as string[];
    if (!groups.includes(APP_GROUP)) {
      config.modResults["com.apple.security.application-groups"] = [
        ...groups,
        APP_GROUP,
      ];
    }
    return config;
  });
}

function withShareExtensionUrlScheme(config: any) {
  return withInfoPlist(config, (config) => {
    const schemes = config.modResults.CFBundleURLTypes ?? [];
    const existing = schemes.find((s: any) => s.CFBundleURLName === "share-in");
    if (!existing) {
      schemes.push({
        CFBundleURLName: "share-in",
        CFBundleURLSchemes: ["mtp"],
      });
      config.modResults.CFBundleURLTypes = schemes;
    }
    return config;
  });
}

export default withIosShareExtension;
