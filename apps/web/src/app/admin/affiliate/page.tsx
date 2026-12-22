"use client";

import { useState } from "react";

import { useAdminSession } from "@/components/AdminShell";
import { useApi } from "@/components/useApi";
import { api, ApiError, rupees } from "@/lib/api";

const PLATFORMS = [
  "blinkit",
  "zepto",
  "instamart",
  "flipkart_minutes",
  "bb_now",
  "amazon_now",
  "jiomart",
  "dmart_ready",
];

type Program = {
  platform_id: string;
  network: "cuelinks" | "earnkaro";
  active: boolean;
  payout_notes: string | null;
  last_checked: string | null;
  network_configured: boolean;
  updated_by: string;
  updated_at: string;
};
type ReportRow = {
  month: string;
  platform_id: string;
  network: string;
  clicks: number;
  conversions: number;
  revenue_paise: number;
  pending_paise: number;
};

export default function AffiliatePage() {
  const session = useAdminSession();
  const isAdmin = session?.role === "admin";
  const programs = useApi<Program[]>("/admin/affiliate/programs");
  const report = useApi<{ rows: ReportRow[]; totals: Omit<ReportRow, "month" | "platform_id" | "network"> }>(
    "/admin/affiliate/report?months=6",
  );
  const byPlatform = new Map((programs.data ?? []).map((p) => [p.platform_id, p]));

  return (
    <main className="wide">
      <h1>Affiliate</h1>
      <p className="muted">
        Programme terms are not in code. Record what was checked and when; links are wrapped only for active programmes
        whose network is configured on the server.
      </p>
      {programs.error && (
        <p role="alert" className="error">
          {programs.error}
        </p>
      )}
      <h2>Programmes</h2>
      {PLATFORMS.map((pid) => (
        <ProgramRow
          key={`${pid}-${byPlatform.get(pid)?.updated_at ?? "new"}`}
          platformId={pid}
          program={byPlatform.get(pid) ?? null}
          isAdmin={isAdmin}
          onSaved={programs.reload}
        />
      ))}

      <h2>Report (last 6 months)</h2>
      {report.error && (
        <p role="alert" className="error">
          {report.error}
        </p>
      )}
      <table className="list">
        <thead>
          <tr>
            <th>Month</th>
            <th>Platform</th>
            <th>Network</th>
            <th className="num">Clicks</th>
            <th className="num">Conversions</th>
            <th className="num">Revenue</th>
            <th className="num">Pending</th>
          </tr>
        </thead>
        <tbody>
          {(report.data?.rows ?? []).map((r) => (
            <tr key={`${r.month}-${r.platform_id}-${r.network}`}>
              <td>{r.month}</td>
              <td>{r.platform_id}</td>
              <td>{r.network}</td>
              <td className="num">{r.clicks}</td>
              <td className="num">{r.conversions}</td>
              <td className="num">{rupees(r.revenue_paise)}</td>
              <td className="num">{rupees(r.pending_paise)}</td>
            </tr>
          ))}
        </tbody>
        {report.data && (
          <tfoot>
            <tr>
              <th colSpan={3}>Total</th>
              <th className="num">{report.data.totals.clicks}</th>
              <th className="num">{report.data.totals.conversions}</th>
              <th className="num">{rupees(report.data.totals.revenue_paise)}</th>
              <th className="num">{rupees(report.data.totals.pending_paise)}</th>
            </tr>
          </tfoot>
        )}
      </table>

      {isAdmin && <CsvImport onDone={report.reload} />}
    </main>
  );
}

function ProgramRow({
  platformId,
  program,
  isAdmin,
  onSaved,
}: {
  platformId: string;
  program: Program | null;
  isAdmin: boolean;
  onSaved: () => void;
}) {
  const [network, setNetwork] = useState(program?.network ?? "cuelinks");
  const [active, setActive] = useState(program?.active ?? false);
  const [notes, setNotes] = useState(program?.payout_notes ?? "");
  const [checked, setChecked] = useState(program?.last_checked ?? "");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/admin/affiliate/programs/${platformId}`, {
        method: "PUT",
        body: { network, active, payout_notes: notes || null, last_checked: checked || null },
      });
      setMsg({ ok: true, text: "Saved." });
      onSaved();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof ApiError ? err.message : String(err) });
    }
  }

  return (
    <form className="panel row" onSubmit={save} aria-label={`${platformId} programme`}>
      <strong style={{ minWidth: 140 }}>{platformId}</strong>
      <label>
        Network
        <select value={network} disabled={!isAdmin} onChange={(e) => setNetwork(e.target.value as Program["network"])}>
          <option value="cuelinks">cuelinks</option>
          <option value="earnkaro">earnkaro</option>
        </select>
      </label>
      <label className="check">
        <input type="checkbox" checked={active} disabled={!isAdmin} onChange={(e) => setActive(e.target.checked)} />{" "}
        Active
      </label>
      <label style={{ flex: 1 }}>
        Payout notes
        <input
          value={notes}
          disabled={!isAdmin}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Terms as checked, with source"
        />
      </label>
      <label>
        Last checked
        <input type="date" value={checked} disabled={!isAdmin} onChange={(e) => setChecked(e.target.value)} />
      </label>
      {isAdmin && <button type="submit">Save</button>}
      {program && !program.network_configured && program.active && (
        <span className="warn">Network not configured on the server: links stay plain.</span>
      )}
      {msg && <span className={msg.ok ? "ok" : "error"}>{msg.text}</span>}
    </form>
  );
}

function CsvImport({ onDone }: { onDone: () => void }) {
  const [network, setNetwork] = useState("cuelinks");
  const [csv, setCsv] = useState("");
  const [result, setResult] = useState<string | null>(null);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    try {
      const session = JSON.parse(window.sessionStorage.getItem("asli.admin.session") ?? "{}") as { token?: string };
      const base = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
      const res = await fetch(`${base}/v1/admin/affiliate/conversions/import?network=${network}`, {
        method: "POST",
        headers: { "Content-Type": "text/csv", Authorization: `Bearer ${session.token ?? ""}` },
        body: csv,
      });
      const data = (await res.json()) as {
        rows?: number;
        inserted?: number;
        updated?: number;
        skipped?: { line: number; reason: string }[];
        error?: { message: string };
      };
      if (!res.ok) throw new Error(data.error?.message ?? res.statusText);
      setResult(
        `${data.rows} rows: ${data.inserted} new, ${data.updated} updated, ${data.skipped?.length ?? 0} skipped` +
          (data.skipped?.length ? ` (first: line ${data.skipped[0].line}, ${data.skipped[0].reason})` : ""),
      );
      onDone();
    } catch (err) {
      setResult(`Import failed: ${(err as Error).message}`);
    }
  }

  return (
    <form className="panel stack" onSubmit={run}>
      <h2>Import conversions (CSV)</h2>
      <p className="muted">
        For networks without postbacks. Columns: <code>sub_id</code>, <code>transaction_id</code>,{" "}
        <code>commission</code> (₹), optional <code>sale_amount</code>, <code>status</code>. Re-importing a transaction
        updates it.
      </p>
      <label>
        Network
        <select value={network} onChange={(e) => setNetwork(e.target.value)}>
          <option value="cuelinks">cuelinks</option>
          <option value="earnkaro">earnkaro</option>
        </select>
      </label>
      <textarea rows={6} value={csv} onChange={(e) => setCsv(e.target.value)} aria-label="CSV" />
      <button type="submit" disabled={!csv.trim()}>
        Import
      </button>
      {result && <p role="status">{result}</p>}
    </form>
  );
}
