import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";

import { sessionQueryKey } from "@/app/queryClient";
import { apiClient } from "@/shared/api/client";

import {
  OrganizationProvider,
  useOrganization,
} from "./OrganizationProvider";

function Probe() {
  const context = useOrganization();
  return (
    <output>
      {context.organizationName} / {context.businessSpaceName}
    </output>
  );
}

afterEach(() => {
  apiClient.setTenantContext(undefined);
});

describe("OrganizationProvider", () => {
  it("resolves only an organization and workspace present in the authenticated session", async () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(sessionQueryKey, {
      account_id: "account",
      email: "owner@example.test",
      roles: [],
      capabilities: [],
      default_organization_id: "org-id",
      organizations: [
        {
          id: "org-id",
          name: "光序组织",
          slug: "guangxu",
          role: "owner",
          capabilities: ["member:manage"],
          business_spaces: [
            {
              id: "space-id",
              name: "俄罗斯 / Ozon",
              slug: "ru-ozon",
              platform_code: "OZON",
            },
          ],
        },
      ],
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/o/guangxu/w/ru-ozon/imports"]}>
          <Routes>
            <Route
              path="/o/:organizationSlug/w/:workspaceSlug/*"
              element={
                <OrganizationProvider>
                  <Probe />
                </OrganizationProvider>
              }
            />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText("光序组织 / 俄罗斯 / Ozon"),
    ).toBeInTheDocument();
  });
});
