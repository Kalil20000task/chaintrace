import cytoscape from "cytoscape";
import { useEffect, useRef, useState } from "react";
import type { GraphEdge, GraphNode } from "../api";
import { short } from "../api";

const COLORS: Record<string, string> = {
  mixer: "#7c3aed", sanctioned: "#dc2626", hack: "#ea580c", scam: "#ea580c", darknet: "#b91c1c",
  exchange: "#2563eb", gambling: "#a16207", other: "#64748b",
};

interface Props { nodes: GraphNode[]; edges: GraphEdge[]; unit: string; highlight: string[] }

/** Fund-flow graph: addresses are nodes, transfers are arrows (Cytoscape.js). */
export default function FlowGraph({ nodes, edges, unit, highlight }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<GraphNode | null>(null);

  useEffect(() => {
    if (!ref.current) return;
    const hl = new Set(highlight);
    const cy = cytoscape({
      container: ref.current,
      elements: [
        ...nodes.map((n) => ({
          data: { id: n.id, label: n.label || short(n.id, 4), color: n.category ? COLORS[n.category] || COLORS.other : n.in_cluster ? "#0f766e" : "#94a3b8" },
          classes: [n.is_seed ? "seed" : "", n.in_cluster ? "cluster" : "", n.category ? "labelled" : ""].join(" "),
        })),
        ...edges.map((e, i) => ({
          data: { id: `e${i}`, source: e.source, target: e.target, label: `${e.value.toLocaleString(undefined, { maximumFractionDigits: 4 })} ${unit}` },
          classes: hl.has(e.tx_hash) ? "evidence" : "",
        })),
      ],
      style: [
        { selector: "node", style: { "background-color": "data(color)", label: "data(label)", "font-size": 9, color: "#1e293b",
          "text-valign": "bottom", "text-margin-y": 4, width: 18, height: 18, "text-wrap": "ellipsis", "text-max-width": "110px" } },
        { selector: "node.labelled", style: { width: 26, height: 26, "font-weight": "bold" } },
        { selector: "node.cluster", style: { "border-width": 3, "border-color": "#14b8a6" } },
        { selector: "node.seed", style: { width: 34, height: 34, "border-width": 4, "border-color": "#0b1f3a", "background-color": "#0f766e", "font-size": 11, "font-weight": "bold" } },
        { selector: "edge", style: { width: 1.5, "line-color": "#cbd5e1", "target-arrow-color": "#cbd5e1", "target-arrow-shape": "triangle",
          "curve-style": "bezier", label: "data(label)", "font-size": 7, color: "#64748b", "text-rotation": "autorotate", "text-background-color": "#fff", "text-background-opacity": 0.8 } },
        { selector: "edge.evidence", style: { width: 3, "line-color": "#f97316", "target-arrow-color": "#f97316" } },
      ],
      layout: { name: "breadthfirst", directed: false, spacingFactor: 1.1, padding: 24,
                roots: nodes.filter((n) => n.is_seed).map((n) => n.id) } as cytoscape.LayoutOptions,
      wheelSensitivity: 0.25,
    });
    // a force-directed layout reads better for bigger graphs
    if (nodes.length > 25) cy.layout({ name: "cose", animate: false, padding: 24, nodeRepulsion: () => 9000 } as cytoscape.LayoutOptions).run();
    cy.on("tap", "node", (evt) => setSelected(nodes.find((n) => n.id === evt.target.id()) || null));
    cy.on("tap", (evt) => { if (evt.target === cy) setSelected(null); });
    return () => cy.destroy();
  }, [nodes, edges, unit, highlight]);

  return (
    <div className="graph-wrap">
      <div ref={ref} className="graph" />
      <div className="legend">
        <span><i style={{ background: "#0f766e" }} /> screened wallet / cluster</span>
        <span><i style={{ background: COLORS.mixer }} /> mixer</span>
        <span><i style={{ background: COLORS.sanctioned }} /> sanctioned</span>
        <span><i style={{ background: COLORS.hack }} /> hack / scam / darknet</span>
        <span><i style={{ background: COLORS.exchange }} /> exchange</span>
        <span><i className="line" /> evidence transaction</span>
      </div>
      {selected && (
        <div className="node-info">
          <strong>{selected.label || "Unlabelled address"}</strong>
          <code>{selected.id}</code>
          <span>{selected.category ? `Category: ${selected.category} · ` : ""}{selected.hop !== null ? `${selected.hop} hop(s) from the screened address` : ""}{selected.in_cluster ? " · part of the screened cluster" : ""}</span>
        </div>
      )}
    </div>
  );
}
