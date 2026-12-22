"use client";

import { useEffect, useMemo, useState, useSyncExternalStore } from "react";

import {
  B2B_KEY,
  B2BError,
  b2b,
  discountClaims,
  heatmap,
  platformName,
  productLabel,
  rampColor,
  rupees,
  stockTimeline,
  unitComparison,
  type Me,
  type PricesResponse,
  type Product,
  type Watchlist,
} from "@/lib/b2b";

const KEY_EVENT = "asli-b2b-key";

function subscribeKey(cb: () => void): () => void {
  window.addEventListener(KEY_EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(KEY_EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

function storeKey(v: string | null): void {
  if (v) window.sessionStorage.setItem(B2B_KEY, v);
  else window.sessionStorage.removeItem(B2B_KEY);
  window.dispatchEvent(new Event(KEY_EVENT));
}

function errText(e: unknown): string {
  return e instanceof B2BError ? e.message : "Something went wrong. Try again.";
}

export default function B2BDashboard() {
  const key = useSyncExternalStore(
    subscribeKey,
    () => window.sessionStorage.getItem(B2B_KEY),
    () => null,
  );
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!key) return;
    b2b<Me>(key, "/me")
      .then(setMe)
      .catch((e: unknown) => {
        setError(errText(e));
        storeKey(null);
      });
  }, [key]);

  if (!key || !me) {
    return (
      <main className="b2b-login">
        <h1>AsliTotal for brands</h1>
        <p>Sign in with your organisation&apos;s API key.</p>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const v = String(new FormData(e.currentTarget).get("key") ?? "").trim();
            if (!v) return;
            setError(null);
            storeKey(v);
          }}
        >
          <label>
            API key
            <input name="key" type="password" autoComplete="off" required />
          </label>
          <button type="submit">Sign in</button>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </form>
      </main>
    );
  }

  return (
    <Dashboard
      apiKey={key}
      me={me}
      onSignOut={() => {
        storeKey(null);
        setMe(null);
      }}
    />
  );
}

function Dashboard({ apiKey, me, onSignOut }: { apiKey: string; me: Me; onSignOut: () => void }) {
  const [watchlists, setWatchlists] = useState<Watchlist[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [version, setVersion] = useState(0);

  useEffect(() => {
    b2b<{ watchlists: Watchlist[] }>(apiKey, "/watchlists")
      .then((r) => {
        setWatchlists(r.watchlists);
        setSelected((s) => s ?? r.watchlists[0]?.id ?? null);
      })
      .catch((e: unknown) => setError(errText(e)));
  }, [apiKey, version]);

  const L = me.limits;
  return (
    <main className="wide b2b">
      <header className="b2b-head">
        <div>
          <h1>{me.org_name}</h1>
          <p className="muted">
            {me.plan} plan · {watchlists.length}/{L.watchlists} watchlists · up to {L.products_per_watchlist} SKUs and{" "}
            {L.pincodes_per_watchlist} pincodes each · {L.history_days} days of history · {L.exports_per_day} exports a
            day · {me.requests_today}/{L.requests_per_day} requests today
          </p>
        </div>
        <button onClick={onSignOut}>Sign out</button>
      </header>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <section>
        <h2>Watchlists</h2>
        {watchlists.length > 0 && (
          <div className="row">
            {watchlists.map((w) => (
              <button key={w.id} aria-pressed={w.id === selected} onClick={() => setSelected(w.id)}>
                {w.name} ({w.product_ids.length} SKUs × {w.pincodes.length} pincodes)
              </button>
            ))}
          </div>
        )}
        {watchlists.length < L.watchlists ? (
          <WatchlistBuilder
            apiKey={apiKey}
            limits={me.limits}
            onCreated={(id) => {
              setSelected(id);
              setVersion((v) => v + 1);
            }}
          />
        ) : (
          <p className="muted">Your plan&apos;s watchlist limit is reached.</p>
        )}
      </section>
      {selected && <WatchlistView key={selected} apiKey={apiKey} watchlistId={selected} historyDays={L.history_days} />}
    </main>
  );
}

function WatchlistBuilder({
  apiKey,
  limits,
  onCreated,
}: {
  apiKey: string;
  limits: Me["limits"];
  onCreated: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Product[]>([]);
  const [picked, setPicked] = useState<Product[]>([]);
  const [name, setName] = useState("");
  const [pins, setPins] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function search() {
    if (q.trim().length < 2) return;
    try {
      setResults((await b2b<{ products: Product[] }>(apiKey, `/products?q=${encodeURIComponent(q.trim())}`)).products);
    } catch (e) {
      setError(errText(e));
    }
  }

  async function create() {
    setError(null);
    const pincodes = [...new Set(pins.split(/[\s,]+/).filter(Boolean))];
    try {
      const w = await b2b<Watchlist>(apiKey, "/watchlists", {
        body: { name: name || "Watchlist", product_ids: picked.map((p) => p.id), pincodes },
      });
      setPicked([]);
      setName("");
      setPins("");
      setResults([]);
      onCreated(w.id);
    } catch (e) {
      setError(errText(e));
    }
  }

  return (
    <details className="builder">
      <summary>New watchlist</summary>
      <div className="stack">
        <label>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
        </label>
        <div className="row">
          <input
            aria-label="Search SKUs"
            placeholder="Search SKUs, e.g. amul butter"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void search();
              }
            }}
          />
          <button type="button" onClick={() => void search()}>
            Search
          </button>
        </div>
        {results.length > 0 && (
          <ul className="picker">
            {results.map((p) => (
              <li key={p.id}>
                <label>
                  <input
                    type="checkbox"
                    checked={picked.some((x) => x.id === p.id)}
                    disabled={!picked.some((x) => x.id === p.id) && picked.length >= limits.products_per_watchlist}
                    onChange={(e) =>
                      setPicked((cur) => (e.target.checked ? [...cur, p] : cur.filter((x) => x.id !== p.id)))
                    }
                  />{" "}
                  {productLabel(p)}
                </label>
              </li>
            ))}
          </ul>
        )}
        <p className="muted">
          {picked.length}/{limits.products_per_watchlist} SKUs picked
          {picked.length > 0 && `: ${picked.map((p) => `${p.brand} ${p.name}`).join(", ")}`}
        </p>
        <label>
          Pincodes (up to {limits.pincodes_per_watchlist}; each maps to its delivery cluster)
          <input value={pins} onChange={(e) => setPins(e.target.value)} placeholder="560034, 560102" />
        </label>
        <button type="button" disabled={picked.length === 0 || !pins.trim()} onClick={() => void create()}>
          Create watchlist
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </div>
    </details>
  );
}

