import type { ReactNode } from "react";

/** Outbound link that may earn us a commission. Always rel="sponsored nofollow" (see Disclosures). */
export const AFFILIATE_REL = "sponsored nofollow noopener";

export function AffiliateLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} rel="sponsored nofollow noopener" target="_blank">
      {children}
    </a>
  );
}
