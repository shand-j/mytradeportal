import {
  ConfigPlugin,
  withXcodeProject,
  withEntitlementsPlist,
  withInfoPlist,
  withPodfile,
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
  config = withResourceBundleSigning(config);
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
    // Inherit the development team EAS/Expo set on the main app target so
    // the extension can be signed in store builds. Without a team on every
    // target, Xcode 14+ archive signing fails ("resource bundles are signed
    // by default, which requires setting the development team..."). The team
    // itself comes from EAS credentials; never hardcode it here. EAS also
    // needs the extension declared in extra.eas.build.experimental.ios
    // .appExtensions (app.json) to provision it.
    const mainTarget = project.getFirstTarget();
    const mainConfigs = mainTarget
      ? getBuildConfigurationsForListId(
          project,
          mainTarget.firstTarget.buildConfigurationList
        )
      : [];
    const developmentTeam = mainConfigs
      .map(([, c]: any) => c.buildSettings?.DEVELOPMENT_TEAM)
      .find((team: any) => typeof team === "string" && team.length > 0);
    const appVersion = config.version ?? "1.0.0";
    const buildNumber = config.ios?.buildNumber ?? "1";
    for (const [, buildConfig] of configs) {
      buildConfig.buildSettings = {
        ...buildConfig.buildSettings,
        CODE_SIGN_ENTITLEMENTS: path.join(
          EXTENSION_NAME,
          `${EXTENSION_NAME}.entitlements`
        ),
        SWIFT_VERSION: "5.0",
        TARGETED_DEVICE_FAMILY: ["1"],
        ...(developmentTeam
          ? { DEVELOPMENT_TEAM: developmentTeam }
          : {}),
        IPHONEOS_DEPLOYMENT_TARGET: "15.0",
        // Resolve the placeholder values used in the extension Info.plist so
        // the compiled .appex can be installed on a simulator/device.
        PRODUCT_NAME: EXTENSION_NAME,
        PRODUCT_BUNDLE_IDENTIFIER: extensionBundleId,
        EXECUTABLE_NAME: EXTENSION_NAME,
        PRODUCT_MODULE_NAME: EXTENSION_NAME,
        MARKETING_VERSION: appVersion,
        CURRENT_PROJECT_VERSION: buildNumber,
        DEVELOPMENT_LANGUAGE: "en",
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

/**
 * CocoaPods resource bundle targets must not be code-signed (Xcode 14+
 * signs them by default and demands a development team for each). Standard
 * post_install guard; harmless for simulator builds.
 */
function withResourceBundleSigning(config: any) {
  return withPodfile(config, (config) => {
    const marker = "# mtp-resource-bundle-signing";
    if (!config.modResults.contents.includes(marker)) {
      // CocoaPods rejects multiple post_install hooks, and the Expo template
      // Podfile already declares one — inject into that block instead of
      // appending a second hook (which broke every EAS build in pod install).
      const snippet = `
  ${marker}
  installer.pods_project.targets.each do |target|
    if target.respond_to?(:product_type) and target.product_type == "com.apple.product-type.bundle"
      target.build_configurations.each do |config|
        config.build_settings["CODE_SIGNING_ALLOWED"] = "NO"
      end
    end
  end
`;
      const hook = "post_install do |installer|";
      if (config.modResults.contents.includes(hook)) {
        config.modResults.contents = config.modResults.contents.replace(
          hook,
          `${hook}${snippet}`,
        );
      } else {
        config.modResults.contents += `\n${hook}${snippet}end\n`;
      }
    }
    return config;
  });
}

export default withIosShareExtension;
