"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { useApi } from "@/components/useApi";
import { api, ApiError, type MatchReviewItem, type ParseReviewItem } from "@/lib/api";

type Tab = "matching" | "parse";

/** Keyboard: j/k (or arrows) move, c confirm / a approve, r reject. */
export default function ReviewPage() {
  const [tab, setTab] = useState<Tab>("matching");
  return (
    <main className="wide">
      <h1>Review queues</h1>
      <div role="tablist" className="row">
        {(["matching", "parse"] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} type="button" onClick={() => setTab(t)}>
            {t === "matching" ? "Product matching" : "Screenshot parses"}
          </button>
        ))}
      </div>
      <p className="muted">
        Shortcuts: <kbd>j</kbd>/<kbd>k</kbd> move, <kbd>{tab === "matching" ? "c" : "a"}</kbd>{" "}
        {tab === "matching" ? "confirm" : "approve"}, <kbd>r</kbd> reject.
      </p>
      {tab === "matching" ? <MatchingQueue /> : <ParseQueue />}
    </main>
  );
}

function useQueueKeys(count: number, onAccept: (i: number) => void, onReject: (i: number) => void, acceptKey: string) {
  const [cursor, setCursor] = useState(0);
  const handler = useCallback(
    (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (e.key === "j" || e.key === "ArrowDown") setCursor((c) => Math.min(c + 1, Math.max(count - 1, 0)));
      else if (e.key === "k" || e.key === "ArrowUp") setCursor((c) => Math.max(c - 1, 0));
      else if (e.key === acceptKey && count) onAccept(cursor);
      else if (e.key === "r" && count) onReject(cursor);
      else return;
      e.preventDefault();
    },
    [count, cursor, onAccept, onReject, acceptKey],
  );
  useEffect(() => {
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [handler]);
  return Math.min(cursor, Math.max(count - 1, 0));
}

function MatchingQueue() {
  const { data, error, reload } = useApi<{ items: MatchReviewItem[]; total: number }>(
    "/admin/matching/review?page_size=50",
  );
  const [msg, setMsg] = useState<string | null>(null);
  const items = useMemo(() => data?.items ?? [], [data]);
  const decide = useCallback(
    async (i: number, action: "confirm" | "reject") => {
      const it = items[i];
      if (!it) return;
      try {
        await api(`/admin/matching/${it.listing_id}/decide`, { body: { action } });
        setMsg(`${action === "confirm" ? "Confirmed" : "Rejected"}: ${it.platform_title}`);
        reload();
      } catch (e) {
        setMsg(e instanceof ApiError ? e.message : String(e));
      }
    },
    [items, reload],
  );
  const cursor = useQueueKeys(
    items.length,
    (i) => decide(i, "confirm"),
    (i) => decide(i, "reject"),
    "c",
  );
  return (
    <>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {msg && <p role="status">{msg}</p>}
      <p className="muted">{data ? `${data.total} listings waiting` : "Loading…"}</p>
      <table className="list">
        <thead>
          <tr>
            <th>Platform listing</th>
            <th>Proposed product</th>
            <th>Score</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((it, i) => (
            <tr key={it.listing_id} className={i === cursor ? "selected" : undefined}>
              <td>
                <span className="muted">{it.platform_id}</span> {it.platform_title}
                {it.pack_desc ? ` · ${it.pack_desc}` : ""}
              </td>
              <td>
                {it.proposed
                  ? `${it.proposed.brand} ${it.proposed.name}${it.proposed.variant ? ` ${it.proposed.variant}` : ""} · ${it.proposed.pack_count > 1 ? `${it.proposed.pack_count} × ` : ""}${it.proposed.net_qty}${it.proposed.unit}`
                  : "–"}
              </td>
              <td>{it.match_score?.toFixed(2) ?? "–"}</td>
              <td>
                <button type="button" onClick={() => decide(i, "confirm")} disabled={!it.proposed}>
                  Confirm
                </button>{" "}
                <button type="button" onClick={() => decide(i, "reject")}>
                  Reject
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function ParseQueue() {
  const { data, error, reload } = useApi<ParseReviewItem[]>("/admin/verifications/review");
  const [msg, setMsg] = useState<string | null>(null);
  const items = useMemo(() => data ?? [], [data]);
  const decide = useCallback(
    async (i: number, action: "approve" | "reject") => {
      const it = items[i];
      if (!it) return;
      try {
        await api(`/admin/verifications/${it.verification_id}/decide`, { body: { action } });
        setMsg(action === "approve" ? "Approved: re-parsing" : "Rejected; raw text cleared");
        reload();
      } catch (e) {
        setMsg(e instanceof ApiError ? e.message : String(e));
      }
    },
    [items, reload],
  );
  const cursor = useQueueKeys(
    items.length,
    (i) => decide(i, "approve"),
    (i) => decide(i, "reject"),
    "a",
  );
  const current = items[cursor];
  return (
    <>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {msg && <p role="status">{msg}</p>}
      <div className="editor-grid">
        <table className="list">
          <thead>
            <tr>
              <th>Platform</th>
              <th>Pincode</th>
              <th>Confidence</th>
              <th>Submitted</th>
            </tr>
          </thead>
          <tbody>
            {items.map((it, i) => (
              <tr key={it.verification_id} className={i === cursor ? "selected" : undefined}>
                <td>{it.platform_id ?? "unknown"}</td>
                <td>{it.pincode ?? "–"}</td>
                <td>{it.parse_confidence?.toFixed(2) ?? "–"}</td>
                <td>{new Date(it.created_at).toLocaleString("en-IN")}</td>
              </tr>
            ))}
            {data?.length === 0 && (
              <tr>
                <td colSpan={4} className="muted">
                  Nothing to review.
                </td>
              </tr>
            )}
          </tbody>
        </table>
        {current && (
          <section className="panel" aria-label="Parsed text">
            <h2>Redacted OCR text</h2>
            <pre>{current.lines.join("\n") || "(no text kept)"}</pre>
            {current.parsed && <pre>{JSON.stringify(current.parsed, null, 2)}</pre>}
            <button type="button" className="primary" onClick={() => decide(cursor, "approve")}>
              Approve and re-parse
            </button>{" "}
            <button type="button" onClick={() => decide(cursor, "reject")}>
              Reject
            </button>
          </section>
        )}
      </div>
    </>
  );
}
