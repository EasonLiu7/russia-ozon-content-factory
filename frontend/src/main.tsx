import { createAppQueryClient } from "@/app/queryClient";
import { AppProviders } from "@/app/AppProviders";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";

import App from "./App";
import "./styles.css";

const queryClient = createAppQueryClient();
const router = createBrowserRouter([
  {
    element: (
      <AppProviders queryClient={queryClient}>
        <App />
      </AppProviders>
    ),
    path: "*",
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
