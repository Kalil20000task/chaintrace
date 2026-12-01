import type { Level } from "../api";

export default function LevelBadge({ level, score }: { level: Level; score?: number }) {
  return (
    <span className={`badge level-${level}`}>
      {level}
      {score !== undefined && <strong> {Math.round(score)}</strong>}
    </span>
  );
}
