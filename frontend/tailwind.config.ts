import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#fff7f2",
          100: "#ffede2",
          200: "#ffd7c1",
          300: "#fdb795",
          400: "#f78f62",
          500: "#ee6a36",
          600: "#da4f1e",
          700: "#b63c18",
          800: "#913218",
          900: "#772d18",
          950: "#401509",
        },
        // Warm editorial neutral scale used across the whole app.
        stone: {
          50: "#f7f6f4",
          100: "#efede9",
          200: "#e0dcd5",
          300: "#c8c2b8",
          400: "#a69e92",
          500: "#857c70",
          600: "#6a6257",
          700: "#544d45",
          800: "#3d3833",
          900: "#26231f",
          950: "#141210",
        },
        ink: {
          50: "#f6f5f3",
          100: "#e9e6e1",
          200: "#d3cec5",
          300: "#b0a99d",
          400: "#8a8275",
          500: "#696156",
          600: "#504a42",
          700: "#3a3530",
          800: "#23201c",
          900: "#12100e",
          950: "#0a0908",
        },
        surface: {
          50: "#faf8f4",
          100: "#f3efe8",
          200: "#e8e1d6",
          900: "#16130f",
          950: "#0c0b0a",
        },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "Plus Jakarta Sans", "Inter", "Segoe UI", "system-ui", "sans-serif"],
        display: ["var(--font-display)", "Outfit", "Plus Jakarta Sans", "system-ui", "sans-serif"],
        script: ["var(--font-script)", "Caveat", "cursive"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(24, 20, 15, 0.04), 0 12px 32px -18px rgba(24, 20, 15, 0.18)",
        lift: "0 2px 4px rgba(24, 20, 15, 0.05), 0 24px 48px -20px rgba(24, 20, 15, 0.28)",
        glow: "0 18px 50px -18px rgba(238, 106, 54, 0.55)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(10px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-400px 0" },
          "100%": { backgroundPosition: "400px 0" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.45s cubic-bezier(0.22, 1, 0.36, 1) both",
        shimmer: "shimmer 1.8s linear infinite",
      },
    },
  },
  plugins: [],
};

export default config;
