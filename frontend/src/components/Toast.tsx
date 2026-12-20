/**
 * Toasts for MIZAN, drawn by sonner. `useToast().addToast` keeps the shape
 * every page already calls, so no call site changes.
 */

import { Toaster, toast } from "sonner";
import { useTheme } from "../hooks/useTheme";

export interface ToastInput {
  type: "success" | "error" | "warning" | "info";
  title: string;
  description?: string;
  /** One button in the toast, such as Undo. */
  action?: { label: string; onClick: () => void };
}

export function addToast({ type, title, description, action }: ToastInput) {
  toast[type](title, { description, ...(action ? { action, duration: 10_000 } : {}) });
}

const api = { addToast };

export function useToast() {
  return api;
}

/** Mount once near the root; children render unchanged. */
export function ToastProvider({ children }: { children?: React.ReactNode }) {
  const { isDark } = useTheme();
  return (
    <>
      {children}
      <Toaster
        theme={isDark ? "dark" : "light"}
        // Top right, below the 56 px header: at the bottom they covered the composer's Send (#131).
        position="top-right"
        offset={{ top: 64, right: 16 }}
        mobileOffset={{ top: 64 }}
        richColors
        closeButton
        duration={4500}
        toastOptions={{ className: "font-body" }}
      />
    </>
  );
}
