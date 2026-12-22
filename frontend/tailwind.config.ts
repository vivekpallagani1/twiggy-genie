import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          orange: "#F97316",
          "orange-dark": "#C2410C",
          gold: "#FFB347",
          "orange-soft": "#FFF0E5",
          cream: "#FFF5E6",
          ink: "#17212B",
          muted: "#475569",
          border: "#F0DFC8",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
      },
      boxShadow: {
        card: "0 10px 30px -12px rgba(23, 33, 43, 0.08), 0 4px 12px -6px rgba(23, 33, 43, 0.04)",
        "card-hover":
          "0 22px 44px -14px rgba(194, 65, 12, 0.16), 0 8px 18px -8px rgba(23, 33, 43, 0.08)",
        glow: "0 10px 26px -6px rgba(249, 115, 22, 0.42)",
      },
      keyframes: {
        floatSlow: {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%": { transform: "translateY(-8px)" },
        },
        fadeUp: {
          "0%": { opacity: "0", transform: "translateY(12px)" },
          "100%": { opacity: "1", transform: "translateY(0px)" },
        },
        popIn: {
          "0%": { opacity: "0", transform: "scale(0.96)" },
          "100%": { opacity: "1", transform: "scale(1)" },
        },
      },
      animation: {
        "float-slow": "floatSlow 6s ease-in-out infinite",
        "fade-up": "fadeUp 0.22s ease-out both",
        "pop-in": "popIn 0.28s cubic-bezier(0.16, 1, 0.3, 1) both",
      },
    },
  },
  plugins: [],
};

export default config;
