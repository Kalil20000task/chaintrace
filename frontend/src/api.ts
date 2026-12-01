// Typed client for the ChainTrace REST API.
export type Level = "low" | "medium" | "high" | "critical";

export interface Job {
  id: string; address: string; chain: string; max_hops: number;
  status: "queued" | "running" | "done" | "failed"; stage: string | null; error: string | null;
  report_id: string | null; created_at: string;
}
export interface RuleResult {
  rule: string; title: string; fired: boolean; points: number; weight: number;
  explanation: string; evidence: string[]; related_addresses: string[];
}
export interface GraphNode { id: string; hop: number | null; in_cluster: boolean; is_seed: boolean; label: string | null; category: string | null }
export interface GraphEdge { source: string; target: string; tx_hash: string; value: number; timestamp: number }
export interface ReportBody {
  version: string; address: string; chain: string; max_hops: number; data_source: string;
  score: number; level: Level; rules: RuleResult[]; generated_at: string;
  cluster: { size: number; members: string[]; heuristics: Record<string, string[]>; inflow: number; outflow: number; unit: string };
  stats: { transactions: number; addresses: number; labelled_addresses: number };
  graph: { nodes: GraphNode[]; edges: GraphEdge[]; truncated: boolean };
}
export interface Report {
  id: string; address: string; chain: string; score: number; level: Level; created_at: string;
  anchor_status: string; hash: string;
  anchor: { status: string; tx_hash: string | null; anchored_at: string | null; error: string | null };
  report: ReportBody;
}
export interface ReportSummary { id: string; address: string; chain: string; score: number; level: Level; created_at: string; anchor_status: string }
export interface Verification {
  report_id: string; status: "valid" | "tampered" | "not_anchored" | "unavailable";
  computed_hash: string; stored_hash: string; onchain_hash: string | null; anchored_at: string | null;
  anchor_tx: string | null; message: string;
}
export interface Scenario { key: string; address: string; chain: string; title: string; description: string; expected_level: Level }
export interface RuleInfo { name: string; title: string; weight: number; description: string }

const BASE = import.meta.env.VITE_API_URL || "/api";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      const d = body.detail;
      msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x: { msg: string }) => x.msg.replace(/^Value error, /, "")).join("; ") : msg;
    } catch { /* not JSON */ }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  submit: (address: string, max_hops: number) =>
    call<Job>("/screenings", { method: "POST", body: JSON.stringify({ address, max_hops }) }),
  job: (id: string) => call<Job>(`/screenings/${id}`),
  report: (id: string) => call<Report>(`/reports/${id}`),
  recent: () => call<ReportSummary[]>("/reports?limit=10"),
  verify: (id: string) => call<Verification>(`/reports/${id}/verify`, { method: "POST" }),
  scenarios: () => call<Scenario[]>("/demo/scenarios"),
  rules: () => call<RuleInfo[]>("/rules"),
  health: () => call<{ status: string; anchoring: string; data_source: string; queue: string }>("/health"),
};

export const short = (a: string, n = 6) => (a.length > 2 * n + 3 ? `${a.slice(0, n + 2)}…${a.slice(-n)}` : a);

export function explorerTx(chain: string, tx: string, source: string): string | null {
  if (source === "demo") return null; // demo data is synthetic: no explorer page exists
  return chain === "ethereum" ? `https://etherscan.io/tx/${tx}` : `https://mempool.space/tx/${tx}`;
}
