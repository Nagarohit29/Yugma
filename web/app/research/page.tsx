import { Brand } from "../brand";
export default function Research() {
  return (
    <main className="reading">
      <Brand />
      <h1>How Yugma verifies an answer</h1>
      <p>
        A question becomes an English analytics request. Yugma retrieves
        relevant columns, joins and examples. One path uses PostgreSQL, the
        other uses Pandas. Both read the same Olist snapshot.
      </p>
      <h2>What agreement means</h2>
      <p>
        Yugma checks group labels and numeric values and compares each part of a
        multi-part question. If a bounded retry cannot reconcile them, you see
        both results. The dashboard reports verified queries as a share of
        verified and unresolved queries.
      </p>
      <p>
        Agreement cannot catch a shared misunderstanding or a mistake in the
        source data. The local version uses a limited vocabulary and a shared
        query plan. Independent model generation and multilingual accuracy still
        need evaluation.
      </p>
      <h2>Data</h2>
      <p>
        The{" "}
        <a href="https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce">
          Brazilian E-Commerce Public Dataset by Olist
        </a>{" "}
        covers 2016–2018 and is available under{" "}
        <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">
          CC BY-NC-SA 4.0
        </a>
        . Revenue sums item prices in BRL before shipping and includes all
        statuses unless filtered.
      </p>
    </main>
  );
}
