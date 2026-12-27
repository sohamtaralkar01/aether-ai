import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AETHER — Intelligence, orchestrated",
  description: "A next-generation multi-agent AI platform.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
