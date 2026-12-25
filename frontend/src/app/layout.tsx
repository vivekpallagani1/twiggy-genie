import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/components/AuthProvider";
import { FloatingGenieAssistant } from "@/components/FloatingGenieAssistant";
import { GlobalGenieProvider } from "@/components/GlobalGenieProvider";
import { Navbar } from "@/components/Navbar";

export const metadata: Metadata = {
  title: "Twiggy Genie — Safe AI Food Ordering",
  description:
    "Conversational food delivery assistant with deterministic dietary & allergen guardrails, Streamable HTTP MCP tools, and explicit order confirmation.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-brand-cream font-sans text-brand-ink antialiased">
        <AuthProvider>
          <GlobalGenieProvider>
            <Navbar />
            <main>{children}</main>
            <FloatingGenieAssistant />
          </GlobalGenieProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
