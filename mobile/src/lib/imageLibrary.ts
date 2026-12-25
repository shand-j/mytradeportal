import * as ImagePicker from "expo-image-picker";

export function launchImageLibrary(
  options: ImagePicker.ImagePickerOptions
): Promise<ImagePicker.ImagePickerResult> {
  return ImagePicker.launchImageLibraryAsync(options);
}
