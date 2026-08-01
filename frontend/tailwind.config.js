/** @type {import('tailwindcss').Config} */
// Design-Tokens 1:1 aus monitoringnew.macht.gmbh / macht.gmbh/2026 übernommen
// (siehe ARCHITECTURE.md Abschnitt 14 "Design-System Macht IoT").
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "#0b1014",
        panel: "#151c22",
        panel2: "#1e2830",
        mborder: "#2a363f",
        mtext: "#e6ecef",
        muted: "#8a9aa5",
        accent: "#2aa198",
        accent2: "#3fd8cc",
        ok: "#3ecf8e",
        warn: "#f5b13f",
        down: "#f55f5f",
        pending: "#8a9aa5",
      },
      fontFamily: {
        sans: ["-apple-system", "Segoe UI", "Roboto", "sans-serif"],
      },
    },
  },
  plugins: [],
};
