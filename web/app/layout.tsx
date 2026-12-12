import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "ArthTrace",
  description: "Broker files in, a source-linked working paper out.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="top">
          <a href="/">ArthTrace</a>
          <span>Reconciliation and evidence for CA firms</span>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
