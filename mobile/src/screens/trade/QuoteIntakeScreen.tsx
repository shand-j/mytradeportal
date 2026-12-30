import { useEffect, useMemo, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, TextInput, View } from "react-native";
import { useRouter } from "expo-router";
import { Button } from "../../components/ui/Button";
import { AiProcessingNotice } from "../../components/ui/AiProcessingNotice";
import { Header } from "../../components/ui/Header";
import { OptionChips } from "../../components/ui/OptionChips";
import { PhotoAsset, PhotoPicker } from "../../components/ui/PhotoPicker";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { VoiceInputButton } from "../../components/ui/VoiceInputButton";
import { Lead } from "../../types";
import { useContactsList } from "../../api/contacts";
import { summariseForwardedMessages } from "../../api/quotes";
import { useIntakeCustomerStore } from "../../stores/intakeCustomerStore";
import { formatUrgency } from "../../lib/format";
import { BEDROOMS, PROPERTY_TYPES, matchBedrooms, matchPropertyType } from "../../lib/property";

/** A single item handed off from the iOS Share Extension (or a deep-link test). */
export type SharedIntakeItem =
  | { type: "text"; value: string }
  | { type: "url"; value: string }
  | { type: "image"; value: string };

const CU_LOCATIONS = ["Hallway", "Kitchen", "Garage", "Utility", "Under stairs", "Other"];

export type QuoteIntakeData = {
  propertyType: string;
  bedrooms: string;
  cuLocation: string;
  parking: string;
  access: string;
  notes: string;
  /** Uploaded photo asset URLs (MinIO/S3 keys). */
  photoUrls: string[];
  /** Lead-less mode: optional customer name for the generated contact. */
  customerName?: string;
  /** Lead-less mode: existing CRM contact to attach the quote to. */
  contactId?: string;
  /** Lead-less mode: plain-English job description (required). */
  description?: string;
};

export type QuoteIntakeScreenProps = {
  /** When omitted, the intake creates a quote without a lead. */
  lead?: Lead;
  /** Lead-less mode: prefill the customer from a CRM contact. */
  contact?: QuoteIntakeContact;
  /** Items shared in from another app, ready to become the job description. */
  sharedItems?: SharedIntakeItem[];
  /** Error attaching shared photos; non-image shared items are still available. */
  sharedUploadError?: string | null;
  onBack: () => void;
  onComplete: (intake: QuoteIntakeData) => void | Promise<void>;
};

/** CRM contact fields the intake pre-fills from (N25: customer → quote chain). */
export type QuoteIntakeContact = {
  id: string;
  name: string;
  parkingNotes?: string | null;
  accessNotes?: string | null;
  propertyType?: string | null;
  bedrooms?: number | null;
};

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** Normalise a consumer-unit location onto the intake chips. */
function matchCuLocation(value: unknown): string {
  const normalise = (s: string) =>
    s.toLowerCase().replace(/\bthe\b/g, "").replace(/[^a-z0-9]/g, "");
  const raw = normalise(asString(value));
  if (!raw) return "";
  const hit = CU_LOCATIONS.find((loc) => normalise(loc) === raw);
  return hit ?? "Other";
}

/**
 * Best-effort pre-fill of the intake from data already captured on the lead:
 * the electrician's own earlier intake, the customer wizard's property
 * profile/questionnaire, and facts the AI triage extracted from the chat.
 */
