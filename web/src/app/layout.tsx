import type { Metadata } from "next";
import site from "../../public/site.json";
import "./globals.css";

const title = "Gewerbeflächen Berlin: Läden, Büros und Werkstätten auf der Karte";
const description =
  "Gewerberäume zur Miete in Berlin auf einer Karte: mit Miete pro m², Umfeld, Konkurrenz und einer ersten Einschätzung, ob deine Geschäftsidee dort zulässig ist.";

export const metadata: Metadata = {
  metadataBase: new URL(site.base_url),
  title,
  description,
  alternates: { canonical: "/" },
  icons: { icon: "/icon.svg" },
  openGraph: {
    type: "website",
    locale: "de_DE",
    siteName: site.name,
    url: "/",
    title,
    description,
    images: [{ url: "/og.png", width: 1200, height: 630, alt: "Gewerbeflächen Berlin" }],
  },
  twitter: { card: "summary_large_image" },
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
