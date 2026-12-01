import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ReportSummary, RuleInfo, Scenario, short } from "../api";
import LevelBadge from "../components/LevelBadge";

export default function Home() {
  const [address, setAddress] = useState("");
  const [hops, setHops] = useState(3);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [recent, setRecent] = useState<ReportSummary[]>([]);
  const [rules, setRules] = useState<RuleInfo[]>([]);
  const navigate = useNavigate();

  useEffect(() => {
    api.scenarios().then(setScenarios).catch(() => {});
    api.recent().then(setRecent).catch(() => {});
    api.rules().then(setRules).catch(() => {});
  }, []);

  const submit = async (e?: FormEvent, value = address) => {
    e?.preventDefault();
    setError("");
    setBusy(true);
    try {
      const job = await api.submit(value.trim(), hops);
      navigate(`/jobs/${job.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <>
      <section className="hero">
        <h1>Screen a crypto wallet for money-laundering risk</h1>
        <p>
          Enter an Ethereum or Bitcoin address. ChainTrace follows the money up to {hops} hops, groups addresses owned by
          the same entity, checks them against known mixers, sanctioned and illicit addresses, and explains every point of
          the score. Each report is hashed and anchored on Ethereum so auditors can prove it was never changed.
        </p>
        <form className="search" onSubmit={submit}>
          <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="0x… or bc1… / 1… / 3…"
                 aria-label="Wallet address" spellCheck={false} />
          <select value={hops} onChange={(e) => setHops(Number(e.target.value))} aria-label="Hops">
            {[1, 2, 3, 4].map((h) => <option key={h} value={h}>{h} hop{h > 1 ? "s" : ""}</option>)}
          </select>
          <button disabled={busy || !address.trim()}>{busy ? "Submitting…" : "Screen address"}</button>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      {scenarios.length > 0 && (
        <section>
          <h2>Try a demo scenario</h2>
          <p className="muted">Offline demo dataset: invented wallets around real, public mixer contracts.</p>
          <div className="cards">
            {scenarios.map((s) => (
              <button key={s.key} className="card scenario" onClick={() => submit(undefined, s.address)} disabled={busy}>
                <div className="card-head">
                  <span className={`chain chain-${s.chain}`}>{s.chain === "ethereum" ? "ETH" : "BTC"}</span>
                  <strong>{s.title}</strong>
                </div>
                <p>{s.description}</p>
                <code>{short(s.address, 8)}</code>
              </button>
            ))}
          </div>
        </section>
      )}

      <div className="two-col">
        <section>
          <h2>Recent reports</h2>
          {recent.length === 0 ? <p className="muted">No reports yet - screen an address above.</p> : (
            <table className="table">
              <thead><tr><th>Address</th><th>Chain</th><th>Risk</th><th>On-chain</th><th /></tr></thead>
              <tbody>
                {recent.map((r) => (
                  <tr key={r.id}>
                    <td><code>{short(r.address, 6)}</code></td>
                    <td>{r.chain}</td>
                    <td><LevelBadge level={r.level} score={r.score} /></td>
                    <td className={`anchor-${r.anchor_status}`}>{r.anchor_status}</td>
                    <td><Link to={`/reports/${r.id}`}>Open →</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        <section>
          <h2>Active risk rules</h2>
          <ul className="rule-list">
            {rules.map((r) => (
              <li key={r.name}><strong>{r.title}</strong> <span className="muted">up to {r.weight} pts</span><br /><span className="small">{r.description}</span></li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}