function buildInitialIntake(lead?: Lead, contact?: QuoteIntakeContact): QuoteIntakeData {
  if (!lead) {
    // Existing-customer chain: pre-fill site logistics + property details saved
    // on the CRM record so repeat quotes don't re-ask for them.
    return {
      propertyType: matchPropertyType(contact?.propertyType),
      bedrooms: matchBedrooms(contact?.bedrooms ?? ""),
      cuLocation: "",
      parking: asString(contact?.parkingNotes),
      access: asString(contact?.accessNotes),
      notes: "",
      photoUrls: [],
    };
  }
  const sd = lead.structuredData ?? {};
  const intake = asRecord(sd.electricianIntake ?? sd.electrician_intake);
  const property = asRecord(sd.property);
  const questionnaire = asRecord(sd.questionnaire);
  const aiExtracted = asRecord(sd.aiExtracted ?? sd.ai_extracted);

  const propertyType =
    matchPropertyType(intake.propertyType) ||
    matchPropertyType(property.type) ||
    matchPropertyType(aiExtracted.propertyType ?? aiExtracted.property_type);

  const bedrooms =
    matchBedrooms(intake.bedrooms) ||
    matchBedrooms(property.bedrooms) ||
    matchBedrooms(aiExtracted.bedrooms);

  const parkingFlag = property.parking ?? aiExtracted.parking;
  const aiParkingNote =
    typeof aiExtracted.parking === "string" &&
    !["yes", "no", "true", "false"].includes(aiExtracted.parking.toLowerCase())
      ? aiExtracted.parking
      : "";
  let parking =
    asString(intake.parking) ||
    aiParkingNote ||
    asString(aiExtracted.parkingNotes) ||
    asString(aiExtracted.accessNotes);
  if (!parking) {
    if (parkingFlag === true || asString(parkingFlag).toLowerCase() === "yes") {
      parking = "Customer indicated parking is available";
    } else if (parkingFlag === false || asString(parkingFlag).toLowerCase() === "no") {
      parking = "Customer indicated no parking";
    }
  }

  const knownIssues = Array.isArray(property.knownIssues)
    ? property.knownIssues.filter((v): v is string => typeof v === "string")
    : [];
  const accessParts: string[] = [];
  if (property.flatAccess === true) accessParts.push("Flat access confirmed");
  if (property.flatAccess === false) accessParts.push("No flat access");
  if (knownIssues.length > 0) accessParts.push(`Known issues: ${knownIssues.join(", ")}`);
  const access = asString(intake.access) || accessParts.join(". ");

  // Category-specific location hints for consumer-unit / fuse-board jobs.
  const locationHint =
    intake.cuLocation ||
    questionnaire.location ||
    questionnaire.consumer_unit_location ||
    questionnaire.fuse_board_location ||
    questionnaire.board_location ||
    aiExtracted.cuLocation ||
    aiExtracted.consumerUnitLocation ||
    aiExtracted.cu_location ||
    aiExtracted.consumer_unit_location;
  const cuLocation = matchCuLocation(locationHint);

  return {
    propertyType,
    bedrooms,
    cuLocation,
    parking,
    access,
    notes: asString(intake.notes) || lead.note || "",
    photoUrls: [],
  };
}

