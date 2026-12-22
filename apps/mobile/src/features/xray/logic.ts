import type { TFunction } from 'i18next';

import { rupees } from '@/lib/money';

import type { Xray } from './api';

export type XrayAlternative = Xray['alternatives'][number];

/**
 * Cheaper options than what was paid, ranked, with the saving per option.
 * Only claimed when every item was matched, otherwise the totals are not like for like.
 */
export function cheaperAlternatives(x: Xray): { alt: XrayAlternative; saving: number }[] {
  const paid = paidTotal(x);
  if (paid === null || x.unmatched_items > 0 || x.matched_items === 0) return [];
  return x.alternatives
    .filter((a) => !a.excluded_reason && a.platform_id !== x.platform_id)
    .map((alt) => ({ alt, saving: paid - alt.total_expected }))
    .filter((r) => r.saving > 0)
    .sort((a, b) => b.saving - a.saving);
}

export function paidTotal(x: Xray): number | null {
  const total = x.parsed?.['grand_total_paise'];
  if (typeof total === 'number') return total;
  if (x.item_total_paise === null) return null;
  return x.item_total_paise + x.fees_paid_paise;
}

export function headline(x: Xray, t: TFunction): string {
  const fees = rupees(x.fees_paid_paise);
  if (x.fee_pct_of_cart === null) return t('xray.result.headlineNoPct', { fees });
  return t('xray.result.headline', { fees, pct: Math.round(x.fee_pct_of_cart * 10) / 10 });
}

/** Item names never go on the share card unless the user opts in. */
export function shareCardLines(
  x: Xray,
  includeItems: boolean,
): { fees: string; avoidable: string; items: string[] } {
  const rawItems = (x.parsed?.['items'] as { title?: string }[] | undefined) ?? [];
  return {
    fees: rupees(x.fees_paid_paise),
    avoidable: rupees(x.avoidable_total_paise),
    items: includeItems
      ? rawItems
          .map((i) => i.title ?? '')
          .filter(Boolean)
          .slice(0, 5)
      : [],
  };
}
