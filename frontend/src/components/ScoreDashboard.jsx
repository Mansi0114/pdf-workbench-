import { useEffect, useState } from "react";

function clamp(value) {
  return Math.max(0, Math.min(100, value || 0));
}

function scoreTone(score) {
  if (score > 70) return "good";
  if (score >= 40) return "warn";
  return "bad";
}

function MetricBar({ label, value, tone }) {
  return (
    <div className="score-metric">
      <div className="score-metric-head">
        <span>{label}</span>
        <strong>{clamp(value)}%</strong>
      </div>
      <div className="score-bar">
        <div className={`score-bar-fill ${tone}`} style={{ width: `${clamp(value)}%` }} />
      </div>
    </div>
  );
}

export default function ScoreDashboard({ score }) {
  const overall = clamp(score?.overall);
  const [animatedOverall, setAnimatedOverall] = useState(0);

  useEffect(() => {
    if (!score) {
      setAnimatedOverall(0);
      return undefined;
    }

    let current = 0;
    const timer = window.setInterval(() => {
      current = Math.min(overall, current + 2);
      setAnimatedOverall(current);
      if (current >= overall) {
        window.clearInterval(timer);
      }
    }, 20);

    return () => window.clearInterval(timer);
  }, [overall, score]);

  if (!score) {
    return (
      <div className="feature-card">
        <div className="card-title-row">
          <h3>Integrity score</h3>
        </div>
        <div className="empty-state">Score unavailable.</div>
      </div>
    );
  }

  return (
    <div className="feature-card">
      <div className="card-title-row">
        <h3>Integrity score</h3>
      </div>
      <div className={`score-circle ${scoreTone(overall)}`}>
        <span>{animatedOverall}</span>
        <small>/ 100</small>
      </div>
      <MetricBar label="Compression Efficiency" value={score.compression_efficiency} tone="blue" />
      <MetricBar label="Blank Page Waste" value={score.blank_space_waste} tone="red" />
      <MetricBar label="Content Balance" value={score.content_density_balance} tone="purple" />
      <div className="score-foot">Version Bloat: {score.version_bloat_index ?? 0}x</div>
    </div>
  );
}
