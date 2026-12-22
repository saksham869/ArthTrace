"use client";

import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import Toasts, { type ToastItem, type ToastKind } from "../common/Toasts";
import Sidebar from "./Sidebar";
import Topbar from "./Topbar";

export type PageContext = { page: string; firmRef: string | null };

type ShellValue = {
  setContext: (context: PageContext) => void;
  toast: (kind: ToastKind, text: string) => void;
};

const ShellContext = createContext<ShellValue | null>(null);

// The frame every page sits in: navigation on the left, the page's context on top, toasts at the corner.
export default function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [open, setOpen] = useState(false);
  const [context, setContextState] = useState<PageContext>({ page: "", firmRef: null });
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const counter = useRef(0);

  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const close = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [open]);

  const dismiss = useCallback((id: number) => setToasts((items) => items.filter((item) => item.id !== id)), []);
  const toast = useCallback(
    (kind: ToastKind, text: string) => {
      counter.current += 1;
      const id = counter.current;
      setToasts((items) => [...items.slice(-3), { id, kind, text }]);
      window.setTimeout(() => dismiss(id), kind === "bad" ? 9000 : 5000);
    },
    [dismiss],
  );
  const setContext = useCallback((next: PageContext) => setContextState(next), []);
  const value = useMemo(() => ({ setContext, toast }), [setContext, toast]);

  return (
    <ShellContext.Provider value={value}>
      <div className="shell" data-collapsed={collapsed} data-open={open}>
        <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((was) => !was)} />
        <div className="scrim" onClick={() => setOpen(false)} aria-hidden="true" />
        <div className="main">
          <Topbar context={context} onMenu={() => setOpen(true)} />
          <main id="main" className="content" tabIndex={-1}>
            {children}
          </main>
        </div>
      </div>
      <Toasts items={toasts} onDismiss={dismiss} />
    </ShellContext.Provider>
  );
}

export function useShell(): ShellValue {
  const value = useContext(ShellContext);
  if (!value) throw new Error("useShell is used outside AppShell");
  return value;
}

// Sets the top bar's context for as long as the page shows.
export function usePageContext(page: string, firmRef: string | null = null): void {
  const { setContext } = useShell();
  useEffect(() => {
    setContext({ page, firmRef });
  }, [page, firmRef, setContext]);
}
