import { Brand } from "../brand";
export default function Policy() {
  return (
    <main className="reading">
      <Brand />
      <h1>Research preview</h1>
      <h2 id="terms">Terms</h2>
      <p>
        Use this preview for noncommercial research on Olist. Check the
        calculations and source data before relying on an answer. Keep personal
        or confidential information out of your queries.
      </p>
      <h2 id="privacy">Privacy</h2>
      <p>
        Email signup and password reset links expire after 15 minutes. The
        service stores a hash of each link token. Your email provider handles
        the message that contains the link.
      </p>
      <p>
        The service stores your account details, preferences, questions, results
        and flags in MySQL. It uses a session cookie. A query can refer back to
        the last verified question in its current conversation. Approved query
        patterns may be reused in your account. Deleting a chat removes its
        saved turns. Deleting your account removes your profile, sessions, chat
        history and saved patterns from the active database. Earlier backup
        copies may still exist.
      </p>
      <p>
        When the optional frontier service is enabled, questions and analytics
        context are sent to Anthropic. Optional LangSmith traces contain
        operational metrics. Local mode works without either service. Flagging
        saves a marker for your review.
      </p>
    </main>
  );
}
