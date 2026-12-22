"use client";

import { useState } from "react";

import { api, ApiError, rupees, type SimSide, type Simulation } from "@/lib/api";

const CONDITIONS = ["rain", "high_demand"];
const MEMBERSHIPS = ["zepto_club", "swiggy_one", "amazon_prime", "other"];

function Side({ title, side }: { title: string; side: SimSide | null }) {
  if (!side) {
    return (
      <section className="sim-side">
        <h3>{title}</h3>
        <p className="muted">No active version for this scope.</p>
      </section>
    );
  }
  return (
    <section className="sim-side" aria-label={title}>
      <h3>
        {title} <span className="muted">v{side.version}</span>
      </h3>
      <table>
        <tbody>
          {side.lines.map((l) => (
            <tr key={l.fee_id} title={l.reason}>
              <td>{l.label}</td>
              <td className="num" data-fee={l.fee_id}>
                {l.min === l.max ? rupees(l.expected) : `${rupees(l.min)}–${rupees(l.max)}`}
              </td>
            </tr>
          ))}
          {side.lines.length === 0 && (
            <tr>
              <td colSpan={2} className="muted">
                No fees apply
              </td>
            </tr>
          )}
        </tbody>
        <tfoot>
          <tr>
            <th>Fees total</th>
            <th className="num">{rupees(side.total_expected)}</th>
          </tr>
        </tfoot>
      </table>
      {!side.meets_min_order && <p className="warn">Below minimum order of {rupees(side.min_order_paise)}</p>}
    </section>
  );
}

export default function Simulator({ ruleSetId }: { ruleSetId: string }) {
  const [subtotal, setSubtotal] = useState("199");
  const [time, setTime] = useState("13:00");
  const [conditions, setConditions] = useState<string[]>([]);
  const [memberships, setMemberships] = useState<string[]>([]);
  const [result, setResult] = useState<Simulation | null>(null);
  const [error, setError] = useState<string | null>(null);

  const toggle = (list: string[], set: (v: string[]) => void, v: string) =>
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      setResult(
        await api<Simulation>(`/admin/fee-rules/${ruleSetId}/simulate`, {
          body: {
            subtotal_paise: Math.round(Number(subtotal) * 100),
            local_time: time,
            conditions,
            memberships,
          },
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }

  return (
    <div className="simulator">
      <h2>Simulator</h2>
      <form onSubmit={run} className="row">
        <label>
          Subtotal (₹)
          <input type="number" min="0" step="1" value={subtotal} onChange={(e) => setSubtotal(e.target.value)} />
        </label>
        <label>
          Time (IST)
          <input type="time" value={time} onChange={(e) => setTime(e.target.value)} />
        </label>
        <fieldset>
          <legend>Conditions</legend>
          {CONDITIONS.map((c) => (
            <label key={c} className="check">
              <input
                type="checkbox"
                checked={conditions.includes(c)}
                onChange={() => toggle(conditions, setConditions, c)}
              />
              {c}
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>Memberships</legend>
          {MEMBERSHIPS.map((m) => (
            <label key={m} className="check">
              <input
                type="checkbox"
                checked={memberships.includes(m)}
                onChange={() => toggle(memberships, setMemberships, m)}
              />
              {m}
            </label>
          ))}
        </fieldset>
        <button type="submit">Simulate</button>
      </form>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {result && (
        <div className="sim-grid">
          <Side title={result.candidate.status === "active" ? "This version" : "Draft"} side={result.candidate} />
          <Side title="Active" side={result.active} />
        </div>
      )}
    </div>
  );
}
