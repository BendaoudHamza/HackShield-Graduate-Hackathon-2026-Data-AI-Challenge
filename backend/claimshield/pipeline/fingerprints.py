"""PostgreSQL implementation of the vision producer's FingerprintIndex protocol."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from extractors.vision import DUPLICATE_MAX_DISTANCE, Fingerprint, Match, hamming
from ..db import ImageFingerprint


class Fingerprints:
    def __init__(self, db):
        self.db = db

    def find(self, fp):
        stmt = select(ImageFingerprint).where(ImageFingerprint.asset_id != fp.asset_id)
        if fp.dhash is None:
            stmt = stmt.where(ImageFingerprint.sha256 == fp.sha256)
        matches = []
        for row in self.db.scalars(stmt):
            other = Fingerprint(row.claim_id, row.asset_id, row.sha256, row.dhash)
            distance = (
                0
                if fp.sha256 == other.sha256
                else (
                    hamming(fp.dhash, other.dhash) if fp.dhash and other.dhash else 65
                )
            )
            if distance <= DUPLICATE_MAX_DISTANCE:
                matches.append(Match(other, distance))
        return sorted(
            matches,
            key=lambda m: (
                m.distance,
                m.fingerprint.sha256 != fp.sha256,
                m.fingerprint.asset_id,
            ),
        )

    def add(self, fp):
        self.db.execute(
            insert(ImageFingerprint)
            .values(
                asset_id=fp.asset_id,
                claim_id=fp.claim_id,
                sha256=fp.sha256,
                dhash=fp.dhash,
            )
            .on_conflict_do_nothing()
        )
