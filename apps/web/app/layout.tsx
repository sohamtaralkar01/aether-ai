import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AETHER — Autonomous AI Operating Platform",
  description: "Premium monochrome, secure, multi-LLM autonomous AI operating platform.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
