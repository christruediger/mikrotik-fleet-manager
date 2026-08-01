// Exakt aus monitoringnew.macht.gmbh übernommenes "M"-Mark (zwei Polygone:
// mono + Akzentfarbe), siehe ARCHITECTURE.md Abschnitt 14.
export default function Logo({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">
      <polygon fill="#e9eef2" points="24,100 24,42 60,10 60,54 47,41 47,80" />
      <polygon fill="#2aa198" points="96,100 96,10 60,54 72,54 72,100" />
    </svg>
  );
}