function WatchlistView({
  apiKey,
  watchlistId,
  historyDays,
}: {
  apiKey: string;
  watchlistId: string;
  historyDays: number;
}) {
  const [data, setData] = useState<PricesResponse | null>(null);
  const [product, setProduct] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const days = Math.min(30, historyDays);

  useEffect(() => {
    const from = new Date(Date.now() - (days - 1) * 86_400_000).toISOString().slice(0, 10);
    b2b<PricesResponse>(apiKey, `/prices?watchlist_id=${watchlistId}&from=${from}`)
      .then((d) => {
        setData(d);
        setProduct(Object.keys(d.products)[0] ?? null);
      })
      .catch((e: unknown) => setError(errText(e)));
  }, [apiKey, watchlistId, days]);

  const hm = useMemo(() => (data && product ? heatmap(data.cells, product) : null), [data, product]);
  const timeline = useMemo(() => (data && product ? stockTimeline(data.cells, product) : null), [data, product]);
  const units = useMemo(() => (data ? unitComparison(data.cells, data.products) : []), [data]);
  const claims = useMemo(() => (data ? discountClaims(data.cells) : []), [data]);

  if (error)
    return (
      <p role="alert" className="error">
        {error}
      </p>
    );
  if (!data) return <p>Loading…</p>;
  const products = Object.values(data.products);
  const clusterPins = Object.entries(data.pincode_clusters).reduce<Record<string, string[]>>((acc, [pin, cl]) => {
    (acc[cl] ??= []).push(pin);
    return acc;
  }, {});

  return (
    <>
      <section>
        <div className="row spread">
          <p className="muted">
            {data.from} to {data.to} · {data.cells.length} daily cells
            {data.suppressed_cells > 0 && ` · ${data.suppressed_cells} hidden (fewer than 5 contributors)`}
          </p>
          <ExportButton apiKey={apiKey} watchlistId={watchlistId} from={data.from} />
        </div>
        <label>
          SKU{" "}
          <select value={product ?? ""} onChange={(e) => setProduct(e.target.value)}>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {productLabel(p)}
              </option>
            ))}
          </select>
        </label>
      </section>

      <section>
        <h2>Price heatmap</h2>
        <p className="muted">Latest median price by platform and pincode cluster. Darker is dearer.</p>
        {hm && hm.platforms.length > 0 ? (
          <div className="table-scroll">
            <table className="heatmap">
              <thead>
                <tr>
                  <th scope="col">Platform</th>
                  {hm.clusters.map((c) => (
                    <th scope="col" key={c} title={clusterPins[c]?.join(", ")}>
                      {clusterPins[c]?.join(", ") ?? c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {hm.platforms.map((p) => (
                  <tr key={p}>
                    <th scope="row">{platformName(p)}</th>
                    {hm.clusters.map((c) => {
                      const v = hm.value(p, c);
                      if (v === null)
                        return (
                          <td key={c} className="empty" title="No data">
                            –
                          </td>
                        );
                      const col = rampColor(v, hm.min, hm.max);
                      return (
                        <td
                          key={c}
                          style={{ background: col.bg, color: col.fg }}
                          title={`${platformName(p)} · ${clusterPins[c]?.join(", ") ?? c}: ${rupees(v)}`}
                        >
                          {rupees(v)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="legend">
              <span className="swatch" style={{ background: "#cce3fd" }} /> {rupees(hm.min)}
              <span className="swatch" style={{ background: "#0e3d7e" }} /> {rupees(hm.max)}
            </p>
          </div>
        ) : (
          <p className="muted">No visible cells for this SKU yet.</p>
        )}
      </section>

      <section>
        <h2>Stock-out timeline</h2>
        <p className="muted">Share of observations in stock each day. Days under 50% are marked as stock-outs.</p>
        {timeline && timeline.days.length > 0 ? (
          <div className="table-scroll">
            <table className="timeline">
              <thead>
                <tr>
                  <th scope="col">Platform</th>
                  {timeline.days.map((d) => (
                    <th scope="col" key={d}>
                      {d.slice(5)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {timeline.rows.map((r) => (
                  <tr key={r.platform}>
                    <th scope="row">{platformName(r.platform)}</th>
                    {r.rates.map((v, i) => (
                      <td
                        key={timeline.days[i]}
                        className={v === null ? "empty" : v < 0.5 ? "stockout" : "instock"}
                        title={`${platformName(r.platform)} ${timeline.days[i]}: ${v === null ? "no data" : `${Math.round(v * 100)}% in stock`}`}
                      >
                        {v === null ? "–" : v < 0.5 ? "✕" : `${Math.round(v * 100)}`}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">No availability data for this SKU yet.</p>
        )}
      </section>

      <section>
        <h2>Competitor SKUs by unit price</h2>
        <p className="muted">Cheapest latest median across platforms, normalised per 100 g, 100 ml or piece.</p>
        <table className="data">
          <thead>
            <tr>
              <th scope="col">SKU</th>
              <th scope="col">Cheapest on</th>
              <th scope="col">Price</th>
              <th scope="col">Unit price</th>
            </tr>
          </thead>
          <tbody>
            {units.map((u) => (
              <tr key={u.product.id}>
                <th scope="row">{productLabel(u.product)}</th>
                <td>{platformName(u.platform)}</td>
                <td className="num">{rupees(u.price)}</td>
                <td className="num">
                  {rupees(u.unit.paise)} / {u.unit.per}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Discount claim check</h2>
        <p className="muted">
          Compares today&apos;s price with the same listing&apos;s own lowest price in the last 30 days. A discount off
          MRP while the price sits above that low is flagged.
        </p>
        <table className="data">
          <thead>
            <tr>
              <th scope="col">SKU</th>
              <th scope="col">Platform</th>
              <th scope="col">Price</th>
              <th scope="col">Off MRP</th>
              <th scope="col">30-day low</th>
              <th scope="col">Verdict</th>
            </tr>
          </thead>
          <tbody>
            {claims.map((c) => (
              <tr key={`${c.cell.product_id}|${c.cell.platform_id}|${c.cell.cluster_id}`}>
                <th scope="row">{productLabel(data.products[c.cell.product_id])}</th>
                <td>{platformName(c.cell.platform_id)}</td>
                <td className="num">{rupees(c.cell.median_price_paise)}</td>
                <td className="num">{c.cell.discount_vs_mrp_pct !== null ? `${c.cell.discount_vs_mrp_pct}%` : "–"}</td>
                <td className="num">{rupees(c.cell.low_30d_paise)}</td>
                <td>
                  {c.verdict === "inflated" ? (
                    <span className="badge warn">⚠ {c.aboveLowPct}% above 30-day low</span>
                  ) : c.verdict === "genuine" ? (
                    <span className="badge ok">✓ At its 30-day low</span>
                  ) : (
                    <span className="muted">No discount claimed</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}

function ExportButton({ apiKey, watchlistId, from }: { apiKey: string; watchlistId: string; from: string }) {
  const [state, setState] = useState<{ status: string; url?: string | null; error?: string }>({ status: "idle" });

  async function run() {
    setState({ status: "queued" });
    try {
      const { export_id } = await b2b<{ export_id: string }>(apiKey, "/exports", {
        body: { watchlist_id: watchlistId, from },
      });
      for (let i = 0; i < 30; i++) {
        await new Promise((r) => setTimeout(r, 1500));
        const r = await b2b<{ status: string; download_url: string | null; error: string | null }>(
          apiKey,
          `/exports/${export_id}`,
        );
        if (r.status === "done") return setState({ status: "done", url: r.download_url });
        if (r.status === "failed") return setState({ status: "failed", error: r.error ?? "Export failed" });
      }
      setState({ status: "failed", error: "Still running. Try again in a minute." });
    } catch (e) {
      setState({ status: "failed", error: errText(e) });
    }
  }

  if (state.status === "done" && state.url)
    return (
      <a className="button" href={state.url}>
        Download CSV
      </a>
    );
  return (
    <span className="row">
      <button onClick={() => void run()} disabled={state.status === "queued"}>
        {state.status === "queued" ? "Preparing export…" : "Export CSV"}
      </button>
      {state.error && <span className="error">{state.error}</span>}
    </span>
  );
}
