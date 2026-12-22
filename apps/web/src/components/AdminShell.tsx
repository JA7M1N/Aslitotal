"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";

import { getSession, setSession, type AdminSession } from "@/lib/api";

const NAV = [
  { href: "/admin", label: "Dashboard" },
  { href: "/admin/fee-rules", label: "Fee rules" },
  { href: "/admin/drift", label: "Drift alerts" },
  { href: "/admin/review", label: "Review queues" },
  { href: "/admin/sources", label: "Data sources" },
  { href: "/admin/affiliate", label: "Affiliate" },
  { href: "/admin/sponsored", label: "Sponsored" },
  { href: "/admin/audit", label: "Audit log", adminOnly: true },
];

let cached: { raw: string | null; value: AdminSession | null } = { raw: null, value: null };
function snapshot(): AdminSession | null {
  const raw = window.sessionStorage.getItem("asli.admin.session");
  if (raw !== cached.raw) cached = { raw, value: getSession() };
  return cached.value;
}
const subscribe = (cb: () => void) => {
  window.addEventListener("storage", cb);
  window.addEventListener("asli-admin-session", cb);
  return () => {
    window.removeEventListener("storage", cb);
    window.removeEventListener("asli-admin-session", cb);
  };
};

export function useAdminSession(): AdminSession | null {
  return useSyncExternalStore(subscribe, snapshot, () => null);
}

export function notifySessionChange(): void {
  window.dispatchEvent(new Event("asli-admin-session"));
}

export default function AdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const session = useAdminSession();
  const onLogin = pathname === "/admin/login";

  useEffect(() => {
    if (!onLogin && !getSession()) router.replace("/admin/login");
  }, [onLogin, session, router]);

  if (onLogin) return <div className="admin-login">{children}</div>;
  if (!session) return null;

  return (
    <div className="admin">
      <nav className="admin-nav" aria-label="Admin">
        <strong>AsliTotal admin</strong>
        {NAV.filter((n) => !n.adminOnly || session.role === "admin").map((n) => (
          <Link key={n.href} href={n.href} aria-current={pathname === n.href ? "page" : undefined}>
            {n.label}
          </Link>
        ))}
        <span className="admin-who">
          {session.email} ({session.role})
        </span>
        <button
          type="button"
          onClick={() => {
            setSession(null);
            notifySessionChange();
          }}
        >
          Sign out
        </button>
      </nav>
      <div className="admin-body">{children}</div>
    </div>
  );
}
