import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Vault: chat with your documents, privately",
  description: "A self-hosted knowledge vault. Your documents are searched and answered by a model running on your own machine.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
