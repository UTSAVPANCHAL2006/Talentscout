import type { Metadata } from "next";
import { Funnel_Display, Funnel_Sans, JetBrains_Mono } from "next/font/google";
import "./globals.css";

// Fonts are downloaded at build time and served by Next.js (no runtime request to Google).
const sans = Funnel_Sans({ subsets: ["latin"], variable: "--font-sans" });
const display = Funnel_Display({ subsets: ["latin"], variable: "--font-display" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono" });

export const metadata: Metadata = {
  title: "Talent Market Scout",
  description: "Human-in-the-loop LangGraph agent that turns a hiring request into an evidence-backed market brief",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${display.variable} ${mono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
