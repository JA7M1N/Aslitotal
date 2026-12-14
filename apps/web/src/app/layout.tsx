import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AsliTotal",
  description: "Compare the full landed cart total across quick-commerce apps.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        {children}
        <footer>Not affiliated with any platform.</footer>
      </body>
    </html>
  );
}
