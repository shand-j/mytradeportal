import UIKit
import Social
import MobileCoreServices
import UniformTypeIdentifiers

let APP_GROUP = "group.com.mytradeportal.mobile"
let MANIFEST_KEY = "shareInManifest"
let SHARED_DIR_NAME = "ShareIn"
let SCHEME = "mtp"
let HOST = "share-in"

struct ShareItem {
  let type: String
  let value: String
}

class ShareViewController: SLComposeServiceViewController {
  private var items: [ShareItem] = []

  override func viewDidLoad() {
    super.viewDidLoad()
    placeholder = "Add a note (optional)"
    title = "Share to My Trade Portal"
  }

  override func didSelectPost() {
    handlePost { [weak self] in
      self?.extensionContext?.completeRequest(returningItems: [], completionHandler: nil)
      self?.openHostApp()
    }
  }

  override func didSelectCancel() {
    extensionContext?.completeRequest(returningItems: [], completionHandler: nil)
  }

  private func handlePost(completion: @escaping () -> Void) {
    guard let extensionItems = extensionContext?.inputItems as? [NSExtensionItem] else {
      completion()
      return
    }

    var collected: [ShareItem] = []
    let group = DispatchGroup()

    for item in extensionItems {
      if let attachments = item.attachments {
        for provider in attachments {
          group.enter()
          collect(from: provider) { result in
            collected.append(contentsOf: result)
            group.leave()
          }
        }
      }
      if let text = item.attributedContentText?.string, !text.isEmpty {
        collected.append(ShareItem(type: "text", value: text))
      }
    }

    group.notify(queue: .main) { [weak self] in
      self?.persist(items: collected)
      completion()
    }
  }

  private func collect(from provider: NSItemProvider, completion: @escaping ([ShareItem]) -> Void) {
    var results: [ShareItem] = []
    let group = DispatchGroup()

    if provider.hasItemConformingToTypeIdentifier(UTType.url.identifier) {
      group.enter()
      provider.loadItem(forTypeIdentifier: UTType.url.identifier, options: nil) { data, _ in
        if let url = data as? URL {
          results.append(ShareItem(type: "url", value: url.absoluteString))
        }
        group.leave()
      }
    }

    if provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier) {
      group.enter()
      provider.loadItem(forTypeIdentifier: UTType.plainText.identifier, options: nil) { data, _ in
        if let text = data as? String, !text.isEmpty {
          results.append(ShareItem(type: "text", value: text))
        }
        group.leave()
      }
    }

    if provider.hasItemConformingToTypeIdentifier(UTType.image.identifier) {
      group.enter()
      provider.loadItem(forTypeIdentifier: UTType.image.identifier, options: nil) { [weak self] data, _ in
        if let url = data as? URL {
          if let path = self?.copyToSharedContainer(source: url) {
            results.append(ShareItem(type: "image", value: path))
          }
        } else if let image = data as? UIImage, let png = image.pngData() {
          if let path = self?.writeToSharedContainer(data: png, filename: "image-\(UUID().uuidString).png") {
            results.append(ShareItem(type: "image", value: path))
          }
        }
        group.leave()
      }
    }

    group.notify(queue: .main) {
      completion(results)
    }
  }

  private func copyToSharedContainer(source: URL) -> String? {
    guard let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: APP_GROUP) else {
      return nil
    }
    let dir = container.appendingPathComponent(SHARED_DIR_NAME)
    try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let destination = dir.appendingPathComponent("\(UUID().uuidString)-\(source.lastPathComponent)")
    do {
      try FileManager.default.copyItem(at: source, to: destination)
      return destination.path
    } catch {
      return nil
    }
  }

  private func writeToSharedContainer(data: Data, filename: String) -> String? {
    guard let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: APP_GROUP) else {
      return nil
    }
    let dir = container.appendingPathComponent(SHARED_DIR_NAME)
    try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let destination = dir.appendingPathComponent(filename)
    do {
      try data.write(to: destination)
      return destination.path
    } catch {
      return nil
    }
  }

  private func persist(items: [ShareItem]) {
    guard let defaults = UserDefaults(suiteName: APP_GROUP) else { return }
    let payload: [[String: String]] = items.map { ["type": $0.type, "value": $0.value] }
    let manifest = ["items": payload]
    if let data = try? JSONSerialization.data(withJSONObject: manifest) {
      defaults.set(data, forKey: MANIFEST_KEY)
    }
  }

  private func openHostApp() {
    guard let url = URL(string: "\(SCHEME)://\(HOST)") else { return }
    extensionContext?.open(url, completionHandler: nil)
  }
}
