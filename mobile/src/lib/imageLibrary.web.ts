import type { ImagePickerOptions, ImagePickerResult } from "expo-image-picker";

export function launchImageLibrary(
  options: ImagePickerOptions
): Promise<ImagePickerResult> {
  return new Promise((resolve, reject) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/*";
    input.multiple = options.allowsMultipleSelection === true;
    input.style.display = "none";
    let settled = false;

    const cleanup = () => {
      input.remove();
    };
    const finish = (result: ImagePickerResult) => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(result);
    };

    input.addEventListener(
      "change",
      () => {
        const files = Array.from(input.files ?? []);
        if (files.length === 0) {
          finish({ canceled: true, assets: null });
          return;
        }
        finish({
          canceled: false,
          assets: files.map((file) => ({
            uri: URL.createObjectURL(file),
            width: 0,
            height: 0,
            type: "image",
            fileName: file.name,
            fileSize: file.size,
            mimeType: file.type || "image/jpeg",
          })),
        });
      },
      { once: true }
    );
    input.addEventListener("cancel", () => finish({ canceled: true, assets: null }), {
      once: true,
    });

    document.body.appendChild(input);
    try {
      input.click();
    } catch (error) {
      settled = true;
      cleanup();
      reject(error);
    }
  });
}
