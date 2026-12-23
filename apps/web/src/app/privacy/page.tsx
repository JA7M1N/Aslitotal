import type { Metadata } from "next";

import { LegalPage } from "@/components/LegalPage";

export const metadata: Metadata = { title: "Privacy policy | AsliTotal" };

export default function Page() {
  return <LegalPage doc="privacy-policy" appendix="retention" />;
}
