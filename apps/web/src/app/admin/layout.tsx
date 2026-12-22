import type { Metadata } from "next";

import AdminShell from "@/components/AdminShell";

export const metadata: Metadata = { title: "AsliTotal admin", robots: { index: false } };

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  return <AdminShell>{children}</AdminShell>;
}
