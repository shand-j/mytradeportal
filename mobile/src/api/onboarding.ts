import { api, ApiError } from "../lib/apiClient";
import { loginWithToken, ApiUser } from "./auth";
import type { BillingPlanKey } from "./billing";

/** Data collected by the onboarding wizard, needed to provision a real tenant. */
export type RegisterBusinessInput = {
  fullName: string;
  email: string;
  password: string;
  phone?: string;
  role?: string;
  termsAccepted: boolean;
  planKey: BillingPlanKey;
  tradingName: string;
  /** Trading address/postcode captured in onboarding; persisted on the tenant. */
  address?: string;
  postcode?: string;
  identity?: Record<string, unknown>;
  compliance?: Record<string, unknown>;
  services?: string[];
  /** Branding choices (primaryColor is snakeized to primary_color on the wire). */
  branding?: Record<string, unknown>;
  /** Tax step answers (vatRegistered etc.) — drive quote/invoice VAT rates. */
  tax?: Record<string, unknown>;
};

type SignupResponse = {
  tenantSlug: string;
};

/**
 * Provision the tenant + admin via the public, rate-limited signup endpoint.
 * The setup token is injected server-side there (#689) — the app must never
 * carry that secret. Slug generation/collision retry is server-side too.
 */
async function signupBusiness(input: RegisterBusinessInput): Promise<string> {
  const result = await api.post<SignupResponse>(
    "/auth/signup",
    {
      businessName: input.tradingName,
      fullName: input.fullName,
      email: input.email,
      password: input.password,
      phone: input.phone,
      address: input.address,
      postcode: input.postcode,
      planKey: input.planKey,
      interval: "month",
      termsAccepted: input.termsAccepted,
      source: "native_onboarding",
    },
    { auth: false }
  );
  return result.tenantSlug;
}

async function completeStep(step: string, value: Record<string, unknown>): Promise<void> {
  await api.patch(`/onboarding/step/${step}`, { step, value });
}

/**
 * Launch, recovering once from a "pending steps" rejection (#702): the API
 * commits each step after its response is sent, so the launch call can read
 * progress before the last step's commit lands (or a step write was lost to
 * an overlapping stale read). Re-recording the steps is idempotent, and by
 * the retry the earlier commits have landed, so a fresh signup launches on
 * the first attempt instead of bouncing the user back through the wizard.
 */
async function launchOnboarding(recordSteps: () => Promise<void>): Promise<void> {
  await recordSteps();
  try {
    await api.post("/onboarding/launch");
  } catch (err) {
    if (
      err instanceof ApiError &&
      err.status === 400 &&
      err.detail.toLowerCase().includes("pending steps")
    ) {
      await recordSteps();
      await api.post("/onboarding/launch");
      return;
    }
    throw err;
  }
}

/**
 * The branding step can stage a picked logo (a local file URI) for upload
 * after registration. The URI is meaningless server-side, so it is stripped
 * before the branding step is recorded.
 */
function withoutLogoAsset(branding: Record<string, unknown>): Record<string, unknown> {
  const { logoAsset: _staged, ...rest } = branding;
  return rest;
}

export type OnboardingStatus = {
  status: string;
  onboardingProgress: Record<string, { completed: boolean; value: Record<string, unknown> }>;
  launchEnabled: boolean;
  pendingSteps: string[];
};

/**
 * Pre-flight duplicate-account check for the wizard's email step, so a user
 * who already has an account finds out while typing their email rather than
 * at the final registration step. Returns true when the email is free.
 */
export async function checkEmailAvailability(email: string): Promise<boolean> {
  const result = await api.get<{ email: string; available: boolean }>(
    `/auth/email-availability?email=${encodeURIComponent(email)}`,
    { auth: false }
  );
  return result.available;
}

export async function getOnboardingStatus(): Promise<OnboardingStatus> {
  return api.get<OnboardingStatus>("/onboarding/status");
}

/**
 * Resume path for users whose tenant already exists but whose onboarding
 * never completed (e.g. registration partially failed): re-record the wizard
 * steps and launch. Idempotent — the step endpoint overwrites.
 */
export async function completeOnboardingSteps(
  data: Record<string, unknown>
): Promise<void> {
  const identity = (data.identity ?? {}) as Record<string, unknown>;
  const compliance = (data.compliance ?? {}) as Record<string, unknown>;
  const services = (data.services ?? {}) as Record<string, unknown>;
  const branding = (data.branding ?? {}) as Record<string, unknown>;
  const tax = (data.tax ?? {}) as Record<string, unknown>;
  await launchOnboarding(async () => {
    await completeStep("business_identity", identity);
    await completeStep("compliance", compliance);
    await completeStep("services", {
      services: (services.services as string[] | undefined) ?? [],
    });
    if (!branding.skipped && Object.keys(branding).length > 0) {
      await completeStep("branding", withoutLogoAsset(branding));
    }
    if (Object.keys(tax).length > 0) {
      await completeStep("tax", tax);
    }
  });
}

/**
 * Provision a real business from the wizard: create the tenant + admin user
 * via public signup, authenticate, record the launch-gate onboarding steps,
 * then launch. Resumes (rather than failing) when the email conflict turns
 * out to be this wizard's own earlier attempt (#225).
 */
export async function registerBusiness(input: RegisterBusinessInput): Promise<ApiUser> {
  let slug: string | undefined;
  let user: ApiUser | null = null;

  try {
    slug = await signupBusiness(input);
  } catch (err) {
    // Email conflict: the account already exists. When it's THIS user's own
    // account — an earlier attempt of this same wizard created the tenant
    // but died before finishing (double-tap, dropped connection, app kill) —
    // the wizard's credentials still log in, so resume below instead of
    // bouncing back: the step recording and launch are idempotent. A failed
    // login means the email genuinely belongs to someone else — rethrow the
    // 409 so the wizard surfaces the duplicate inline on the account step.
    if (
      err instanceof ApiError &&
      err.status === 409 &&
      err.detail.toLowerCase().includes("email")
    ) {
      try {
        const session = await loginWithToken(input.email, input.password);
        user = session.user;
      } catch {
        throw err;
      }
    } else {
      throw err;
    }
  }

  if (!user) {
    const session = await loginWithToken(input.email, input.password, slug);
    user = session.user;
  }

  await launchOnboarding(async () => {
    await completeStep("business_identity", input.identity ?? { tradingName: input.tradingName });
    await completeStep("compliance", input.compliance ?? {});
    await completeStep("services", { services: input.services ?? [] });
    if (input.branding) {
      await completeStep("branding", withoutLogoAsset(input.branding));
    }
    if (input.tax) {
      await completeStep("tax", input.tax);
    }
  });

  return user;
}


