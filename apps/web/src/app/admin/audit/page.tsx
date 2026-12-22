"use client";

import { useApi } from "@/components/useApi";

type Entry = {
  id: string;
  actor: string;
  action: string;
  entity: string;
  entity_id: string | null;
  diff: unknown;
  ts: string;
};

export default function AuditPage() {
  const { data, error } = useApi<Entry[]>("/admin/audit-log?limit=100");
  return (
    <main className="wide">
      <h1>Audit log</h1>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <table className="list">
        <thead>
          <tr>
            <th>When</th>
            <th>Who</th>
            <th>Action</th>
            <th>Entity</th>
            <th>Change</th>
          </tr>
        </thead>
        <tbody>
          {(data ?? []).map((e) => (
            <tr key={e.id}>
              <td>{new Date(e.ts).toLocaleString("en-IN")}</td>
              <td>{e.actor}</td>
              <td>{e.action}</td>
              <td>
                {e.entity}
                {e.entity_id ? ` ${e.entity_id.slice(0, 8)}…` : ""}
              </td>
              <td>
                <code className="diff">{e.diff ? JSON.stringify(e.diff) : ""}</code>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  );
}