export function QuoteIntakeScreen({
  lead,
  contact,
  sharedItems,
  sharedUploadError,
  onBack,
  onComplete,
}: QuoteIntakeScreenProps) {
  const router = useRouter();
  const initial = useMemo(() => buildInitialIntake(lead, contact), [lead, contact]);
  const { contacts } = useContactsList();
  const pendingCustomer = useIntakeCustomerStore((s) => s.pending);
  const clearPendingCustomer = useIntakeCustomerStore((s) => s.clear);
  const [selectedContact, setSelectedContact] = useState<QuoteIntakeContact | undefined>(contact);
  const [customerName, setCustomerName] = useState(contact?.name ?? "");
  const [pickerOpen, setPickerOpen] = useState(false);
  const [description, setDescription] = useState("");
  const [summarising, setSummarising] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [propertyType, setPropertyType] = useState(initial.propertyType);
  const [bedrooms, setBedrooms] = useState(initial.bedrooms);
  const [cuLocation, setCuLocation] = useState(initial.cuLocation);
  const [parking, setParking] = useState(initial.parking);
  const [access, setAccess] = useState(initial.access);
  const [notes, setNotes] = useState(initial.notes);
  const [photos, setPhotos] = useState<PhotoAsset[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hasSharedItems = (sharedItems?.length ?? 0) > 0;

  // Every intake field is optional: anything left unset is omitted from the
  // site survey and the AI estimates it. Without a lead, the plain-English
  // job description is the only required input (backend needs >= 5 chars).
  const canComplete = lead ? true : description.trim().length >= 5;

  const filteredContacts = useMemo(() => {
    const q = customerName.trim().toLowerCase();
    const sorted = [...contacts].sort((a, b) => a.name.localeCompare(b.name));
    if (!q) return sorted;
    return sorted.filter((c) =>
      [c.name, c.email, c.phone, c.postcode].some((field) => field?.toLowerCase().includes(q))
    );
  }, [contacts, customerName]);

  // Selecting an existing customer pre-fills the site logistics saved on their
  // CRM record (same chain as the contactId route entry) without clobbering
  // anything the electrician already typed.
  const applyContact = (selected: QuoteIntakeContact) => {
    setSelectedContact(selected);
    setCustomerName(selected.name);
    setPickerOpen(false);
    if (selected.propertyType && !propertyType) {
      setPropertyType(matchPropertyType(selected.propertyType));
    }
    if (selected.bedrooms && !bedrooms) setBedrooms(matchBedrooms(selected.bedrooms));
    if (selected.parkingNotes && !parking) setParking(selected.parkingNotes);
    if (selected.accessNotes && !access) setAccess(selected.accessNotes);
  };

  // Returning from Add New Customer: pick up the saved contact and pre-select it.
  useEffect(() => {
    if (lead || !pendingCustomer) return;
    clearPendingCustomer();
    applyContact(pendingCustomer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lead, pendingCustomer]);

  const handleAddCustomer = () => {
    setPickerOpen(false);
    router.push(
      `/(trade)/manual-lead?returnTo=quote-intake&name=${encodeURIComponent(customerName.trim())}`
    );
  };

  const sharedTextItems = useMemo(
    () =>
      (sharedItems ?? [])
        .filter((item): item is { type: "text" | "url"; value: string } =>
          ["text", "url"].includes(item.type)
        )
        .map((item) => item.value),
    [sharedItems]
  );

  const summariseSharedItems = async () => {
    if (sharedTextItems.length === 0 || summarising) return;
    setSummarising(true);
    setSummaryError(null);
    try {
      const summary = await summariseForwardedMessages(sharedTextItems);
      setDescription(summary);
    } catch (err) {
      setSummaryError(err instanceof Error ? err.message : "Couldn't summarise these messages.");
    } finally {
      setSummarising(false);
    }
  };

  // Pre-load shared images as uploaded photo assets so they appear in the picker.
  useEffect(() => {
    const imageUris = (sharedItems ?? [])
      .filter((item): item is { type: "image"; value: string } => item.type === "image")
      .map((item) => item.value);
    if (imageUris.length === 0) return;
    setPhotos((prev) => {
      const existing = new Set(prev.map((p) => p.url));
      const next = imageUris
        .filter((uri) => !existing.has(uri))
        .map((uri, index) => ({ url: uri, key: `shared-image-${index}-${Date.now()}` }));
      return [...prev, ...next];
    });
  }, [sharedItems]);

  const handleComplete = async () => {
    if (!canComplete) return;
    setSubmitting(true);
    setError(null);
    try {
      // Generation runs asynchronously on the backend; onComplete returns as
      // soon as the job is accepted (202) and the app navigates back to the
      // quotes/leads list, where a banner tracks progress.
      await onComplete({
        propertyType,
        bedrooms,
        cuLocation,
        parking,
        access,
        notes,
        photoUrls: photos.map((p) => p.url),
        customerName: (selectedContact?.name ?? customerName).trim(),
        contactId: selectedContact?.id,
        description: description.trim(),
      });
    } catch {
      setError(
        "We couldn't start the AI quote. AI quoting may not be enabled — try again or build the quote manually."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Screen>
      <Header testID="intake-back" title="Quote intake" onBack={onBack} />

      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <ScrollView
          className="flex-1"
          contentContainerClassName="gap-3 pb-4"
          keyboardShouldPersistTaps="handled"
        >
        {lead ? (
          <View className="rounded-2xl bg-slate-100 p-4 gap-2">
            <Text variant="body" weight="semibold">
              {lead.title}
            </Text>
            <Text variant="caption" color="secondary">
              {lead.customerName} · {lead.postcode} · {formatUrgency(lead.urgency)}
            </Text>
          </View>
        ) : (
          <>
            <View className="rounded-2xl bg-slate-100 p-4 gap-2">
              <Text variant="body" weight="semibold">
                Customer
              </Text>
              {selectedContact ? (
                <View className="flex-row items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3">
                  <View className="flex-1">
                    <Text testID="intake-selected-customer" variant="body" numberOfLines={1}>
                      {selectedContact.name}
                    </Text>
                    <Text variant="caption" color="secondary">
                      Existing customer
                    </Text>
                  </View>
                  <Button
                    testID="intake-change-customer"
                    title="Change"
                    size="sm"
                    variant="outline"
                    onPress={() => {
                      setSelectedContact(undefined);
                      setPickerOpen(true);
                    }}
                  />
                </View>
              ) : (
                <>
                  <TextInput
                    testID="intake-customer-name"
                    className="h-12 rounded-xl border border-slate-200 bg-white px-4 text-base text-slate-900"
                    placeholder="Search customers or type a name"
                    value={customerName}
                    onChangeText={(text) => {
                      setCustomerName(text);
                      setPickerOpen(true);
                    }}
                    onFocus={() => setPickerOpen(true)}
                    onBlur={() => setTimeout(() => setPickerOpen(false), 150)}
                  />
                  {pickerOpen && (
                    <View className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                      {filteredContacts.slice(0, 5).map((option) => (
                        <Pressable
                          key={option.id}
                          testID={`intake-customer-option-${option.id}`}
                          onPress={() => applyContact(option)}
                        >
                          <View className="gap-0.5 border-b border-slate-100 px-4 py-3">
                            <Text variant="body" numberOfLines={1}>
                              {option.name}
                            </Text>
                            {[option.phone, option.email, option.postcode].some(Boolean) && (
                              <Text variant="caption" color="secondary" numberOfLines={1}>
                                {[option.phone, option.email, option.postcode]
                                  .filter(Boolean)
                                  .join(" · ")}
                              </Text>
                            )}
                          </View>
                        </Pressable>
                      ))}
                      <Pressable testID="intake-add-customer" onPress={handleAddCustomer}>
                        <View className="px-4 py-3">
                          <Text variant="body" color="primary">
                            + Add new customer
                          </Text>
                        </View>
                      </Pressable>
                    </View>
                  )}
                </>
              )}
            </View>

            {hasSharedItems && (
              <View className="rounded-2xl bg-primary-50 p-4 gap-3">
                <Text variant="body" weight="semibold">
                  Shared from Messages
                </Text>
                <Text variant="caption" color="secondary">
                  {sharedItems?.length} item{(sharedItems?.length ?? 0) === 1 ? "" : "s"} shared in.
                  Review and edit the summary before generating the quote.
                </Text>
                {sharedTextItems.length > 0 && description === "" && !summarising && (
                  <Button
                    testID="intake-summarise-shared"
                    title="Summarise shared messages with AI"
                    size="sm"
                    variant="outline"
                    onPress={() => void summariseSharedItems()}
                  />
                )}
                {summarising && (
                  <Text testID="intake-summarising" variant="caption" color="secondary">
                    Summarising shared messages…
                  </Text>
                )}
                {summaryError && (
                  <Text testID="intake-summary-error" variant="caption" color="warning">
                    {summaryError}
                  </Text>
                )}
                {sharedUploadError && (
                  <Text testID="intake-shared-upload-error" variant="caption" color="warning">
                    {sharedUploadError}
                  </Text>
                )}
                <Text variant="caption" color="secondary">
                  Shared content is sent to our AI service to produce this draft. Make sure you have
                  consent to share any customer messages or photos.
                </Text>
              </View>
            )}

            <View className="rounded-2xl bg-slate-100 p-4 gap-2">
              <View className="flex-row items-center justify-between">
                <Text variant="body" weight="semibold">
                  Job description *
                </Text>
                <VoiceInputButton
                  testID="intake-description-voice"
                  value={description}
                  onChangeText={setDescription}
                />
              </View>
              <TextInput
                testID="intake-description"
                className="h-24 rounded-xl border border-slate-200 bg-white px-4 pt-3 text-base text-slate-900"
                placeholder="Describe the job in plain English, e.g. Replace consumer unit in a 3-bed semi…"
                value={description}
                onChangeText={setDescription}
                multiline
                textAlignVertical="top"
              />
            </View>
          </>
        )}

        <View className="rounded-2xl bg-primary-50 p-4">
          <Text variant="caption" color="secondary">
            Everything below is optional. Leave a field on “Not sure” (or blank) and the AI will
            estimate it from the job description.
          </Text>
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            Property type
          </Text>
          <OptionChips
            testIDPrefix="intake-property-type"
            options={PROPERTY_TYPES}
            selected={propertyType}
            onSelect={setPropertyType}
          />
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            Bedrooms
          </Text>
          <OptionChips
            testIDPrefix="intake-bedrooms"
            options={BEDROOMS}
            selected={bedrooms}
            onSelect={setBedrooms}
          />
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            Consumer unit location
          </Text>
          <OptionChips
            testIDPrefix="intake-cu-location"
            options={CU_LOCATIONS}
            selected={cuLocation}
            onSelect={setCuLocation}
          />
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Access & parking
          </Text>
          <TextInput
            testID="intake-parking"
            className="h-12 rounded-xl border border-slate-200 bg-white px-4 text-base text-slate-900"
            placeholder="Optional — e.g. Driveway parking, key-safe code 1234"
            value={parking}
            onChangeText={setParking}
          />
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Site access notes
          </Text>
          <TextInput
            testID="intake-access"
            className="h-20 rounded-xl border border-slate-200 bg-white px-4 pt-3 text-base text-slate-900"
            placeholder="Optional — access restrictions, pets, working hours..."
            value={access}
            onChangeText={setAccess}
            multiline
            textAlignVertical="top"
          />
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-2">
          <Text variant="body" weight="semibold">
            Additional notes
          </Text>
          <TextInput
            className="h-20 rounded-xl border border-slate-200 bg-white px-4 pt-3 text-base text-slate-900"
            placeholder="Customer mention, existing damage, special requests..."
            value={notes}
            onChangeText={setNotes}
            multiline
            textAlignVertical="top"
          />
        </View>

        <View className="rounded-2xl bg-slate-100 p-4 gap-3">
          <Text variant="body" weight="semibold">
            Photos
          </Text>
          <PhotoPicker testID="intake-photo-picker" photos={photos} onChange={setPhotos} />
        </View>

        {error && (
          <View className="rounded-2xl bg-amber-50 p-4">
            <Text testID="intake-error" variant="caption" color="warning">
              {error}
            </Text>
          </View>
        )}
        </ScrollView>

        <View className="border-t border-slate-200 bg-white pt-4 pb-2 gap-3">
          <AiProcessingNotice context="generate" />
          <Button
            testID="intake-generate-quote"
            title={submitting ? "Starting…" : "Generate AI quote"}
            onPress={handleComplete}
            disabled={!canComplete || submitting}
          />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}
