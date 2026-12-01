import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, explorerTx, Report, short, Verification } from "../api";
import FlowGraph from "../components/FlowGraph";
import ScoreGauge from "../components/ScoreGauge";

const HEURISTIC_NAMES: Record<string, string> = {
  multi_input: "Multi-input (addresses spent together)",
  one_time_change: "One-time change address",
  deposit_address: "Shared exchange deposit address",
};

export default function ReportPage() {
  const { id = "" } = useParams();
  const [data, setData] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [verification, setVerification] = useState<Verification | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [focus, setFocus] = useState<string[]>([]);

  useEffect(() => {
    let stop = false;
    const load = () => api.report(id).then((r) => {
      if (stop) return;
      setData(r);
      if (r.anchor.status === "pending") setTimeout(load, 1500); // anchoring runs asynchronously
    }).catch((e) => setError(e.message));
    load();
    return () => { stop = true; };
  }, [id]);

  const r = data?.report;
  const fired = useMemo(() => r?.rules.filter((x) => x.fired) ?? [], [r]);
  const passed = useMemo(() => r?.rules.filter((x) => !x.fired) ?? [], [r]);
  const allEvidence = useMemo(() => fired.flatMap((x) => x.evidence), [fired]);

  if (error) return <p className="error">{error}</p>;
  if (!data || !r) return <p className="muted">Loading report…</p>;

  const verify = async () => {
    setVerifying(true);
    try { setVerification(await api.verify(id)); } catch (e) { setError((e as Error).message); }
    setVerifying(false);
  };

  return (
    <>
      <p><Link to="/">← New screening</Link></p>
      <section className="panel report-head">
        <ScoreGauge score={r.score} level={r.level} />
        <div className="report-meta">
          <h1>Risk report</h1>
          <code className="address">{r.address}</code>
          <dl>
            <dt>Chain</dt><dd>{r.chain}</dd>
            <dt>Analysed</dt><dd>{r.stats.transactions} transactions · {r.stats.addresses} addresses · {r.max_hops} hops</dd>
            <dt>Cluster</dt><dd>{r.cluster.size} address{r.cluster.size > 1 ? "es" : ""} controlled by the same entity</dd>
            <dt>Received / sent</dt><dd>{r.cluster.inflow.toLocaleString()} / {r.cluster.outflow.toLocaleString()} {r.cluster.unit}</dd>
            <dt>Data source</dt><dd>{r.data_source === "demo" ? "offline demo dataset" : r.data_source}</dd>
            <dt>Generated</dt><dd>{new Date(r.generated_at).toLocaleString()}</dd>
          </dl>
        </div>
      </section>

      <section className="panel">
        <h2>Why this score</h2>
        {fired.length === 0 && <p className="ok">No risk rule fired: no links to mixers, sanctioned or illicit addresses were found within {r.max_hops} hops.</p>}
        {fired.map((x) => (
          <div key={x.rule} className="rule fired" onMouseEnter={() => setFocus(x.evidence)} onMouseLeave={() => setFocus([])}>
            <div className="rule-head">
              <strong>{x.title}</strong>
              <span className="points">+{x.points.toFixed(1)} <small>/ {x.weight}</small></span>
            </div>
            <div className="bar"><span style={{ width: `${(x.points / x.weight) * 100}%` }} /></div>
            <p>{x.explanation}</p>
            {x.evidence.length > 0 && (
              <details>
                <summary>Evidence: {x.evidence.length} transaction{x.evidence.length > 1 ? "s" : ""}</summary>
                <ul className="evidence">
                  {x.evidence.map((tx) => {
                    const link = explorerTx(r.chain, tx, r.data_source);
                    return <li key={tx}>{link ? <a href={link} target="_blank" rel="noreferrer"><code>{short(tx, 10)}</code></a> : <code>{short(tx, 10)}</code>}</li>;
                  })}
                </ul>
              </details>
            )}
          </div>
        ))}
        {passed.length > 0 && (
          <p className="muted small">Checked without findings: {passed.map((x) => x.title).join(", ")}.</p>
        )}
      </section>

      <section className="panel">
        <h2>Fund flow</h2>
        <p className="muted small">Hover a rule above to highlight its evidence. Click a node for details. Teal ring = same entity as the screened address.</p>
        <FlowGraph nodes={r.graph.nodes} edges={r.graph.edges} unit={r.cluster.unit} highlight={focus.length ? focus : allEvidence} />
        {r.graph.truncated && <p className="muted small">Graph truncated to the first 300 transfers.</p>}
      </section>

      <div className="two-col">
        <section className="panel">
          <h2>Clustering</h2>
          {Object.keys(r.cluster.heuristics).length === 0 ? (
            <p className="muted">No other addresses could be linked to this wallet with confidence.</p>
          ) : (
            Object.entries(r.cluster.heuristics).map(([h, addrs]) => (
              <div key={h}>
                <strong>{HEURISTIC_NAMES[h] || h}</strong>
                <ul className="evidence">{addrs.map((a) => <li key={a}><code>{short(a, 10)}</code></li>)}</ul>
              </div>
            ))
          )}
        </section>

        <section className="panel">
          <h2>Integrity</h2>
          <p className="small muted">SHA-256 of this report. It is stored on Ethereum (ReportRegistry contract), so any later change to the report is detectable.</p>
          <code className="hash">{data.hash}</code>
          <p>
            On-chain anchor: <strong className={`anchor-${data.anchor.status}`}>{data.anchor.status}</strong>
            {data.anchor.tx_hash && <><br /><span className="small">tx <code>{short(data.anchor.tx_hash, 10)}</code></span></>}
            {data.anchor.anchored_at && <><br /><span className="small">{new Date(data.anchor.anchored_at).toLocaleString()}</span></>}
          </p>
          <button onClick={verify} disabled={verifying}>{verifying ? "Verifying…" : "Verify against blockchain"}</button>
          {verification && (
            <div className={`verify verify-${verification.status}`} role="status">
              <strong>{{ valid: "✔ Report is authentic", tampered: "✖ Report was modified", not_anchored: "Not anchored yet", unavailable: "Blockchain not available" }[verification.status]}</strong>
              <p>{verification.message}</p>
              {verification.onchain_hash && <p className="small">on-chain: <code>{short(verification.onchain_hash, 12)}</code></p>}
            </div>
          )}
        </section>
      </div>
    </>
  );
}
