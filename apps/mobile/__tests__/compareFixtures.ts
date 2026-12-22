import type { Quote, QuoteOption } from '@/features/compare/types';

import single from './fixtures/quote_single.json';

export const NOW = new Date(Date.parse(single.options[0].last_observed_at!) + 12 * 60000);

export function singleQuote(): Quote {
  return JSON.parse(JSON.stringify(single)) as Quote;
}

const zeroBadge = { verified: false, pct_within_10: null, n: 0 };

/** Zepto + JioMart split that beats the best single option. */
export function withSplit(): Quote {
  const q = singleQuote();
  const best = q.options.find((o) => o.rank === 1)!;
  const [a, b] = best.lines!;
  const split: QuoteOption = {
    ...best,
    option_id: 'split-1',
    kind: 'split',
    platforms: ['jiomart', 'zepto'],
    rank: 1,
    subtotal_paise: best.subtotal_paise - 4000,
    fee_lines: [
      {
        platform_id: 'zepto',
        fee_id: 'delivery',
        label: 'Delivery fee',
        min: 0,
        expected: 3000,
        max: 3000,
        assumed: true,
        reason: 'below ₹199',
      },
    ],
    total_min: best.subtotal_paise - 4000,
    total_expected: best.subtotal_paise - 1000,
    total_max: best.subtotal_paise - 1000,
    assignment: { jiomart: [a.product_id], zepto: best.lines!.slice(1).map((l) => l.product_id) },
    lines: [
      { ...a, platform_id: 'jiomart' },
      ...best.lines!.slice(1).map((l) => ({ ...l, platform_id: 'zepto' })),
    ],
    accuracy_badge: zeroBadge,
  };
  void b;
  q.options = q.options.map((o) => (o.rank ? { ...o, rank: o.rank + 1 } : o));
  q.options.push(split);
  return q;
}

/** JioMart lacks one item (penalty) and uses a substitute for another. */
export function withMissing(): Quote {
  const q = singleQuote();
  const o = q.options.find((x) => x.rank === 1)!;
  const [first, second, third] = o.lines!;
  o.lines = [
    first,
    {
      ...second,
      substitute_product_id: 'sub-1',
      substitute_title: 'Mother Dairy Butter 100 g',
      substitute_unit_price_paise: 5400,
      substitute_unit_basis: 'per 100 g',
    },
  ];
  o.substituted = [
    {
      product_id: second.product_id,
      title: second.title,
      platform_id: 'jiomart',
      substitute_product_id: 'sub-1',
      substitute_title: 'Mother Dairy Butter 100 g',
      substitute_unit_price_paise: 5400,
      substitute_unit_basis: 'per 100 g',
    },
  ];
  o.missing = [{ product_id: third.product_id, title: third.title }];
  o.subtotal_paise -= third.line_total_paise;
  o.missing_penalty_paise = third.line_total_paise;
  return q;
}

export function withLowConfidence(): Quote {
  const q = singleQuote();
  q.options = q.options.map((o) => ({ ...o, confidence: 0.42 }));
  return q;
}
