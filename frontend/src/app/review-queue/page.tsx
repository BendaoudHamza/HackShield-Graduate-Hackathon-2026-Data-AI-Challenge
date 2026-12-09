import Link from "next/link";
import {
  ArrowUpRight,
  CircleCheck,
  ClipboardList,
  FileSearch,
  Search,
} from "lucide-react";
import { getReviewQueue, listClaims, dataMode, isMockClaim } from "@/lib/api";

export default async function ReviewQueue() {
  const [claims, result] = await Promise.all([listClaims(), getReviewQueue()]);
  const queue = result.ok ? result.data : [],
    live = dataMode() === "live";
  return (
    <div className="cs-stack">
      <section className="staff-heading">
        <div className="staff-kicker">Investigation</div>
        <h1>Review queue</h1>
        <p>
          Open a claim to inspect its evidence, recommendation and decision
          history.
        </p>
      </section>
      <div className="staff-columns">
        <section className="staff-panel">
          <div className="staff-title">
            <ClipboardList size={20} />
            <h2>Awaiting review</h2>
            {result.ok && <span>{queue.length}</span>}
          </div>
          {!result.ok ? (
            <p role="alert" className="cs-error">
              The review queue could not be loaded. Refresh to retry.
            </p>
          ) : !queue.length ? (
            <div className="staff-clear">
              <CircleCheck />
              <strong>Queue clear</strong>
              <p>No open reviews in your assignment.</p>
            </div>
          ) : (
            <ul>
              {queue.map((item) => (
                <li className="staff-case" key={item.claim_id}>
                  <div>
                    <div className="staff-casehead">
                      <span className={"staff-priority " + item.priority}>
                        {item.priority} priority
                      </span>
                      <small>Version {item.version}</small>
                    </div>
                    <strong>
                      {live || isMockClaim(item.claim_id) ? (
                        <Link
                          href={
                            "/claims/" +
                            encodeURIComponent(item.claim_id) +
                            "?tab=decision"
                          }
                        >
                          {item.claim_id} <ArrowUpRight size={16} />
                        </Link>
                      ) : (
                        item.claim_id
                      )}
                    </strong>
                    <p>{item.reason}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="staff-panel">
          <div className="staff-title">
            <FileSearch size={20} />
            <h2>Find a claim</h2>
          </div>
          <form action="/claims" className="staff-search">
            <label htmlFor="find-claim">Claim reference</label>
            <div>
              <input
                id="find-claim"
                name="id"
                required
                placeholder="Enter claim ID"
                pattern="[A-Za-z0-9_\-]{1,128}"
              />
              <button aria-label="Open claim">
                <Search size={18} />
              </button>
            </div>
          </form>
        </section>
      </div>
      <section className="staff-panel">
        <div className="staff-title">
          <h2>Claim register</h2>
          <span>{claims.length}</span>
        </div>
        {claims.length ? (
          <ul>
            {claims.map((c) => (
              <li key={c.claim_id}>
                <Link
                  className="staff-register"
                  href={"/claims/" + encodeURIComponent(c.claim_id)}
                >
                  <span>
                    <strong>{c.claim_id}</strong>
                    {c.label !== c.claim_id && <small>{c.label}</small>}
                  </span>
                  <ArrowUpRight size={17} />
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="cs-empty">There are no claims to display.</p>
        )}
      </section>
    </div>
  );
}
