"""Local SQLite claim lifecycle tracker & overdue escalation state machine."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import List, Optional

from .claims import build_escalation_letter
from .models import ClaimPacket, ClaimTrackingRecord, EligibilityAssessment, EscalationLetter

VALID_STATUSES = {"draft", "sent", "follow_up", "escalated", "resolved", "rejected"}


class ClaimTracker:
    """Persists claim statuses locally in SQLite and flags overdue cases for escalation."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS claims (
                    voucher_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    rule_code TEXT NOT NULL,
                    estimated_recovery REAL NOT NULL,
                    currency TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_date TEXT NOT NULL,
                    last_updated TEXT NOT NULL,
                    sent_date TEXT,
                    notes TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.commit()

    def upsert_from_packet(
        self,
        packet: ClaimPacket,
        assessment: EligibilityAssessment,
        *,
        today: Optional[date] = None,
    ) -> ClaimTrackingRecord:
        now_iso = (today or date.today()).isoformat()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM claims WHERE voucher_id = ?", (packet.voucher_id,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO claims (
                        voucher_id, provider, rule_code, estimated_recovery, currency,
                        status, created_date, last_updated, sent_date, notes
                    ) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, NULL, '')
                    """,
                    (
                        packet.voucher_id,
                        packet.provider,
                        assessment.rule_code,
                        packet.estimated_recovery,
                        packet.currency,
                        now_iso,
                        now_iso,
                    ),
                )
                conn.commit()
        return self.get_claim(packet.voucher_id)  # type: ignore[return-value]

    def update_status(
        self,
        voucher_id: str,
        status: str,
        *,
        today: Optional[date] = None,
        notes: Optional[str] = None,
        human_approved: bool = False,
    ) -> ClaimTrackingRecord:
        norm = str(status or "").strip().lower()
        if norm not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Valid: {sorted(VALID_STATUSES)}")
        if norm in ("sent", "escalated") and not human_approved:
            raise PermissionError(f"Marking a claim '{norm}' requires explicit human approval (human_approved=True).")
        now_iso = (today or date.today()).isoformat()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM claims WHERE voucher_id = ?", (voucher_id,)).fetchone()
            if row is None:
                raise KeyError(f"Claim not found in tracker: {voucher_id}")
            sent_date = row["sent_date"]
            if norm == "sent" and not sent_date:
                sent_date = now_iso
            new_notes = notes if notes is not None else row["notes"]
            conn.execute(
                """
                UPDATE claims
                SET status = ?, last_updated = ?, sent_date = ?, notes = ?
                WHERE voucher_id = ?
                """,
                (norm, now_iso, sent_date, new_notes, voucher_id),
            )
            conn.commit()
        return self.get_claim(voucher_id)  # type: ignore[return-value]

    def get_claim(self, voucher_id: str) -> Optional[ClaimTrackingRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM claims WHERE voucher_id = ?", (voucher_id,)).fetchone()
        if row is None:
            return None
        return ClaimTrackingRecord(
            voucher_id=row["voucher_id"],
            provider=row["provider"],
            rule_code=row["rule_code"],
            estimated_recovery=float(row["estimated_recovery"]),
            currency=row["currency"],
            status=row["status"],
            created_date=row["created_date"],
            last_updated=row["last_updated"],
            sent_date=row["sent_date"],
            notes=row["notes"],
        )

    def list_claims(self, status: Optional[str] = None) -> List[ClaimTrackingRecord]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM claims WHERE status = ? ORDER BY last_updated DESC",
                    (status.lower(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM claims ORDER BY last_updated DESC").fetchall()
        return [
            ClaimTrackingRecord(
                voucher_id=r["voucher_id"],
                provider=r["provider"],
                rule_code=r["rule_code"],
                estimated_recovery=float(r["estimated_recovery"]),
                currency=r["currency"],
                status=r["status"],
                created_date=r["created_date"],
                last_updated=r["last_updated"],
                sent_date=r["sent_date"],
                notes=r["notes"],
            )
            for r in rows
        ]

    def find_escalation_candidates(
        self,
        *,
        as_of: Optional[date] = None,
        overdue_days: int = 14,
    ) -> List[ClaimTrackingRecord]:
        """Return claims that were rejected or sent more than `overdue_days` ago without resolution."""
        ref = as_of or date.today()
        candidates: List[ClaimTrackingRecord] = []
        for rec in self.list_claims():
            if rec.status == "rejected":
                candidates.append(rec)
            elif rec.status in ("sent", "follow_up") and rec.sent_date:
                elapsed = (ref - date.fromisoformat(rec.sent_date)).days
                if elapsed >= overdue_days:
                    candidates.append(rec)
        return candidates

    def generate_escalations(
        self,
        *,
        as_of: Optional[date] = None,
        overdue_days: int = 14,
        language: str = "auto",
    ) -> List[EscalationLetter]:
        ref = as_of or date.today()
        letters: List[EscalationLetter] = []
        for rec in self.find_escalation_candidates(as_of=ref, overdue_days=overdue_days):
            if rec.status == "rejected":
                reason = f"Claim was rejected by provider. Notes: {rec.notes or 'Disputed rejection'}"
            else:
                elapsed = (ref - date.fromisoformat(rec.sent_date or rec.created_date)).days
                reason = f"No substantive resolution received after {elapsed} days since submission ({rec.sent_date})."
            letters.append(build_escalation_letter(rec, reason=reason, language=language))
        return letters
