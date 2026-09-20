import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppNav } from "@/components/app-nav";
import { Providers } from "@/components/providers";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "TrustGraph Review", template: "%s · TrustGraph Review" },
  description: "Synthetic, human-in-the-loop structural-risk investigation on AWS.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en" data-scroll-behavior="smooth">
      <body>
        <a className="skip-link" href="#main-content">Skip to main content</a>
        <Providers><AppNav />{children}</Providers>
      </body>
    </html>
  );
}
