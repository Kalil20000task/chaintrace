import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, Job, short } from "../api";

const STAGES = [
  ["fetch", "Fetching transactions"],
  ["cluster", "Clustering addresses"],
  ["attribute", "Matching known labels"],
  ["evaluate", "Evaluating risk rules"],
  ["build", "Building the report"],
];

/** The API answers immediately (ADR-3); this page polls the job until the worker has finished. */
export default function JobPage() {
  const { id = "" } = useParams();
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const j = await api.job(id);
        if (stop) return;
        setJob(j);
        if (j.status === "done" && j.report_id) navigate(`/reports/${j.report_id}`, { replace: true });
        else if (j.status !== "failed") setTimeout(tick, 800);
      } catch (e) {
        setError((e as Error).message);
      }
    };
    tick();
    return () => { stop = true; };
  }, [id, navigate]);

  if (error) return <p className="error">{error}</p>;
  if (!job) return <p className="muted">Loading…</p>;
  const current = STAGES.findIndex(([k]) => k === job.stage);

  return (
    <section className="panel narrow">
      <h1>Screening {short(job.address, 8)}</h1>
      <p className="muted">{job.chain} · up to {job.max_hops} hops · job {short(job.id, 4)}</p>
      {job.status === "failed" ? (
        <div className="error-box">
          <strong>The screening failed.</strong>
          <p>{job.error}</p>
          <Link to="/">← Try again</Link>
        </div>
      ) : (
        <ol className="stages">
          {STAGES.map(([key, label], i) => (
            <li key={key} className={i < current ? "done" : i === current ? "active" : ""}>{label}</li>
          ))}
        </ol>
      )}
      {job.status === "queued" && <p className="muted">Waiting for a worker…</p>}
    </section>
  );
}
