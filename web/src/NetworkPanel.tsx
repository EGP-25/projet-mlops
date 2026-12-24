import type { AlertNetwork, GraphTransfer } from "./api";

function shortId(accountId: string): string {
  return accountId.length > 8 ? `…${accountId.slice(-6)}` : accountId;
}

function txLine(item: GraphTransfer): string {
  const parties =
    item.src_account && item.dst_account ? ` · ${shortId(item.src_account)} → ${shortId(item.dst_account)}` : "";
  return `tx ${item.tx_id} · ${item.ts}${parties} · ${item.amount_paid.toFixed(2)}`;
}

export function NetworkPanel({ network }: { network: AlertNetwork }) {
  const score = network.network_score_experimental;
  const focus = [network.graph.src_account, network.graph.dst_account];
  const focusFlows = network.flows.filter((item) => focus.includes(item.account_id));
  return (
    <div className="network-stack">
      <section className="explain-block">
        <h3>Indicateur réseau expérimental</h3>
        <p>
          <strong>
            {score.value} / {score.max_value}
          </strong>{" "}
          · {score.name}
        </p>
        <p className="muted">{score.method}</p>
        <p className="muted">
          Distinct de risk_score et de raw_score. Il ne modifie pas le classement officiel.
        </p>
        <ul className="network-criteria">
          {score.criteria.map((item) => (
            <li key={item.criterion}>
              <strong>
                {item.points} / {item.max_points}
              </strong>{" "}
              · {item.label}
            </li>
          ))}
        </ul>
      </section>

      <section className="explain-block">
        <h3>Cycles observés</h3>
        {network.cycles.length === 0 ? (
          <p className="muted">Aucun cycle temporel court n'inclut l'émetteur ou le bénéficiaire dans cette fenêtre.</p>
        ) : (
          <ul>
            {network.cycles.map((cycle) => (
              <li key={cycle.accounts.join(">")}>
                {cycle.accounts.map(shortId).join(" → ")} · {cycle.started_at} → {cycle.ended_at} · durée{" "}
                {cycle.duration_seconds.toFixed(0)} s · montant initial {cycle.amount_initial.toFixed(2)} · montant
                retourné {cycle.amount_returned.toFixed(2)}
                <ul>
                  {cycle.transactions.map((item) => (
                    <li key={`${cycle.accounts.join("-")}-${item.tx_id}`}>{txLine(item)}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="explain-block">
        <h3>Communautés locales</h3>
        <p className="muted">Calculées uniquement sur le voisinage plafonné de cette alerte.</p>
        {network.communities.length === 0 ? (
          <p className="muted">Aucune communauté locale.</p>
        ) : (
          <ul>
            {network.communities.map((item) => (
              <li key={item.community_id}>
                Communauté {item.community_id} · {item.size} comptes · {item.n_transactions_internal_edges} lien(s)
                interne(s) · volume {item.volume.toFixed(2)} · centraux {item.central_accounts.map(shortId).join(", ")}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="explain-block">
        <h3>Centralités locales</h3>
        <p className="muted">Ces valeurs décrivent la place dans le voisinage affiché, pas le réseau global.</p>
        <ul>
          {focus.map((account) => (
            <li key={account}>
              {account} · degré {(network.centrality.degree[account] ?? 0).toFixed(3)} · betweenness{" "}
              {(network.centrality.betweenness[account] ?? 0).toFixed(3)} · PageRank{" "}
              {(network.centrality.pagerank[account] ?? 0).toFixed(3)}
            </li>
          ))}
        </ul>
      </section>

      <section className="explain-block">
        <h3>Flux dans la fenêtre</h3>
        <ul>
          {focusFlows.map((item) => (
            <li key={item.account_id}>
              {item.account_id} · reçu {item.in_amount.toFixed(2)} · envoyé {item.out_amount.toFixed(2)} ·{" "}
              {item.n_in} entrée(s) · {item.n_out} sortie(s)
              {item.median_redistribution_seconds != null
                ? ` · délai médian ${item.median_redistribution_seconds.toFixed(0)} s`
                : ""}
            </li>
          ))}
        </ul>
      </section>

      <section className="explain-block">
        <h3>Structures observées</h3>
        <p className="muted">Une structure inhabituelle n'est pas une preuve de blanchiment.</p>
        {network.patterns.length === 0 ? (
          <p className="muted">Aucune structure documentée dans cette fenêtre.</p>
        ) : (
          <ul>
            {network.patterns.map((item, index) => (
              <li key={`${item.pattern}-${index}`}>
                {item.pattern} · {item.accounts.map(shortId).join(" → ")}
                <ul>
                  {item.transactions.map((tx) => (
                    <li key={`${item.pattern}-${index}-${tx.tx_id}`}>{txLine(tx)}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </section>
      <p className="muted">{network.disclaimer}</p>
      <p className="muted">
        Borne {network.temporal_bound.start} → {network.temporal_bound.end} · {network.n_local_transactions} virement(s)
        locaux · {network.cached ? "résultat en cache" : `calcul ${network.compute_ms.toFixed(0)} ms`}
      </p>
    </div>
  );
}
