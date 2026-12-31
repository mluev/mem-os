import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { forgetEverything, sessionClient } from "./api/session";
import { Toaster } from "./components/ui";
import { savedTheme } from "./lib/theme";
import { router } from "./router";
import "./styles/globals.css";

window.addEventListener("memkit:unauthorized", forgetEverything);

// Before the first paint, so that signing in and invitations use it too.
document.documentElement.dataset.theme = savedTheme();

const root = document.getElementById("root");
if (!root) throw new Error("Missing root element");
createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={sessionClient}>
      <RouterProvider router={router} />
      <Toaster richColors position="bottom-right" />
    </QueryClientProvider>
  </StrictMode>,
);
