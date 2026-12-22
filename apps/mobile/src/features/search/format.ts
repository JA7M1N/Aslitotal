import type { ProductSummary } from '@/lib/api';

export function packText(p: Pick<ProductSummary, 'net_qty' | 'unit' | 'pack_count'>): string {
  let q = p.net_qty;
  let unit: string = p.unit;
  if (unit === 'g' && q >= 1000) {
    q /= 1000;
    unit = 'kg';
  } else if (unit === 'ml' && q >= 1000) {
    q /= 1000;
    unit = 'L';
  }
  const num = Number.isInteger(q) ? String(q) : String(Number(q.toFixed(3)));
  return p.pack_count > 1 ? `${p.pack_count} x ${num} ${unit}` : `${num} ${unit}`;
}

export function productTitle(p: ProductSummary): string {
  return `${p.brand} ${p.name} ${packText(p)}`;
}
