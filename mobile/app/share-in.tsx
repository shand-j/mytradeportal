import { useEffect, useState } from "react";
import { useRouter } from "expo-router";
import { Screen } from "../src/components/ui/Screen";
import { Header } from "../src/components/ui/Header";
import { Text } from "../src/components/ui/Text";
import { clearSharedItems, getSharedItems, SharedInItem } from "../modules/share-in";
import { uploadFileToApi } from "../src/api/uploads";
import { summariseForwardedMessages } from "../src/api/quotes";

export default function ShareInRoute() {
  const router = useRouter();
  const [status, setStatus] = useState<"reading" | "uploading" | "summarising" | "redirecting" | "empty">(
    "reading"
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function process() {
      const items = await getSharedItems();
      if (cancelled) return;

      if (items.length === 0) {
        setStatus("empty");
        return;
      }

      setStatus("uploading");
      const textItems = items.filter((item) => item.type === "text" || item.type === "url");
      const imageItems = items.filter((item): item is { type: "image"; value: string } =>
        item.type === "image"
      );

      const uploadedImages: SharedInItem[] = [];
      for (const image of imageItems) {
        try {
          const uploaded = await uploadFileToApi("/files/upload", {
            uri: image.value,
            name: `shared-${Date.now()}.jpg`,
            type: "image/jpeg",
          });
          uploadedImages.push({ type: "image", value: uploaded.url });
        } catch {
          // Continue without the failed image; the electrician can add it manually.
        }
      }

      let finalItems: SharedInItem[] = [...textItems, ...uploadedImages];

      if (textItems.length > 0) {
        setStatus("summarising");
        try {
          const summary = await summariseForwardedMessages(textItems.map((item) => item.value));
          finalItems = [
            { type: "text", value: summary },
            ...finalItems.filter((item) => item.type === "image"),
          ];
        } catch {
          // Leave the raw text items for the electrician to edit.
        }
      }

      if (cancelled) return;
      await clearSharedItems();
      setStatus("redirecting");
      const encoded = encodeURIComponent(JSON.stringify(finalItems));
      router.replace({ pathname: "/(trade)/quote-intake", params: { sharedItems: encoded } });
    }

    process().catch((err) => {
      if (!cancelled) {
        setError(err instanceof Error ? err.message : "Couldn't open shared content.");
        setStatus("empty");
      }
    });

    return () => {
      cancelled = true;
    };
  }, [router]);

  return (
    <Screen>
      <Header title="Shared content" onBack={() => router.back()} />
      <Text variant="caption" color="secondary" align="center">
        {status === "reading" && "Reading shared content…"}
        {status === "uploading" && "Attaching shared photos…"}
        {status === "summarising" && "Summarising with AI…"}
        {status === "redirecting" && "Opening draft quote…"}
        {status === "empty" && "No shared content found."}
        {error ?? ""}
      </Text>
    </Screen>
  );
}
