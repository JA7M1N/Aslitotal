"use client";

import { useEffect, useMemo, useState } from "react";

import FeeJsonEditor from "@/components/FeeJsonEditor";
import Simulator from "@/components/Simulator";
import { useAdminSession } from "@/components/AdminShell";
import { useApi } from "@/components/useApi";
import { api, ApiError, type RuleSet, type RuleSetDetail } from "@/lib/api";
import { track } from "@/lib/analytics";
import { validateFeeConfig } from "@/lib/feeSchema";

const PREFILL_KEY = "asli.admin.prefill";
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

function istToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
}

function nextVersion(existing: string[]): string {
  const day = istToday();
  let n = 1;
  while (existing.includes(`${day}.${n}`)) n++;
  return `${day}.${n}`;
}

export default function FeeRulesPage() {
  const session = useAdminSession();
  const [platform, setPlatform] = useState("blinkit");
  const { data: rows, error: listError, reload } = useApi<RuleSet[]>(`/admin/fee-rules?platform=${platform}`);
  const [selected, setSelected] = useState<RuleSetDetail | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  // A draft handed over from the drift alerts page.
  useEffect(() => {
    const raw = window.sessionStorage.getItem(PREFILL_KEY);
    if (!raw) return;
    window.sessionStorage.removeItem(PREFILL_KEY);
    const cfg = JSON.parse(raw) as { platform?: string };
    queueMicrotask(() => {
      if (cfg.platform) setPlatform(cfg.platform);
      setSelected(null);
      setText(JSON.stringify(cfg, null, 2));
      setMessage({ kind: "ok", text: "Pre-filled from drift observations. Review, then save as draft." });
    });
  }, []);

  const { issues } = useMemo(() => (text !== null ? validateFeeConfig(text) : { issues: [] }), [text]);
  const dirty = !selected || text !== JSON.stringify(selected.config, null, 2);

  async function open(id: string) {
    setMessage(null);
    try {
      const d = await api<RuleSetDetail>(`/admin/fee-rules/${id}`);
      setSelected(d);
      setText(JSON.stringify(d.config, null, 2));
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof ApiError ? err.message : String(err) });
    }
  }

  function newDraftFrom(base: RuleSetDetail) {
    const cfg: Record<string, unknown> = {
      ...base.config,
      version: nextVersion((rows ?? []).map((r) => r.version)),
      effective_from: new Date().toISOString().replace(/\.\d+Z$/, "Z"),
    };
    setSelected(null);
    setText(JSON.stringify(cfg, null, 2));
    setMessage({ kind: "ok", text: `New draft based on v${base.version}. Edit it, then save.` });
  }

  async function act(fn: () => Promise<RuleSet>, ok: (r: RuleSet) => string) {
    setBusy(true);
    setMessage(null);
    try {
      const r = await fn();
      setMessage({ kind: "ok", text: ok(r) });
      reload();
      await open(r.id);
      return r;
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof ApiError ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  }

  const saveDraft = () =>
    act(
      () => api<RuleSet>("/admin/fee-rules/drafts", { body: { config: JSON.parse(text ?? "") } }),
      (r) => `Saved draft v${r.version}.`,
    );
  const publish = (id: string) =>
    act(
      () => api<RuleSet>(`/admin/fee-rules/${id}/publish`, { method: "POST" }),
      (r) => `Published v${r.version}. New compares use it now.`,
    ).then((r) => r && track("admin_rule_published", { platform: r.platform_id }));
  const rollback = (id: string) =>
    act(
      () => api<RuleSet>(`/admin/fee-rules/${id}/rollback`, { method: "POST" }),
      (r) => `Rolled back: the previous config is live again as v${r.version}.`,
    );

  return (
    <main className="wide">
      <h1>Fee rules</h1>
      <div className="row">
        <label>
          Platform
          <select
            value={platform}
            onChange={(e) => {
              setPlatform(e.target.value);
              setSelected(null);
              setText(null);
            }}
          >
            {PLATFORMS.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
      </div>
      {listError && (
        <p role="alert" className="error">
          {listError}
        </p>
      )}
      <table className="list">
        <thead>
          <tr>
            <th>Version</th>
            <th>Scope</th>
            <th>Status</th>
            <th>Effective</th>
            <th>Author</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {(rows ?? [])
            .filter((r) => r.status !== "retired")
            .map((r) => (
              <tr key={r.id} className={selected?.id === r.id ? "selected" : undefined}>
                <td>{r.version}</td>
                <td>{r.scope_pincodes.length ? `${r.scope_pincodes.length} pincodes` : r.scope_city}</td>
                <td>
                  <span className={`badge ${r.status}`}>{r.status}</span>
                </td>
                <td>{new Date(r.effective_from).toLocaleDateString("en-IN")}</td>
                <td>{r.author}</td>
                <td>
                  <button type="button" onClick={() => open(r.id)}>
                    Open
                  </button>
                </td>
              </tr>
            ))}
        </tbody>
      </table>

      <div className="row actions">
        {selected && (
          <button type="button" onClick={() => newDraftFrom(selected)}>
            New draft from v{selected.version}
          </button>
        )}
        {selected?.status === "active" && (
          <button type="button" className="danger" disabled={busy} onClick={() => rollback(selected.id)}>
            Roll back to previous version
          </button>
        )}
        {selected?.status === "draft" && (
          <button type="button" className="primary" disabled={busy} onClick={() => publish(selected.id)}>
            Publish v{selected.version}
          </button>
        )}
        {!selected && text !== null && (
          <button type="button" className="primary" disabled={busy || issues.length > 0} onClick={saveDraft}>
            Save as draft
          </button>
        )}
      </div>
      {message && (
        <p role={message.kind === "error" ? "alert" : "status"} className={message.kind}>
          {message.text}
        </p>
      )}

      {text !== null && (
        <div className="editor-grid">
          <div>
            <h2>
              {selected ? `v${selected.version} (${selected.status})` : "New draft"}
              {selected && <span className="muted"> · read-only: saved versions are immutable</span>}
            </h2>
            <FeeJsonEditor value={text} onChange={setText} readOnly={!!selected} />
            <div aria-live="polite" data-testid="schema-status">
              {issues.length === 0 ? (
                <p className="ok">Valid against fee_rules.schema.json</p>
              ) : (
                <ul className="issues" aria-label="Schema errors">
                  {issues.slice(0, 20).map((i, n) => (
                    <li key={n}>
                      <code>{i.path}</code> {i.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {selected && dirty && <p className="muted">Edits to a saved version are not kept; start a new draft.</p>}
          </div>
          <div>
            {selected ? (
              <Simulator ruleSetId={selected.id} />
            ) : (
              <p className="muted">Save the draft to simulate it against the active version.</p>
            )}
          </div>
        </div>
      )}
      {session?.role && <p className="muted">Signed in as {session.role}. Publishing and rollbacks are audited.</p>}
    </main>
  );
}
