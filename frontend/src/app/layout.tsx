import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/components/AuthProvider";
import { FloatingGenieAssistant } from "@/components/FloatingGenieAssistant";
import { GlobalGenieProvider } from "@/components/GlobalGenieProvider";
import { MobileBottomNav } from "@/components/MobileBottomNav";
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
            <main className="pb-20 md:pb-0">{children}</main>
            <MobileBottomNav />
            <FloatingGenieAssistant />
          </GlobalGenieProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
