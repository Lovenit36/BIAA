import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL("https://graphrag-assistant.sharmalovenit.chatgpt.site"),
  title: "BIAA",
  description: "A graph-grounded AI workspace for connected document intelligence.",
  openGraph: {
    title: "BIAA",
    description: "Knowledge, connected.",
    type: "website",
    images: [
      {
        url: "https://graphrag-assistant.sharmalovenit.chatgpt.site/og.png",
        width: 1200,
        height: 630,
        alt: "BIAA — Business Impact Analysis Assistant.",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "BIAA",
    description: "Knowledge, connected.",
    images: ["https://graphrag-assistant.sharmalovenit.chatgpt.site/og.png"],
  },
  icons: {
    icon: "/favicon.svg",
    shortcut: "/favicon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
