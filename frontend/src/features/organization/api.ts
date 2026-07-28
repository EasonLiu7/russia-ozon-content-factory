import { apiClient } from "@/shared/api/client";

export type OrganizationMember = {
  account_id: string;
  email: string;
  role: string;
  status: "active" | "frozen";
};

export type OrganizationInvitation = {
  id: string;
  email: string;
  role: string;
  status: "pending" | "accepted" | "expired" | "revoked";
  expires_at: string;
  invitation_token?: string;
};

export function listMembers(): Promise<OrganizationMember[]> {
  return apiClient.request("/api/v1/organizations/current/members");
}

export function freezeMember(accountId: string): Promise<OrganizationMember> {
  return apiClient.request(
    `/api/v1/organizations/current/members/${encodeURIComponent(accountId)}`,
    { json: { status: "frozen" }, method: "PATCH" },
  );
}

export function listInvitations(): Promise<OrganizationInvitation[]> {
  return apiClient.request("/api/v1/organizations/current/invitations");
}

export function createInvitation(payload: {
  email: string;
  role: string;
}): Promise<OrganizationInvitation> {
  return apiClient.request("/api/v1/organizations/current/invitations", {
    json: payload,
    method: "POST",
  });
}

export function revokeInvitation(invitationId: string): Promise<void> {
  return apiClient.request(
    `/api/v1/organizations/current/invitations/${encodeURIComponent(
      invitationId,
    )}`,
    { method: "DELETE" },
  );
}
