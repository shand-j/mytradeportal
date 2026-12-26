import { api } from "../lib/apiClient";

export type AccountDeletionChannel = {
  channel: "paddle" | "app_store";
  subscriptionId: string;
  status: string;
  expiresAt: string | null;
  autoRenewEnabled: boolean | null;
  acknowledgement: string;
  disclosure: string;
};

export type AccountDeletionDisclosure = {
  tenantId: string;
  requiredAcknowledgements: string[];
  localAccessDisclosure: string;
  retentionDisclosure: string;
  billingChannels: AccountDeletionChannel[];
};

export type AccountDeletionInput = {
  password: string;
  confirmSlug: string;
  reason?: string;
  acknowledgements: string[];
};

export type AccountDeletionResult = {
  tenantId: string;
  status: string;
  deletedAt: string;
  usersDeactivated: number;
  customersDeactivated: number;
  contactsAnonymised: number;
  tokensRevoked: number;
  paddleSubscriptionCancelled: boolean;
  paddleCancellationPending: boolean;
  appStoreRevocationRequired: boolean;
  appStoreNote: string | null;
  stripeAccountDetached: boolean;
  providerErrors: string[];
  confirmationEmailSent: boolean;
};

export async function fetchAccountDeletionDisclosure(): Promise<AccountDeletionDisclosure> {
  return api.get<AccountDeletionDisclosure>("/users/me/deletion-disclosure");
}

export async function deleteAccount(
  input: AccountDeletionInput
): Promise<AccountDeletionResult> {
  return api.post<AccountDeletionResult>("/users/me/delete", input);
}

export type CustomerDeletionDisclosure = {
  requiredAcknowledgements: string[];
  accessDisclosure: string;
  retentionDisclosure: string;
};

export type CustomerDeletionInput = {
  confirmEmail: string;
  password?: string;
  verificationSecret?: string;
  acknowledgements: string[];
};

export type CustomerDeletionResult = {
  customerId: string;
  tenantId: string;
  status: string;
  deletedAt: string;
  tokensRevoked: number;
  confirmationEmailSent: boolean;
  quoteRequestsAnonymised: number;
  communicationsAnonymised: number;
  notificationsDeleted: number;
  mediaAssetsDeleted: number;
  mediaObjectsFailed: number;
};

export type CustomerDeletionVerificationResponse = {
  expiresAt: string;
};

export async function fetchCustomerDeletionDisclosure(): Promise<CustomerDeletionDisclosure> {
  return api.get<CustomerDeletionDisclosure>("/customer/me/deletion-disclosure");
}

export async function requestCustomerDeletionVerification(): Promise<CustomerDeletionVerificationResponse> {
  return api.post<CustomerDeletionVerificationResponse>(
    "/customer/me/request-deletion-verification",
    {}
  );
}

export async function deleteCustomerAccount(
  input: CustomerDeletionInput
): Promise<CustomerDeletionResult> {
  return api.post<CustomerDeletionResult>("/customer/me/delete", input);
}
