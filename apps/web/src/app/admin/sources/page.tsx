"use client";

import { useState } from "react";

import { useAdminSession } from "@/components/AdminShell";
import { useApi } from "@/components/useApi";
import { api, ApiError, type SourceFlags } from "@/lib/api";

export default function SourcesPage() {
  const session = useAdminSession();
  const { data, error, reload } = useApi<{ kill_switch: boolean; sources: SourceFlags[] }>("/admin/data-sources");
  const isAdmin = session?.role === "admin";
  return (
    <main className="wide">
      <h1>Data sources</h1>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {data && (
        <p className={data.kill_switch ? "error" : "ok"} role="status">
          Global kill switch: <strong>{data.kill_switch ? "ON, no adapters will run" : "off"}</strong>{" "}
          <span className="muted">(set with the SOURCES_KILL_SWITCH env var)</span>
        </p>
      )}
      {!isAdmin && (
        <p className="muted">Turning a source on or off, or changing its ToS review, needs the admin role.</p>
      )}
      {(data?.sources ?? []).map((s) => (
        <SourceRow key={s.adapter_id} source={s} isAdmin={isAdmin} onSaved={reload} />
      ))}
    </main>
  );
}

function SourceRow({ source, isAdmin, onSaved }: { source: SourceFlags; isAdmin: boolean; onSaved: () => void }) {
  const [enabled, setEnabled] = useState(source.enabled);
  const [tos, setTos] = useState(source.tos_reviewed);
  const [rps, setRps] = useState(String(source.max_rps));
  const [legal, setLegal] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const complianceChange = enabled !== source.enabled || tos !== source.tos_reviewed;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = {};
    if (enabled !== source.enabled) body.enabled = enabled;
    if (tos !== source.tos_reviewed) body.tos_reviewed = tos;
    if (Number(rps) !== source.max_rps) body.max_rps = Number(rps);
    if (complianceChange) body.legal_opinion_ref = legal;
    try {
      await api(`/admin/data-sources/${source.adapter_id}`, { method: "PATCH", body });
      setMsg({ ok: true, text: "Saved and written to the audit log." });
      setLegal("");
      onSaved();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof ApiError ? err.message : String(err) });
    }
  }

  return (
    <form className="panel" onSubmit={save} aria-label={source.adapter_id}>
      <h2>{source.adapter_id}</h2>
      <p className="muted">
        Allowed uses: {source.allowed_uses.join(", ") || "none"} · legal opinion: {source.legal_opinion_ref ?? "none"} ·
        last change by {source.updated_by}, {new Date(source.updated_at).toLocaleString("en-IN")}
      </p>
      <div className="row">
        <label className="check">
          <input type="checkbox" checked={enabled} disabled={!isAdmin} onChange={(e) => setEnabled(e.target.checked)} />{" "}
          Enabled
        </label>
        <label className="check">
          <input type="checkbox" checked={tos} disabled={!isAdmin} onChange={(e) => setTos(e.target.checked)} /> ToS
          reviewed
        </label>
        <label>
          Max requests/second
          <input type="number" min="0.1" max="50" step="0.1" value={rps} onChange={(e) => setRps(e.target.value)} />
        </label>
      </div>
      {complianceChange && (
        <label>
          Legal opinion reference (required)
          <input value={legal} onChange={(e) => setLegal(e.target.value)} required placeholder="e.g. LO-2026-12-01" />
        </label>
      )}
      <button type="submit">Save</button>
      {msg && <p className={msg.ok ? "ok" : "error"}>{msg.text}</p>}
    </form>
  );
}
