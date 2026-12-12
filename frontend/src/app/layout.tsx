import type { Metadata } from "next";
import "./globals.css";
import { WorkspaceProvider } from "@/context/WorkspaceContext";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "360° Garments Factory Executive Dashboard",
  description:
    "Multi-tenant SaaS Executive Command Center, 11-Module Analytics, Universal 5-Channel Ingestion Hub & Grounded AI Reasoning.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased min-h-screen bg-slate-50 text-slate-900">
        <WorkspaceProvider>
          <AppShell>{children}</AppShell>
        </WorkspaceProvider>
      </body>
    </html>
  );
}
