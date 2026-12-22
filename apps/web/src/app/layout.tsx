import type { Metadata } from "next";
import Link from "next/link";

import { GRIEVANCE_EMAIL } from "@/lib/legal";

import "./globals.css";

export const metadata: Metadata = {
  title: "AsliTotal",
  description: "Compare the full landed cart total across quick-commerce apps.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        {children}
        <footer>
          <p>Not affiliated with any platform.</p>
          <p>We may earn a commission if you order via our links. This never changes the ranking.</p>
          <nav className="legal-links" aria-label="Legal">
            <Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link> ·{" "}
            <Link href="/disclosures">Disclosures</Link>
          </nav>
          <p>
            Grievance officer: <a href={`mailto:${GRIEVANCE_EMAIL}`}>{GRIEVANCE_EMAIL}</a> (reply within 30 days)
          </p>
        </footer>
      </body>
    </html>
  );
}
