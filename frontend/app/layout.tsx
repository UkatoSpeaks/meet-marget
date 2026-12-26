import type { Metadata } from "next";
import { Atkinson_Hyperlegible_Next } from "next/font/google";
import "./globals.css";

// Designed for low-vision readers; variable weight, self-hosted by next/font at build time.
const atkinson = Atkinson_Hyperlegible_Next({ variable: "--font-atkinson", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Meet Margaret",
  description: "Practise the conversation before the care.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en-AU" className={atkinson.variable}>
      <body className="font-sans">{children}</body>
    </html>
  );
}
