import { ComponentType, useEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Header } from "../../components/ui/Header";
import { Screen } from "../../components/ui/Screen";
import { Text } from "../../components/ui/Text";
import { useAuth } from "../../contexts/AuthContext";
import { useBusiness } from "../../theme/ThemeProvider";
import { ApiError } from "../../lib/apiClient";
import { onboardingDraftStorage } from "../../lib/onboardingDraftStorage";
import { uploadTenantLogo, type LogoAsset } from "../../api/businesses";
import {
  RegisterBusinessInput,
  completeOnboardingSteps,
  getOnboardingStatus,
} from "../../api/onboarding";
import { AccountStep } from "./steps/AccountStep";
import { AddressServiceAreaStep } from "./steps/AddressServiceAreaStep";
import { BankDetailsStep } from "./steps/BankDetailsStep";
import { BrandingStep } from "./steps/BrandingStep";
import { BusinessIdentityStep } from "./steps/BusinessIdentityStep";
import { CardPaymentsStep } from "./steps/CardPaymentsStep";
import { ComplianceStep } from "./steps/ComplianceStep";
import { PlanPaymentStep } from "./steps/PlanPaymentStep";
import { ReviewLaunchStep } from "./steps/ReviewLaunchStep";
import { ServicesStep } from "./steps/ServicesStep";
import { TaxVatStep } from "./steps/TaxVatStep";
import { WelcomeStep } from "./steps/WelcomeStep";

type WizardStepProps = {
  data?: Record<string, unknown>;
  onNext: (data?: Record<string, unknown>) => void;
  isFinalizing?: boolean;
  /** Plan step only: registration has already persisted the selected tier. */
  selectionLocked?: boolean;
  /** Account step only: set when the final registration attempt hit a
   * duplicate-email 409, so the conflict is shown inline under the field. */
  emailTaken?: boolean;
};

const STEPS: { key: string; label: string; component: ComponentType<WizardStepProps> }[] = [
  { key: "welcome", label: "Welcome", component: WelcomeStep },
  { key: "account", label: "Account", component: AccountStep },
  { key: "identity", label: "Identity", component: BusinessIdentityStep },
  { key: "address", label: "Address", component: AddressServiceAreaStep },
  { key: "tax", label: "Tax", component: TaxVatStep },
  { key: "compliance", label: "Compliance", component: ComplianceStep },
  { key: "services", label: "Services", component: ServicesStep },
  { key: "branding", label: "Branding", component: BrandingStep },
  { key: "plan", label: "Plan", component: PlanPaymentStep },
  { key: "review", label: "Review", component: ReviewLaunchStep },
  // Post-registration steps: the tenant exists from the review step, so bank
  // details (always) and the card-payments gate save straight to it (#188/189).
  { key: "bank_details", label: "Bank details", component: BankDetailsStep },
  { key: "card_payments", label: "Card payments", component: CardPaymentsStep },
];

/** Map the collected wizard data into the shape the backend needs to provision. */
function buildRegisterInput(data: Record<string, unknown>): RegisterBusinessInput | null {
  const account = (data.account ?? {}) as Record<string, unknown>;
  const identity = (data.identity ?? {}) as Record<string, unknown>;
  const compliance = (data.compliance ?? {}) as Record<string, unknown>;
  const services = (data.services ?? {}) as Record<string, unknown>;
  const branding = (data.branding ?? {}) as Record<string, unknown>;
  const address = (data.address ?? {}) as Record<string, unknown>;
  const plan = (data.plan ?? {}) as Record<string, unknown>;

  const email = account.email as string | undefined;
  const password = account.password as string | undefined;
  const fullName = account.fullName as string | undefined;
  const planKey = plan.planKey;
  if (!email || !password || !fullName) return null;
  if (planKey !== "sole_trader" && planKey !== "pro" && planKey !== "team") return null;

  return {
    fullName,
    email,
    password,
    phone: account.phone as string | undefined,
    role: account.role as string | undefined,
    termsAccepted: account.termsAccepted === true,
    planKey,
    tradingName: (identity.tradingName as string | undefined) ?? "My Electrical Business",
    address: (address.address as string | undefined) ?? undefined,
    postcode: (address.postcode as string | undefined) ?? undefined,
    tax: data.tax as Record<string, unknown> | undefined,
    identity,
    compliance,
    services: (services.services as string[] | undefined) ?? [],
    branding: branding.skipped ? undefined : branding,
  };
}

