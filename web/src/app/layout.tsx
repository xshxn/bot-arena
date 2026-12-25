import type { Metadata, Viewport } from "next";
import { Big_Shoulders, Instrument_Sans } from "next/font/google";
import { Nav } from "@/components/Nav";
import { LINKS } from "@/lib/links";
import "./globals.css";

// Tall and narrow, like the numbers on a stadium scoreboard.
const display = Big_Shoulders({
  subsets: ["latin"],
  weight: "variable",
  variable: "--display",
  adjustFontFallback: false,
});
const body = Instrument_Sans({ subsets: ["latin"], variable: "--body" });

// The picture for shared links is opengraph-image.png in this folder. Next.js adds it to every page.
export const metadata: Metadata = {
  metadataBase: new URL("https://botarena.eshans.me"),
  title: { default: "Bot Arena", template: "%s | Bot Arena" },
  description: "AI models write bots, the bots fight, and the models study how they lost.",
  openGraph: { siteName: "Bot Arena", type: "website" },
  twitter: { card: "summary_large_image" },
};

export const viewport: Viewport = { themeColor: "#07080b", colorScheme: "dark" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body>
        <a href="#content" className="skip">
          Skip to the content
        </a>
        <Nav />
        <main id="content" tabIndex={-1}>
          {children}
        </main>
        <footer className="footer">
          <span>Bot Arena</span>
          <span>AI models write the bots. Every match here was really played.</span>
          <nav aria-label="About the author">
            {LINKS.map((link) => (
              <a key={link.name} href={link.href}>
                {link.name}
              </a>
            ))}
          </nav>
        </footer>
      </body>
    </html>
  );
}
