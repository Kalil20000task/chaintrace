import type { Level } from "../api";

// Semi-circular gauge 0-100
export default function ScoreGauge({ score, level }: { score: number; level: Level }) {
  const r = 80;
  const c = Math.PI * r;
  const filled = (Math.min(100, Math.max(0, score)) / 100) * c;
  return (
    <div className="gauge">
      <svg viewBox="0 0 200 115" width="220" role="img" aria-label={`Risk score ${score} of 100`}>
        <path d="M20 100 A80 80 0 0 1 180 100" className="gauge-track" />
        <path d="M20 100 A80 80 0 0 1 180 100" className={`gauge-fill fill-${level}`}
              strokeDasharray={`${filled} ${c}`} />
        <text x="100" y="88" textAnchor="middle" className="gauge-score">{Math.round(score)}</text>
        <text x="100" y="108" textAnchor="middle" className="gauge-caption">risk score / 100</text>
      </svg>
      <div className={`gauge-level level-text-${level}`}>{level.toUpperCase()} RISK</div>
    </div>
  );
}
