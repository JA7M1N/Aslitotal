import { rupees } from '@/lib/money';
import { PLATFORM_NAMES } from '@/components/PlatformChips';

import type { OptionLine, Quote, QuoteOption } from './types';

export function platformName(id: string): string {
  return PLATFORM_NAMES[id] ?? id;
}

export function optionName(o: Pick<QuoteOption, 'platforms'>): string {
  return o.platforms.map(platformName).join(' + ');
}

/** Single apps first (by rank), then splits; excluded options last. */
export function orderOptions(quote: Quote): {
  singles: QuoteOption[];
  splits: QuoteOption[];
  excluded: QuoteOption[];
} {
  const ranked = quote.options
    .filter((o) => o.rank != null)
    .sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
  return {
    singles: ranked.filter((o) => o.kind === 'single'),
    splits: ranked.filter((o) => o.kind === 'split'),
    excluded: quote.options.filter((o) => o.rank == null),
  };
}

/** Subtotal + fees + missing-item allowance, for min / expected / max. */
export function totalsFromLines(o: QuoteOption): { min: number; expected: number; max: number } {
  const sum = (k: 'min' | 'expected' | 'max') =>
    o.subtotal_paise + o.missing_penalty_paise + o.fee_lines.reduce((n, f) => n + f[k], 0);
  return { min: sum('min'), expected: sum('expected'), max: sum('max') };
}

export function linesFor(o: QuoteOption, platform: string): OptionLine[] {
  return (o.lines ?? []).filter((l) => l.platform_id === platform);
}

/** Plain-text list to paste or follow in the target app. */
export function checklistText(o: QuoteOption, platform: string): string {
  const lines = linesFor(o, platform).map((l) =>
    l.substitute_title
      ? `${l.qty} x ${l.substitute_title} (instead of ${l.title})`
      : `${l.qty} x ${l.title}`,
  );
  const missing =
    o.kind === 'single' && o.missing.length
      ? ['', 'Not available here:', ...o.missing.map((m) => `- ${m.title}`)]
      : [];
  return [`${platformName(platform)} list:`, ...lines.map((l) => `- ${l}`), ...missing].join('\n');
}

export function splitSaving(quote: Quote, split: QuoteOption): number | null {
  const best = orderOptions(quote).singles[0];
  return best ? best.total_expected - split.total_expected : null;
}

export function substituteNote(l: OptionLine): string | null {
  if (!l.substitute_title) return null;
  const unit =
    l.substitute_unit_price_paise != null && l.substitute_unit_basis
      ? `, unit price ${rupees(l.substitute_unit_price_paise)}/${l.substitute_unit_basis.replace('per ', '')}`
      : '';
  return `Not identical: similar pack${unit}`;
}
