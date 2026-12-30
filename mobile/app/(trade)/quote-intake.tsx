import { useEffect, useMemo, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { QuoteIntakeScreen, QuoteIntakeData, SharedIntakeItem } from "../../src/screens/trade/QuoteIntakeScreen";
import { Header } from "../../src/components/ui/Header";
import { Screen } from "../../src/components/ui/Screen";
import { Text } from "../../src/components/ui/Text";
import { useLead, updateLead, attachLeadMedia } from "../../src/api/quoteRequests";
import type { PhotoAsset } from "../../src/components/ui/PhotoPicker";
import { useContact } from "../../src/api/contacts";
import { generateQuoteAsync } from "../../src/api/quotes";
import { uploadFileToApi } from "../../src/api/uploads";
import { useQuoteGenerationStore } from "../../src/stores/quoteGenerationStore";

/**
 * Attach already-uploaded intake photos to the lead as MediaAsset rows.
 * Fail-open: per-photo errors are logged and generation continues without
 * that photo's observations.
 */
async function attachIntakePhotos(quoteRequestId: string, photos: PhotoAsset[]) {
  for (const photo of photos) {
    try {
      await attachLeadMedia(quoteRequestId, {
        fileUrl: photo.url,
        fileKey: photo.key,
        mimeType: "image/jpeg",
      });
    } catch (err) {
      // eslint-disable-next-line no-console
      console.warn("Failed to attach intake photo to lead", err);
    }
  }
}

/** Drop blank values so unset intake fields are omitted from the payload. */
function compact(fields: Record<string, string | undefined>): Record<string, string> {
  return Object.fromEntries(
    Object.entries(fields).filter(([, v]) => typeof v === "string" && v.trim() !== "")
  ) as Record<string, string>;
}

function parseSharedItems(param: string | undefined): SharedIntakeItem[] {
  if (!param) return [];
  try {
    const parsed = JSON.parse(decodeURIComponent(param)) as unknown;
    if (Array.isArray(parsed)) return parsed as SharedIntakeItem[];
  } catch {
    // Fall through to single-text shorthand.
  }
  return param ? [{ type: "text", value: decodeURIComponent(param) }] : [];
}

export default function QuoteIntakeRoute() {
  const { leadId, contactId, contactName, sharedItems: sharedItemsParam } = useLocalSearchParams<{
    leadId: string;
    contactId: string;
    contactName: string;
    sharedItems: string;
  }>();
  const router = useRouter();
  const startGeneration = useQuoteGenerationStore((s) => s.start);
  const rawSharedItems = useMemo(() => parseSharedItems(sharedItemsParam), [sharedItemsParam]);
  const [sharedItems, setSharedItems] = useState<SharedIntakeItem[]>([]);
  const [uploadingSharedImages, setUploadingSharedImages] = useState(false);
  const [sharedUploadError, setSharedUploadError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const imageItems = rawSharedItems.filter((item): item is { type: "image"; value: string } =>
      item.type === "image"
    );
    const nonImageItems = rawSharedItems.filter((item) => item.type !== "image");
    if (imageItems.length === 0) {
      setSharedItems(rawSharedItems);
      return;
    }
    setUploadingSharedImages(true);
    setSharedUploadError(null);
    Promise.all(
      imageItems.map(async (item) => {
        const uploaded = await uploadFileToApi("/files/upload", {
          uri: item.value,
          name: `shared-${Date.now()}.jpg`,
          type: "image/jpeg",
        });
        return { type: "image" as const, value: uploaded.url };
      })
    )
      .then((uploadedImages) => {
        if (cancelled) return;
        setSharedItems([...nonImageItems, ...uploadedImages]);
      })
      .catch(() => {
        if (cancelled) return;
        setSharedUploadError("Couldn't attach shared photos. Try adding them manually.");
        setSharedItems(nonImageItems);
      })
      .finally(() => {
        if (!cancelled) setUploadingSharedImages(false);
      });
    return () => {
      cancelled = true;
    };
  }, [rawSharedItems]);

  const { lead: realLead, isLoading } = useLead(leadId);
  // Lead-less mode with an existing customer: fetch the CRM record so parking,
  // access and property details pre-fill the intake (N25 customer → quote chain).
  const { contact: crmContact, isLoading: contactLoading } = useContact(
    !leadId ? contactId : undefined
  );

  // Lead-less mode: create a quote straight from a job description (optionally
  // attached to an existing CRM contact via contactId/contactName params).
  if (!leadId) {
    // Hold rendering until the contact resolves so the pre-fill lands in the
    // initial form state rather than racing the electrician's typing.
    if (contactId && contactLoading) {
      return (
        <Screen>
          <Header title="Quote intake" onBack={() => router.back()} />
          <Text variant="caption" color="secondary" align="center">
            Loading customer…
          </Text>
        </Screen>
      );
    }
    const contact = contactId
      ? {
          id: contactId,
          name: crmContact?.name ?? contactName ?? "",
          parkingNotes: crmContact?.parkingNotes,
          accessNotes: crmContact?.accessNotes,
          propertyType: crmContact?.propertyType,
          bedrooms: crmContact?.bedrooms,
        }
      : undefined;

    if (uploadingSharedImages) {
      return (
        <Screen>
          <Header title="Quote intake" onBack={() => router.back()} />
          <Text variant="caption" color="secondary" align="center">
            Attaching shared photos…
          </Text>
        </Screen>
      );
    }

    const handleComplete = async (intake: QuoteIntakeData) => {
      const survey = compact({
        propertyType: intake.propertyType,
        bedrooms: intake.bedrooms,
        cuLocation: intake.cuLocation,
        parking: intake.parking,
        access: intake.access,
        electricianNotes: intake.notes,
      });
      await generateQuoteAsync({
        description: intake.description ?? "",
        customerName: intake.customerName || undefined,
        contactId: intake.contactId,
        propertyType: intake.propertyType || undefined,
        siteSurvey: Object.keys(survey).length > 0 ? survey : undefined,
      });
      startGeneration();
      router.replace("/(trade)/quotes");
    };

    return (
      <QuoteIntakeScreen
        contact={contact}
        sharedItems={sharedItems}
        sharedUploadError={sharedUploadError}
        onBack={() => router.back()}
        onComplete={handleComplete}
      />
    );
  }

  if (!realLead) {
    // Never render a blank route: show a loading state while the lead resolves.
    return (
      <Screen>
        <Header title="Quote intake" onBack={() => router.back()} />
        <Text variant="caption" color="secondary" align="center">
          {isLoading ? "Loading lead…" : "This lead could not be loaded."}
        </Text>
      </Screen>
    );
  }

  const handleComplete = async (intake: QuoteIntakeData) => {
    const captured = (realLead.structuredData as Record<string, unknown> | undefined) ?? {};

    // Persist the tradesperson's review to the lead before generating the quote.
    const electricianIntake = compact({
      propertyType: intake.propertyType,
      bedrooms: intake.bedrooms,
      cuLocation: intake.cuLocation,
      parking: intake.parking,
      access: intake.access,
      notes: intake.notes,
    });
    await updateLead(realLead.id, {
      structuredData: {
        ...captured,
        electricianIntake,
      },
    });

    // Wire intake photos to the lead so the backend vision step can caption
    // them when the OVHcloud route is configured. Fail-open on attachment errors.
    if (intake.photos.length > 0) {
      await attachIntakePhotos(realLead.id, intake.photos);
    }

    await generateQuoteAsync({
      quoteRequestId: realLead.id,
      description: intake.notes,
      propertyType: intake.propertyType || undefined,
      siteSurvey: {
        ...captured,
        ...electricianIntake,
        ...(intake.notes ? { electricianNotes: intake.notes } : {}),
      },
    });
    startGeneration();
    router.replace("/(trade)/quotes");
  };

  return <QuoteIntakeScreen lead={realLead} onBack={() => router.back()} onComplete={handleComplete} />;
}
