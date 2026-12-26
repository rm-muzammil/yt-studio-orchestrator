import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Ilm Decode — Studio Control Plane",
  description: "Thin Neon + Vercel control plane for yt-studio-orchestrator",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
