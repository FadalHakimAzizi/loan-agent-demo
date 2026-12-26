"""The example applications of the public demo (spec 007, FR-014).

They go through the same functions as every other application, so they obey the same rules. One of
them waits for the real AI. The others were prepared without it and say so: their recommendation is
the system's referral with the reason `demo_example`, never an invented answer of the AI.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.agent.runs import refer_to_human
from app.applications import append_evaluation, submit_application
from app.db.models import Application
from app.domain.rules import ApplicationInput, CreditInfo
from app.officer_actions import OfficerDecision, decide_application, disburse_application


@dataclass(frozen=True)
class Example:
    full_name: str
    nik: str
    purpose: str
    # What the synthetic bureau holds for this person. None: the AI review will look it up.
    credit: CreditInfo | None = None
    decision: OfficerDecision | None = None
    officer: str = "officer-a"
    note: str = ""
    disburse: bool = False


def _bureau(score: int, installments: int, *, days_overdue: int = 0) -> CreditInfo:
    return CreditInfo(
        credit_score=score,
        current_days_overdue=days_overdue,
        existing_monthly_installments=Decimal(installments),
        source="bureau",
    )


# From oldest to newest, so the one that the AI reviews is at the top of the console.
EXAMPLES = (
    Example(
        "Contoh Batas Skor Tepat",
        "0000000000000028",
        "Membeli sepeda motor bekas",
        credit=_bureau(600, 0),
        decision="approve",
        note="Contoh: skor kredit tepat di batas dan cicilan masih ringan.",
        disburse=True,
    ),
    Example(
        "Contoh Cicilan Tinggi Satu",
        "0000000000000023",
        "Membeli mesin jahit",
        credit=_bureau(710, 4_000_000),
        decision="reject",
        officer="officer-b",
        note="Contoh: cicilan yang sudah berjalan terlalu besar dibanding penghasilan.",
    ),
    Example(
        "Contoh Riwayat Kuat Dua",
        "0000000000000007",
        "Memperluas kios sembako",
        credit=_bureau(785, 400_000),
        decision="approve",
        note="Contoh: siap dicairkan oleh Officer Demo B.",
    ),
    Example(
        "Contoh Tunggakan Berjalan",
        "0000000000000004",
        "Membayar biaya sekolah anak",
        credit=_bureau(610, 500_000, days_overdue=45),
    ),
    Example("Contoh Riwayat Kuat", "0000000000000001", "Menambah stok warung kelontong"),
)


def create_examples(session: Session, now: datetime) -> None:
    for number, example in enumerate(EXAMPLES):
        # A little later each time, so their order in the console is always the same.
        _create(session, example, now + timedelta(milliseconds=number))


def _create(session: Session, example: Example, now: datetime) -> None:
    data = ApplicationInput(
        full_name=example.full_name,
        nik=example.nik,
        birth_date=date(1994, 5, 14),
        monthly_income=Decimal(10_000_000),
        requested_amount=Decimal(20_000_000),
        tenor_months=12,
        purpose=example.purpose,
    )
    application, _ = submit_application(session, data, now)
    if example.credit is None:
        return
    _prepare_without_ai(session, application, example.credit, now)
    if example.decision is None:
        return
    # The note makes an approval possible under every policy (feature 004).
    decide_application(
        session,
        application.id,
        action=example.decision,
        officer_id=example.officer,
        note=example.note,
        now=now,
    )
    if example.disburse:
        disburse_application(
            session,
            application.id,
            officer_id="officer-b",
            idempotency_key=f"contoh-{application.id}",
            now=now,
        )


def _prepare_without_ai(
    session: Session, application: Application, credit: CreditInfo, now: datetime
) -> None:
    append_evaluation(session, application, credit, identity_result="match")
    refer_to_human(session, application, None, "demo_example", now)
    session.commit()
