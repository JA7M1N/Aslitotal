import type { Metadata } from "next";

import { platformName, rupees } from "@/lib/b2b";
import { FEE_TYPE_LABELS, monthLabel, monthTable, pct, type FeeIndex } from "@/lib/feeIndex";

export const revalidate = 3600;

type Params = { city: string };

function cityName(slug: string): string {
  return decodeURIComponent(slug)
    .replace(/-/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

async function load(city: string): Promise<FeeIndex | null> {
  const base = process.env.API_BASE_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
  try {
    const res = await fetch(`${base}/v1/public/fee-index/${encodeURIComponent(city)}`, { next: { revalidate } });
    if (!res.ok) return null;
    return (await res.json()) as FeeIndex;
  } catch {
    return null;
  }
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { city } = await params;
  return {
    title: `QC Fee Index: ${cityName(city)} | AsliTotal`,
    description: `Average quick-commerce fees per order in ${cityName(city)}, by platform and month.`,
  };
}

export default async function FeeIndexPage({ params }: { params: Promise<Params> }) {
  const { city: slug } = await params;
  const city = cityName(slug);
  const index = await load(city.toLowerCase());
  const month = index?.latest_month ?? null;
  const table = index && month ? monthTable(index, month) : null;

  return (
    <main className="fee-index">
      <h1>QC Fee Index: {index?.city ?? city}</h1>
      {!table || table.rows.length === 0 ? (
        <p>No published data for this city yet. A platform appears once enough shoppers have shared checkouts.</p>
      ) : (
        <>
          <p>
            Average fees paid per order in <strong>{monthLabel(month as string)}</strong>, from checkouts shared by
            AsliTotal users. Item prices and tips are not included.
          </p>
          <div className="table-scroll">
            <table className="data">
              <caption>Average fees per order, {monthLabel(month as string)}</caption>
              <thead>
                <tr>
                  <th scope="col">Platform</th>
                  <th scope="col">Avg fees per order</th>
                  <th scope="col">Orders</th>
                  {table.feeTypes.map((t) => (
                    <th scope="col" key={t}>
                      {FEE_TYPE_LABELS[t] ?? t}
                      <span className="sub">% of orders · avg</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.rows.map((r) => (
                  <tr key={r.platform_id}>
                    <th scope="row">{platformName(r.platform_id)}</th>
                    <td className="num">{rupees(r.avg_fees_paise)}</td>
                    <td className="num">{r.orders}</td>
                    {table.feeTypes.map((t) => (
                      <td className="num" key={t}>
                        {r.fee_type_share[t] !== undefined
                          ? `${pct(r.fee_type_share[t])} · ${rupees(r.avg_fee_by_type_paise[t] ?? 0)}`
                          : "–"}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {index && index.months.length > 1 && (
            <p className="muted">Earlier months on record: {index.months.slice(1).map(monthLabel).join(", ")}.</p>
          )}
        </>
      )}
      <h2>Methodology</h2>
      <p>
        {index?.methodology ??
          "Averages of fees on checkouts that AsliTotal users chose to share, by platform, city and month (IST). A platform is listed only when at least 5 orders were shared. Not affiliated with any platform."}
      </p>
    </main>
  );
}
