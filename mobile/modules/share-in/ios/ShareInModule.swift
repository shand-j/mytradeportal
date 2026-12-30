import ExpoModulesCore

let APP_GROUP = "group.com.mytradeportal.mobile"
let MANIFEST_KEY = "shareInManifest"
let SHARED_DIR_NAME = "ShareIn"

public class ShareInModule: Module {
  public func definition() -> ModuleDefinition {
    Name("ShareInModule")

    AsyncFunction("getSharedItems") { () -> [[String: String]] in
      guard let defaults = UserDefaults(suiteName: APP_GROUP) else {
        return []
      }
      guard let data = defaults.data(forKey: MANIFEST_KEY),
            let manifest = try? JSONSerialization.jsonObject(with: data) as? [String: [[String: String]]],
            let items = manifest["items"] else {
        return []
      }
      return items
    }

    AsyncFunction("clearSharedItems") { () -> Void in
      guard let defaults = UserDefaults(suiteName: APP_GROUP) else { return }
      defaults.removeObject(forKey: MANIFEST_KEY)
      if let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: APP_GROUP) {
        let dir = container.appendingPathComponent(SHARED_DIR_NAME)
        try? FileManager.default.removeItem(at: dir)
      }
    }
  }
}
