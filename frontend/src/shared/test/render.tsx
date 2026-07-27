import type { PropsWithChildren, ReactElement } from "react";
import { render, type RenderOptions, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

type AppRenderOptions = Omit<RenderOptions, "wrapper"> & {
  route?: string;
};

export function renderWithAppProviders(
  ui: ReactElement,
  { route = "/", ...options }: AppRenderOptions = {},
) {
  function AppProviders({ children }: PropsWithChildren) {
    return <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>;
  }

  return render(ui, { wrapper: AppProviders, ...options });
}

export { screen };
