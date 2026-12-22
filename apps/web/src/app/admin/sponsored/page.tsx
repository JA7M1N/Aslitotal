"use client";

import { useState } from "react";

import { useAdminSession } from "@/components/AdminShell";
import { useApi } from "@/components/useApi";
import { api, ApiError } from "@/lib/api";

type Placement = {
  id: string;
  brand: string;
  product_id: string;
  slot: "search_top" | "substitute_suggestion";
  label_text: string;
  starts_at: string;
  ends_at: string;
  active: boolean;
};

export default function SponsoredPage() {
  const session = useAdminSession();
  const isAdmin = session?.role === "admin";
  const { data, error, reload } = useApi<Placement[]>("/admin/sponsored");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [form, setForm] = useState({
    brand: "",
    product_id: "",
    slot: "search_top",
    label_text: "Sponsored",
    starts_at: "",
    ends_at: "",
  });

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api("/admin/sponsored", {
        body: {
          ...form,
          starts_at: new Date(form.starts_at).toISOString(),
          ends_at: new Date(form.ends_at).toISOString(),
        },
      });
      setMsg({ ok: true, text: "Placement created." });
      reload();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof ApiError ? err.message : String(err) });
    }
  }

  async function toggle(p: Placement) {
    try {
      await api(`/admin/sponsored/${p.id}`, { method: "PATCH", body: { active: !p.active } });
      reload();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof ApiError ? err.message : String(err) });
    }
  }

  return (
    <main className="wide">
      <h1>Sponsored placements</h1>
      <p className="muted">
        Shown beside results with a visible &ldquo;Sponsored&rdquo; label and the brand. They never enter the ranked
        options or change the cheapest total. One live placement per slot.
      </p>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {msg && <p className={msg.ok ? "ok" : "error"}>{msg.text}</p>}
      <table className="list">
        <thead>
          <tr>
            <th>Brand</th>
            <th>Slot</th>
            <th>Label</th>
            <th>Product</th>
            <th>Window</th>
            <th>Status</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {(data ?? []).map((p) => (
            <tr key={p.id}>
              <td>{p.brand}</td>
              <td>{p.slot}</td>
              <td>{p.label_text}</td>
              <td>
                <code>{p.product_id.slice(0, 8)}…</code>
              </td>
              <td>
                {new Date(p.starts_at).toLocaleDateString("en-IN")} – {new Date(p.ends_at).toLocaleDateString("en-IN")}
              </td>
              <td>{p.active ? "active" : "off"}</td>
              <td>
                {isAdmin && (
                  <button type="button" onClick={() => toggle(p)}>
                    {p.active ? "Turn off" : "Turn on"}
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {isAdmin && (
        <form className="panel row" onSubmit={create}>
          <h2 style={{ width: "100%" }}>New placement</h2>
          <label>
            Brand
            <input value={form.brand} onChange={(e) => setForm({ ...form, brand: e.target.value })} required />
          </label>
          <label>
            Product id
            <input
              value={form.product_id}
              onChange={(e) => setForm({ ...form, product_id: e.target.value })}
              required
            />
          </label>
          <label>
            Slot
            <select value={form.slot} onChange={(e) => setForm({ ...form, slot: e.target.value })}>
              <option value="search_top">search_top</option>
              <option value="substitute_suggestion">substitute_suggestion</option>
            </select>
          </label>
          <label>
            Label (must say Sponsored)
            <input
              value={form.label_text}
              onChange={(e) => setForm({ ...form, label_text: e.target.value })}
              required
            />
          </label>
          <label>
            Starts
            <input
              type="datetime-local"
              value={form.starts_at}
              onChange={(e) => setForm({ ...form, starts_at: e.target.value })}
              required
            />
          </label>
          <label>
            Ends
            <input
              type="datetime-local"
              value={form.ends_at}
              onChange={(e) => setForm({ ...form, ends_at: e.target.value })}
              required
            />
          </label>
          <button type="submit" className="primary">
            Create
          </button>
        </form>
      )}
    </main>
  );
}
