import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Gewerbeflächen Berlin · Standort- & Café-Entscheidung",
  description:
    "Berliner Gewerbe- und Ladenflächen auf der Karte – mit Lage-Score, €/m², Bezirks-Benchmarks, Café-Eignung und vorläufiger Planungsrechtsprüfung.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="de" suppressHydrationWarning>
      <body className="font-sans">{children}</body>
    </html>
  );
}
