import type { Config } from "tailwindcss";

/**
 * Design tokens from the admin-UI spec. Kept here (not scattered) so the whole
 * app stays visually consistent. Palette, radius and type scale mirror the brief.
 */
const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#F4F5F7",
        surface: "#FFFFFF",
        border: "#E6E8EC",
        ink: "#101114",
        muted: "#6B7280",
        secondary: "#4B5563",
        accent: "#4F46E5",
        success: "#047857",
        warning: "#B45309",
        sidebar: {
          DEFAULT: "#111827",
          text: "#C9CDD6",
          active: "#1F2937",
        },
        thead: "#FBFBFC",
      },
      borderRadius: {
        card: "11px",
      },
      fontFamily: {
        sans: ["var(--font-inter)", "Inter", "system-ui", "sans-serif"],
      },
      fontSize: {
        stat: ["31px", { lineHeight: "1.1", fontWeight: "600" }],
        section: ["15px", { lineHeight: "1.3", fontWeight: "600" }],
        body: ["13.5px", { lineHeight: "1.5" }],
        th: ["11px", { lineHeight: "1.2", letterSpacing: "0.07em" }],
      },
    },
  },
  plugins: [],
};

export default config;
