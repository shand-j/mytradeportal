import {
  ConfigPlugin,
  IOSConfig,
  withXcodeProject,
  withEntitlementsPlist,
  withInfoPlist,
} from "@expo/config-plugins";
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

    const pluginDir = path.join(config.modRequest.projectRoot, "plugins", "share-extension");
    fs.copyFileSync(
      path.join(pluginDir, "ShareViewController.swift"),
      path.join(extensionDir, "ShareViewController.swift")
    );
    fs.copyFileSync(path.join(pluginDir, "Info.plist"), path.join(extensionDir, "Info.plist"));

    const targetUuid = project.addTarget(EXTENSION_NAME, "app_extension", EXTENSION_NAME);
    const groupUuid = project.findPBXGroupKey({ name: "My Trade Portal" }) ?? project.getFirstProject().firstProject.mainGroup;

    if (!groupUuid) {
      throw new Error("Could not find main PBXGroup");
    }

    const infoPlistPath = path.join(EXTENSION_NAME, "Info.plist");
    const sourcePath = path.join(EXTENSION_NAME, "ShareViewController.swift");

    const infoPlistFile = project.addFile(infoPlistPath, groupUuid, {
      target: targetUuid,
      lastKnownFileType: "text.plist.xml",
      defaultEncoding: 4,
    });
    if (infoPlistFile) {
      project.addToPbxBuildFileSection(infoPlistFile);
      project.addToPbxResourcesBuildPhase(infoPlistFile);
    }

    const sourceFile = project.addFile(sourcePath, groupUuid, {
      target: targetUuid,
      lastKnownFileType: "sourcecode.swift",
      defaultEncoding: 4,
    });
    if (sourceFile) {
      project.addToPbxBuildFileSection(sourceFile);
      project.addToPbxSourcesBuildPhase(sourceFile);
    }

    const target = project.pbxItemByComment(EXTENSION_NAME, "PBXNativeTarget");
    if (target) {
      target.buildSettings = {
        ...target.buildSettings,
        CODE_SIGN_ENTITLEMENTS: path.join(EXTENSION_NAME, `${EXTENSION_NAME}.entitlements`),
        INFOPLIST_FILE: infoPlistPath,
        PRODUCT_BUNDLE_IDENTIFIER: `$(PRODUCT_BUNDLE_IDENTIFIER)${EXTENSION_BUNDLE_SUFFIX}`,
        SWIFT_VERSION: "5.0",
        TARGETED_DEVICE_FAMILY: "1,2",
        IPHONEOS_DEPLOYMENT_TARGET: "15.0",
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
    const groups = (config.modResults["com.apple.security.application-groups"] ?? []) as string[];
    if (!groups.includes(APP_GROUP)) {
      config.modResults["com.apple.security.application-groups"] = [...groups, APP_GROUP];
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
