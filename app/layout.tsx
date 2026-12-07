import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ResumeAI — Intelligent Resume Analyzer",
  description:
    "Upload a PDF resume, choose your AI strategy, and get deep insights about any candidate in seconds. Gemini 2.5 Flash-Lite via Google AI Studio.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
