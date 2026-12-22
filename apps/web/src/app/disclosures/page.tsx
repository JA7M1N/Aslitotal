import type { Metadata } from "next";

import { LegalPage } from "@/components/LegalPage";

export const metadata: Metadata = { title: "Disclosures | AsliTotal" };

export default function Page() {
  return <LegalPage doc="disclosures" />;
}
