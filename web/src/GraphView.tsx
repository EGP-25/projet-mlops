import { useMemo, useState } from "react";
import type { AlertGraph, AlertNetwork, GraphEdge } from "./api";

function shortId(accountId: string): string {
  return accountId.length > 8 ? `…${accountId.slice(-6)}` : accountId;
}

function placePeers(peers: AlertGraph["nodes"], width: number, height: number): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  const top = peers.filter((_, index) => index % 2 === 0);
  const bottom = peers.filter((_, index) => index % 2 === 1);
  const spread = (row: AlertGraph["nodes"], y: number) => {
    row.forEach((node, index) => {
      const x = row.length === 1 ? width / 2 : 90 + (index * (width - 180)) / Math.max(row.length - 1, 1);
      positions.set(node.account_id, { x, y });
    });
  };
  spread(top, 58);
  spread(bottom, height - 58);
  return positions;
}

function edgeWidth(amount: number, maxAmount: number, alertEdge: boolean): number {
  const scaled = 1.2 + (Math.min(amount, maxAmount) / Math.max(maxAmount, 1)) * 5;
  return alertEdge ? Math.max(scaled, 2.6) : scaled;
}

export function GraphView({
  graph,
  network,
}: {
  graph: AlertGraph;
  network?: AlertNetwork | null;
}) {
  const width = 640;
  const height = 300;
  const [selectedNode, setSelectedNode] = useState<string | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const positions = new Map<string, { x: number; y: number }>();
  const peers = graph.nodes.filter((node) => node.role === "peer");
  const peerPositions = placePeers(peers, width, height);
  graph.nodes.forEach((node) => {
    if (node.role === "src" && node.account_id === graph.src_account && graph.src_account === graph.dst_account) {
      positions.set(node.account_id, { x: width / 2, y: height / 2 });
      return;
    }
    if (node.role === "src") {
      positions.set(node.account_id, { x: 56, y: height / 2 });
      return;
    }
    if (node.role === "dst") {
      positions.set(node.account_id, { x: width - 56, y: height / 2 });
      return;
    }
    const point = peerPositions.get(node.account_id);
    if (point) positions.set(node.account_id, point);
  });
  const showPeerLabels = graph.nodes.length <= 8;
  const maxAmount = Math.max(1, ...graph.edges.map((edge) => edge.amount_paid));
  const selectedEdgeItem = graph.edges.find((edge) => `${edge.src_account}-${edge.dst_account}` === selectedEdge) ?? null;
  const selectedFlow = network?.flows.find((item) => item.account_id === selectedNode) ?? null;
  const selectedPatterns = network?.patterns.filter((item) => selectedNode && item.accounts.includes(selectedNode)) ?? [];
  const community = network?.communities.find((item) => selectedNode && item.accounts.includes(selectedNode));

  const nodeDetail = useMemo(() => {
    if (!selectedNode) return null;
    return {
      degree: network?.centrality.degree[selectedNode],
      betweenness: network?.centrality.betweenness[selectedNode],
      pagerank: network?.centrality.pagerank[selectedNode],
    };
  }, [network, selectedNode]);

  const selectEdge = (edge: GraphEdge) => {
    setSelectedEdge(`${edge.src_account}-${edge.dst_account}`);
    setSelectedNode(null);
  };

  return (
    <div className="graph-block">
      <svg className="graph" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Voisinage des comptes autour de l'alerte">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
          </marker>
        </defs>
        {graph.edges.map((edge) => {
          const from = positions.get(edge.src_account);
          const to = positions.get(edge.dst_account);
          if (!from || !to) return null;
          const key = `${edge.src_account}-${edge.dst_account}`;
          return (
            <line
              key={key}
              x1={from.x}
              y1={from.y}
              x2={to.x}
              y2={to.y}
              className={`${edge.alert_edge ? "graph-edge alert" : "graph-edge"}${selectedEdge === key ? " selected" : ""}`}
              markerEnd="url(#arrow)"
              style={{ strokeWidth: edgeWidth(edge.amount_paid, maxAmount, edge.alert_edge) }}
              onClick={() => selectEdge(edge)}
            />
          );
        })}
        {graph.nodes.map((node) => {
          const point = positions.get(node.account_id);
          if (!point) return null;
          const labeled = node.role !== "peer" || showPeerLabels;
          const selected = selectedNode === node.account_id;
          return (
            <g
              key={node.account_id}
              transform={`translate(${point.x} ${point.y})`}
              className="graph-hit"
              onClick={() => {
                setSelectedNode(node.account_id);
                setSelectedEdge(null);
              }}
            >
              <title>{node.account_id}</title>
              <circle
                className={`graph-node ${node.role}${node.in_cycle ? " cycle" : ""}${selected ? " selected" : ""}`}
                r={node.role === "peer" ? 12 : 18}
              />
              {labeled ? (
                <text y={node.role === "peer" && point.y < height / 2 ? -18 : 28} textAnchor="middle">
                  {shortId(node.account_id)}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
      <p className="muted">
        Fenêtre {graph.lookback} jusqu'au virement. {graph.nodes.length} comptes, {graph.edges.length} liens
        {graph.truncated ? ", voisinage tronqué" : ""}. Cliquez un compte ou un lien pour le détail. L'épaisseur suit le
        montant agrégé.
      </p>
      {selectedNode ? (
        <div className="graph-detail">
          <strong>Compte {selectedNode}</strong>
          {selectedFlow ? (
            <p>
              Reçu {selectedFlow.in_amount.toFixed(2)} · envoyé {selectedFlow.out_amount.toFixed(2)} · écart{" "}
              {selectedFlow.in_minus_out.toFixed(2)} · {selectedFlow.n_sources} source(s) · {selectedFlow.n_destinations}{" "}
              destination(s)
            </p>
          ) : null}
          {nodeDetail?.degree != null ? (
            <p>
              Centralité locale · degré {nodeDetail.degree.toFixed(3)} · betweenness {nodeDetail.betweenness?.toFixed(3)} ·
              PageRank {nodeDetail.pagerank?.toFixed(3)}
            </p>
          ) : null}
          {community ? (
            <p>
              Communauté locale #{community.community_id} · {community.size} comptes · volume interne{" "}
              {community.volume.toFixed(2)}
            </p>
          ) : null}
          {selectedPatterns.length ? (
            <ul>
              {selectedPatterns.map((item) => (
                <li key={`${item.pattern}-${item.accounts.join("-")}`}>
                  Structure observée : {item.pattern} · {item.transactions.length} transaction(s)
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Aucune structure locale n'est rattachée à ce compte dans cette fenêtre.</p>
          )}
        </div>
      ) : null}
      {selectedEdgeItem ? (
        <div className="graph-detail">
          <strong>
            {selectedEdgeItem.src_account} → {selectedEdgeItem.dst_account}
          </strong>
          <p>
            {selectedEdgeItem.n_transfers} virement(s) · montant {selectedEdgeItem.amount_paid.toFixed(2)}
            {selectedEdgeItem.first_ts ? ` · du ${selectedEdgeItem.first_ts} au ${selectedEdgeItem.last_ts}` : ""}
            {selectedEdgeItem.alert_edge ? " · virement signalé" : ""}
            {selectedEdgeItem.self_transfer ? " · self-transfer, ignoré dans les cycles" : ""}
          </p>
          <ul>
            {(selectedEdgeItem.transfers ?? selectedEdgeItem.tx_ids.map((txId) => ({ tx_id: txId, ts: "", amount_paid: 0 }))).map(
              (item) => (
                <li key={item.tx_id}>
                  tx {item.tx_id}
                  {item.ts ? ` · ${item.ts}` : ""}
                  {item.amount_paid ? ` · ${item.amount_paid.toFixed(2)}` : ""}
                </li>
              ),
            )}
          </ul>
        </div>
      ) : null}
      <ul className="graph-edges">
        {graph.edges.map((edge) => (
          <li key={`${edge.src_account}-${edge.dst_account}-list`}>
            <button className="linkish" type="button" onClick={() => selectEdge(edge)}>
              {shortId(edge.src_account)} → {shortId(edge.dst_account)} · {edge.n_transfers}{" "}
              {edge.n_transfers > 1 ? "virements" : "virement"} · {edge.amount_paid.toFixed(2)}
              {edge.alert_edge ? " · virement signalé" : ""}
            </button>
          </li>
        ))}
      </ul>
      {graph.cycles.length === 0 ? (
        <p className="muted">Aucun cycle temporel court n'inclut l'émetteur ou le bénéficiaire dans cette fenêtre.</p>
      ) : (
        <ul>
          {graph.cycles.map((cycle) => (
            <li key={cycle.join(">")}>{cycle.map(shortId).join(" → ")}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
