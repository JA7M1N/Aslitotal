"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { useApi } from "@/components/useApi";
import { api, rupees, type DriftAlert, type DriftDetail } from "@/lib/api";

const PREFILL_KEY = "asli.admin.prefill";

export default function DriftPage() {
  const router = useRouter();
  const { data, error } = useApi<DriftAlert[]>("/admin/fee-drift-alerts");
  const [detail, setDetail] = useState<DriftDetail | null>(null);

  function createDraft(d: DriftDetail) {
    if (!d.suggested_draft) return;
    window.sessionStorage.setItem(PREFILL_KEY, JSON.stringify(d.suggested_draft));
    router.push("/admin/fee-rules");
  }

  return (
    <main className="wide">
      <h1>Fee drift alerts</h1>
      <p className="muted">Raised when verified checkouts disagree with the active rules for a city.</p>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <table className="list">
        <thead>
          <tr>
            <th>Platform</th>
            <th>City</th>
            <th>Fee</th>
            <th>Outside rule</th>
            <th>Rules version</th>
            <th>Raised</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {(data ?? []).map((a) => (
            <tr key={a.id}>
              <td>{a.platform_id}</td>
              <td>{a.city}</td>
              <td>{a.fee_type}</td>
              <td>
                {a.outside_count}/{a.sample_count}
              </td>
              <td>{a.rule_set_version ?? "–"}</td>
              <td>{new Date(a.created_at).toLocaleString("en-IN")}</td>
              <td>
                <button
                  type="button"
                  onClick={async () => setDetail(await api<DriftDetail>(`/admin/fee-drift-alerts/${a.id}`))}
                >
                  Examples
                </button>
              </td>
            </tr>
          ))}
          {data?.length === 0 && (
            <tr>
              <td colSpan={7} className="muted">
                No open drift alerts.
              </td>
            </tr>
          )}
        </tbody>
      </table>
      {detail && (
        <section className="panel">
          <h2>
            {detail.platform_id} · {detail.fee_type} · {detail.city}
          </h2>
          <table className="list">
            <thead>
              <tr>
                <th>Pincode</th>
                <th>Fee charged</th>
                <th>Cart subtotal</th>
                <th>Local time</th>
                <th>Conditions</th>
              </tr>
            </thead>
            <tbody>
              {detail.observations.map((o) => (
                <tr key={o.id}>
                  <td>{o.pincode}</td>
                  <td>{rupees(o.amount_paise)}</td>
                  <td>{rupees(o.cart_subtotal_paise)}</td>
                  <td>{o.observed_local_time ?? "–"}</td>
                  <td>{o.condition_tags.join(", ") || "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>
            Suggested amount (median): <strong>{rupees(detail.suggested_amount_paise)}</strong>
          </p>
          <button
            type="button"
            className="primary"
            disabled={!detail.suggested_draft}
            onClick={() => createDraft(detail)}
          >
            Create draft from observations
          </button>
        </section>
      )}
    </main>
  );
}
