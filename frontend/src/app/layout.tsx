import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/lib/auth-context";

export const metadata: Metadata = {
  title: "Twiggy Genie — Intelligence Layer for AI-Native Food Commerce",
  description:
    "Multi-agent, safety-first AI food commerce platform powered by MCP, Allergy Shield, and deterministic transactional security.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
