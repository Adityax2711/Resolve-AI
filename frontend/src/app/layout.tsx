import type { Metadata } from "next";
import { SpeedInsights } from "@vercel/speed-insights/next";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "ResolveAI — Refund Investigation & Resolution Platform",
  description:
    "Enterprise refund investigation, deterministic authorization, and human-in-the-loop resolution console.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-[#F8FAFC] text-[#0F172A]">
        <Providers>{children}</Providers>
        <SpeedInsights />
      </body>
    </html>
  );
}
