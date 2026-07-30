import type { QueryClient } from "@tanstack/react-query";

import { apiClient } from "@/shared/api/client";

import type {
  AuthenticatedUser,
  ChangePasswordPayload,
  LoginCredentials,
} from "./types";

export async function login(credentials: LoginCredentials): Promise<void> {
  await apiClient.request<void>("/api/v1/auth/login", {
    json: credentials,
    method: "POST",
  });
}

export async function logout(queryClient: QueryClient): Promise<void> {
  await apiClient.request<void>("/api/v1/auth/logout", { method: "POST" });
  queryClient.clear();
}

export function getCurrentUser(): Promise<AuthenticatedUser> {
  return apiClient.request<AuthenticatedUser>("/api/v1/auth/me");
}

export async function changePassword(
  payload: ChangePasswordPayload,
): Promise<void> {
  await apiClient.request<void>("/api/v1/auth/change-password", {
    json: payload,
    method: "POST",
  });
}
