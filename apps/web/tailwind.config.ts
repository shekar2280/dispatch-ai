import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui", "sans-serif"],
        display: ["var(--font-display)", "var(--font-sans)", "ui-sans-serif", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "monospace"],
        deva: ["var(--font-deva)", "var(--font-sans)", "sans-serif"],
        serif: ["var(--font-serif)", "Georgia", "serif"],
      },
      colors: {
        background: "#FAF8F4",
        foreground: "#1A1A17",
        ink: {
          DEFAULT: "#1A1A17",
          soft: "#2A2A25",
          raised: "#3A3A35",
          secondary: "#2A2A25",
        },
        canvas: "#FAF8F4",
        wash: "#F0ECE4",
        mist: "#E3DDD3",
        line: "rgba(26, 26, 23, 0.08)",
        brand: {
          50: "#FAFAF7",
          100: "#F0F0EB",
          200: "#E0E0D8",
          300: "#C5C5BC",
          400: "#9A9A90",
          500: "#6E6E65",
          600: "#1A1A17",
          700: "#131310",
          800: "#0D0D0B",
          900: "#070705",
          DEFAULT: "#1A1A17",
        },
        signal: {
          DEFAULT: "#C4A265",
          soft: "#F5EFE0",
          deep: "#9A7B3F",
        },
        neutral: {
          50: "#FAF9F6",
          100: "#F2F0EC",
          200: "#E6E3DD",
          300: "#D4CFC6",
          400: "#A8A299",
          500: "#7A756C",
          600: "#5A5650",
          700: "#3D3A36",
          800: "#252320",
          900: "#1A1816",
          950: "#0F0E0D",
        },
        /* Marketing + auth palette, sampled from the clinic illustrations. */
        forest: {
          50: "#F1F6F3",
          100: "#E2EDE7",
          200: "#C3DACE",
          300: "#A7D7BF",
          400: "#6FAF92",
          500: "#2F7A60",
          600: "#1E6650",
          700: "#16503F",
          800: "#0F3B32",
          900: "#0B2E27",
          950: "#071F1A",
          DEFAULT: "#0F3B32",
        },
        cream: {
          DEFAULT: "#F7F3EA",
          deep: "#EFE8DA",
        },
        clay: "#C2603F",
        card: {
          DEFAULT: "#FFFFFF",
          border: "rgba(26, 26, 23, 0.08)",
        },
      },
      borderRadius: {
        xl: "10px",
        "2xl": "14px",
        "3xl": "18px",
      },
      boxShadow: {
        "2xs": "0 1px 1px rgba(26, 26, 23, 0.03)",
        xs: "0 1px 2px rgba(26, 26, 23, 0.05)",
        card: "0 1px 2px rgba(26, 26, 23, 0.03), 0 8px 24px -12px rgba(26, 26, 23, 0.08)",
        pop: "0 2px 6px rgba(26, 26, 23, 0.05), 0 24px 48px -16px rgba(26, 26, 23, 0.18)",
        glow: "0 0 0 1px rgba(196, 162, 101, 0.35), 0 12px 32px -8px rgba(196, 162, 101, 0.30)",
      },
      scale: {
        98: "0.98",
      },
      backdropBlur: {
        xs: "2px",
        glass: "16px",
      },
      animation: {
        "pulse-glow": "pulseGlow 2s cubic-bezier(0.4, 0, 0.6, 1) infinite",
        "alert-blink": "alertBlink 1.2s ease-in-out infinite",
        shimmer: "shimmer 1.6s linear infinite",
        rise: "rise .5s cubic-bezier(.2,.7,.2,1) both",
        "pop-in": "popIn .16s cubic-bezier(.2,.7,.2,1) both",
      },
      keyframes: {
        pulseGlow: {
          "0%, 100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.6", transform: "scale(1.03)" },
        },
        alertBlink: {
          "0%, 100%": { borderColor: "rgba(244, 63, 94, 0.9)", boxShadow: "0 0 24px rgba(244, 63, 94, 0.35)" },
          "50%": { borderColor: "rgba(244, 63, 94, 0.25)", boxShadow: "0 0 8px rgba(244, 63, 94, 0.08)" },
        },
        shimmer: {
          "0%": { backgroundPosition: "200% 0" },
          "100%": { backgroundPosition: "-200% 0" },
        },
        rise: {
          from: { opacity: "0", transform: "translateY(12px)" },
          to: { opacity: "1", transform: "none" },
        },
        popIn: {
          from: { opacity: "0", transform: "translateY(-4px) scale(.98)" },
          to: { opacity: "1", transform: "none" },
        },
      },
    },
  },
  plugins: [],
};

export default config;
