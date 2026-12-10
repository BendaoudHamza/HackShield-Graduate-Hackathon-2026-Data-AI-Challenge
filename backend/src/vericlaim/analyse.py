"""Step 2, image agent: analyse the photos of the claims stored in Postgres.

    uv run vericlaim-analyse                   # every claim with status 'received', oldest first
    uv run vericlaim-analyse --claim CLM-...   # one claim (any status); running it again replaces its records
"""

from __future__ import annotations

import argparse

from sqlalchemy.orm import Session

from vericlaim.agents.detector import DamageDetector, YoloDamageDetector
from vericlaim.agents.image_agent import AgentConfig, analyse_images
from vericlaim.config import get_settings
from vericlaim.db import AgentRunRow, ClaimRow, init_db, new_session
from vericlaim.evidence_store import claim_images, claims_to_analyse, earlier_photos, save_agent_result

IMAGE_AGENT = "image_agent"


def run_image_agent(session: Session, claim: ClaimRow, detector: DamageDetector, config: AgentConfig) -> AgentRunRow:
    """Analyse one claim's images and store the result. Never raises because of a photo or the model."""
    report = analyse_images(claim_images(session, claim), detector, earlier_photos(session, claim), config)
    return save_agent_result(session, claim.claim_id, IMAGE_AGENT, report.evidences, report.errors,
                             model=detector.name, hashes=report.hashes)


def main(argv: list[str] | None = None) -> int:
    """The `vericlaim-analyse` command: run the image agent and print one line per claim."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--claim", help="analyse only this claim id")
    args = parser.parse_args(argv)

    settings = get_settings()
    detector = YoloDamageDetector(settings.damage_model_path)
    config = AgentConfig.from_settings(settings)
    init_db()
    with new_session() as session:
        claims = claims_to_analyse(session, args.claim)
        if not claims:
            print(f"claim not found: {args.claim}" if args.claim else "no claim with status 'received'")
            return 1 if args.claim else 0
        print(f"{'claim_id':<18} {'status':<7} records")
        for claim in claims:
            run = run_image_agent(session, claim, detector, config)
            print(f"{claim.claim_id:<18} {run.status:<7} {run.evidence_count}")
            for error in run.errors:
                print(f"    ! {error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
