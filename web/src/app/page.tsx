import { GewerbeApp } from "@/components/GewerbeApp";
import site from "../../public/site.json";

// Static pages written by seo.py. Plain links, so that search engines find them.
const LINKS = [
  ["/gewerbemieten-berlin", "Gewerbemieten Berlin"],
  ["/landeseigene-gewerbeflaechen-berlin", "Landeseigene Vermieter"],
  ["/nutzungsaenderung-berlin", "Leitfaden Nutzungsänderung"],
  ...(site.legal_pages
    ? [
        ["/impressum", "Impressum"],
        ["/datenschutz", "Datenschutz"],
      ]
    : []),
];

const jsonLd = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: site.name,
  url: `${site.base_url}/`,
  inLanguage: "de",
};

export default function HomePage() {
  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      {/* the app sizes itself to the window; here it shares the height with the link bar */}
      <div className="min-h-0 flex-1 [&>div]:!h-full">
        <GewerbeApp />
      </div>
      <nav
        aria-label="Mieten und Ratgeber"
        className="flex shrink-0 gap-x-4 overflow-x-auto whitespace-nowrap border-t bg-card px-3 text-xs text-muted-foreground sm:px-4"
      >
        {LINKS.map(([href, label]) => (
          <a key={href} href={href} className="py-2 underline-offset-2 hover:text-foreground hover:underline">
            {label}
          </a>
        ))}
      </nav>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
    </div>
  );
}