export function OnboardingStepperScreen() {
  const { business } = useBusiness();
  const { logout, finishRegistration, completeOnboarding, startRegistration, loading } = useAuth();
  const router = useRouter();
  const { resume } = useLocalSearchParams<{ resume?: string }>();
  // Resume mode: user logged back in with a tenant that never finished
  // onboarding. The tenant already exists, so skip straight to the review
  // step and re-record the server-side steps instead of re-registering.
  const isResume = resume === "1";
  const [stepIndex, setStepIndex] = useState(() =>
    isResume ? STEPS.findIndex((s) => s.key === "review") : 0
  );
  const [data, setData] = useState<Record<string, unknown>>({});
  const [error, setError] = useState<string | null>(null);
  // Set when the review-step registration 409'd on a duplicate email: the
  // wizard jumps back to the account step, which shows the conflict inline.
  const [emailConflict, setEmailConflict] = useState(false);
  // The tenant is registered when leaving the review step. The selected plan is
  // already persisted; StoreKit purchases start after onboarding is complete.
  const [registered, setRegistered] = useState(isResume);
  const [draftHydrated, setDraftHydrated] = useState(false);
  const scrollRef = useRef<ScrollView>(null);
  // Registration at the review step is 7 sequential network calls; without a
  // guard a second tap fires a parallel registration that 409s against the
  // first and the wizard jumps back to the account step (#225).
  const submittingRef = useRef(false);
  // Final plan-step completion is a one-way transition into the app shell.
  // Guard it so rapid double taps stay idempotent and don't leak into the
  // destination screen while navigation settles.
  const finalizingRef = useRef(false);
  const [isFinalizing, setIsFinalizing] = useState(false);
  const finalizeNavigationTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (isResume) {
      setDraftHydrated(true);
      return;
    }
    void onboardingDraftStorage.load().then((draft) => {
      if (draft) {
        const reviewIndex = STEPS.findIndex((step) => step.key === "review");
        setStepIndex(Math.max(0, Math.min(draft.stepIndex, reviewIndex)));
        setData(draft.data);
      }
      startRegistration("trade");
      setDraftHydrated(true);
    });
  }, [isResume, startRegistration]);

  useEffect(() => {
    if (!draftHydrated || isResume || registered) return;
    void onboardingDraftStorage.save({ stepIndex, data });
  }, [data, draftHydrated, isResume, registered, stepIndex]);

  // Prefill the wizard from the server-side onboarding progress so the review
  // summary (and any back-navigation) shows what was already captured.
  useEffect(() => {
    if (!isResume) return;
    void (async () => {
      try {
        const status = await getOnboardingStatus();
        const progress = status.onboardingProgress ?? {};
        const keyMap: Record<string, string> = {
          business_identity: "identity",
          compliance: "compliance",
          services: "services",
          branding: "branding",
          tax: "tax",
          plan: "plan",
        };
        const prefill: Record<string, unknown> = {};
        for (const [backendKey, wizardKey] of Object.entries(keyMap)) {
          const entry = progress[backendKey];
          if (entry?.value) prefill[wizardKey] = entry.value;
        }
        if (Object.keys(prefill).length > 0) {
          setData((prev) => ({ ...prefill, ...prev }));
        }
      } catch {
        // Prefill is best-effort; the wizard works from empty data too.
      }
    })();
  }, [isResume]);

  // Step transitions must reset scroll — the outer ScrollView is the actual
  // scroller (inner step ScrollViews size to content), and remounting the step
  // alone doesn't reset it.
  useEffect(() => {
    scrollRef.current?.scrollTo({ y: 0, animated: false });
  }, [stepIndex]);

  useEffect(
    () => () => {
      if (finalizeNavigationTimeoutRef.current) {
        clearTimeout(finalizeNavigationTimeoutRef.current);
      }
    },
    []
  );

  const StepComponent = STEPS[stepIndex].component;
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === STEPS.length - 1;

  const goNext = async (stepData?: Record<string, unknown>) => {
    const merged = stepData ? { ...data, [STEPS[stepIndex].key]: stepData } : data;
    if (stepData) {
      setData(merged);
    }
    if (STEPS[stepIndex].key === "account") {
      // The user fixed (or re-confirmed) their email; drop any stale conflict.
      setEmailConflict(false);
    }
    if (STEPS[stepIndex].key === "review") {
      if (submittingRef.current) return;
      submittingRef.current = true;
      setError(null);
      try {
        if (!registered) {
          await finishRegistration(buildRegisterInput(merged));
        } else if (isResume) {
          await completeOnboardingSteps(merged);
        }
        await onboardingDraftStorage.clear();
        setRegistered(true);
        // A logo staged during the branding step can only upload now — the
        // tenant did not exist before registration. Best-effort: a failed
        // upload never blocks onboarding; Settings can re-upload later.
        const stagedLogo = (merged.branding as Record<string, unknown> | undefined)
          ?.logoAsset as LogoAsset | undefined;
        if (stagedLogo) {
          try {
            await uploadTenantLogo(stagedLogo);
          } catch {
            // Swallow: the logo is optional polish, not a launch gate.
          }
        }
      } catch (err) {
        if (
          err instanceof ApiError &&
          err.status === 409 &&
          err.detail.toLowerCase().includes("email")
        ) {
          // Duplicate account: back to the email step, shown inline there
          // with a link to log in — not as a banner that trails the user
          // through every screen.
          setError(null);
          setEmailConflict(true);
          setStepIndex(STEPS.findIndex((s) => s.key === "account"));
          return;
        }
        const message =
          err instanceof ApiError && err.status === 409
            ? `${err.detail} Log in from the home screen instead — onboarding will resume where you left off.`
            : err instanceof ApiError
              ? err.detail
              : err instanceof Error
                ? err.message
                : "We couldn't create your business account. Please try again.";
        setError(message);
        return;
      } finally {
        submittingRef.current = false;
      }
    }
    if (isLast) {
      if (finalizingRef.current) return;
      finalizingRef.current = true;
      setIsFinalizing(true);
      // Mark onboarding complete so the index route never bounces a finished
      // (esp. resumed) wizard back into /onboarding?resume=1 (#225).
      completeOnboarding();
      // Keep the disabled CTA visible for one tap cadence so a double-tap
      // cannot fall through onto the newly mounted dashboard tabs.
      const planData = (merged.plan ?? {}) as Record<string, unknown>;
      const destination =
        planData.showSubscriptionOptions === true ? "/paywall" : "/(trade)/dashboard";
      finalizeNavigationTimeoutRef.current = setTimeout(() => {
        router.replace(destination);
      }, 300);
    } else {
      setStepIndex((i) => i + 1);
    }
  };

  const goBack = () => {
    if (finalizingRef.current) return;
    // Errors belong to the step that raised them; don't trail them backwards.
    setError(null);
    if (isFirst) {
      void onboardingDraftStorage.clear();
      logout();
      router.replace("/");
    } else {
      setStepIndex((i) => Math.max(0, i - 1));
    }
  };

  return (
    <Screen>
      <Header title={business?.name ?? "Onboarding"} onBack={goBack} />

      <View style={styles.progress}>
        {STEPS.map((step, index) => (
          <View
            key={step.key}
            style={[
              styles.dot,
              index <= stepIndex && styles.dotActive,
              index < stepIndex && styles.dotCompleted,
            ]}
          />
        ))}
      </View>

      <Text variant="caption" color="secondary">
        Step {stepIndex + 1} of {STEPS.length}: {STEPS[stepIndex].label}
      </Text>

      {error && (
        <View style={styles.errorBanner}>
          <Text variant="caption" color="warning">
            {error}
          </Text>
        </View>
      )}

      {loading && (
        <Text testID="onboarding-provisioning" variant="caption" color="secondary">
          Creating your business account…
        </Text>
      )}

      <KeyboardAvoidingView
        style={styles.keyboardAvoider}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <ScrollView
          ref={scrollRef}
          style={styles.scroll}
          contentContainerStyle={styles.content}
          keyboardShouldPersistTaps="handled"
        >
          {!draftHydrated ? (
            <Text testID="onboarding-draft-loading" variant="body" color="secondary">
              Restoring your setup…
            </Text>
          ) : (
            <StepComponent
              key={stepIndex}
              // Steps normally receive only their own slice of the wizard state.
              // ReviewLaunchStep is the exception: it summarises earlier steps,
              // so it needs the root state (compliance/services/etc.) plus the
              // resume flag (its checklist marks the account complete when the
              // tenant already exists server-side).
              data={
                (STEPS[stepIndex].key === "review"
                  ? { ...data, __resume: isResume }
                  : data[STEPS[stepIndex].key]) as Record<string, unknown>
              }
              emailTaken={emailConflict}
              isFinalizing={isFinalizing && isLast}
              selectionLocked={registered && STEPS[stepIndex].key === "plan"}
              onNext={(stepData?: Record<string, unknown>) => {
                void goNext(stepData);
              }}
            />
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  progress: {
    flexDirection: "row",
    gap: 8,
    marginBottom: 24,
  },
  dot: {
    flex: 1,
    height: 6,
    borderRadius: 3,
    backgroundColor: "#E5E7EB",
  },
  dotActive: {
    backgroundColor: "#0F1E26",
  },
  dotCompleted: {
    opacity: 0.6,
  },
  scroll: {
    flex: 1,
  },
  keyboardAvoider: {
    flex: 1,
  },
  content: {
    gap: 16,
    paddingBottom: 24,
  },
  errorBanner: {
    marginTop: 8,
    padding: 12,
    borderRadius: 12,
    backgroundColor: "#FFFBEB",
  },
});
