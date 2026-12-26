"""Spec 006, user stories 2 and 3: decide and disburse from the detail page."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Disbursement
from app.db.repository import load_application
from app.db.session import get_session
from app.domain.rules import CreditInfo
from app.main import app
from app.web import display
from tests.api import helpers
from tests.web.conftest import HTMX, Browser, hidden, message, visible_text

OVERDUE = CreditInfo(
    credit_score=720, current_days_overdue=45, existing_monthly_installments=0, source="test"
)
WARNING = "Menyetujui berarti membuat pengecualian kebijakan, dan catatan wajib diisi."


def buttons(page) -> set[str]:
    names = {"approve": 'value="approve"', "reject": 'value="reject"', "disburse": "Cairkan Rp"}
    return {name for name, mark in names.items() if mark in page.text}


@pytest.mark.parametrize(
    ("status", "offered"),
    [
        ("submitted", set()),
        ("in_review", set()),
        ("pending_approval", {"approve", "reject"}),
        ("approved", {"disburse"}),
        ("rejected", set()),
        ("disbursed", set()),
    ],
)
def test_only_the_allowed_actions_are_offered(
    visitor: Browser, db_session: Session, status: str, offered: set[str]
):
    application_id = helpers.in_status(db_session, status)
    visitor.sign_in("officer-b")
    assert buttons(visitor.open(application_id)) == offered


def test_approve(officer: Browser, db_session: Session):
    application_id = helpers.pending(db_session)
    page = officer.open(application_id)
    assert WARNING not in visible_text(page)
    assert "Catatan (opsional)" in visible_text(page)
    response = officer.press(page, application_id, "keputusan", decision="approve", note="")
    assert response.status_code == 200
    assert message(response) == (
        "success",
        "Pengajuan disetujui. Petugas lain sekarang dapat mencairkan pinjamannya.",
    )
    assert '<span class="chip approved">Disetujui</span>' in response.text
    assert helpers.snapshot(db_session, application_id)["decision"] == (
        "approved",
        "officer-a",
        None,
    )


def test_reject_with_a_note(officer: Browser, db_session: Session):
    application_id = helpers.pending(db_session)
    page = officer.open(application_id)
    response = officer.press(
        page, application_id, "keputusan", decision="reject", note="Baris satu\r\nBaris dua"
    )
    assert message(response) == ("success", "Pengajuan ditolak.")
    assert "Catatan Baris satu Baris dua" in visible_text(response)
    assert helpers.snapshot(db_session, application_id)["decision"] == (
        "rejected",
        "officer-a",
        "Baris satu\nBaris dua",
    )


def test_approving_a_policy_exception_needs_a_note(officer: Browser, db_session: Session):
    application_id = helpers.pending(db_session, credit=OVERDUE)
    before = helpers.snapshot(db_session, application_id)
    page = officer.open(application_id)
    assert WARNING in visible_text(page)
    assert "Catatan (wajib untuk menyetujui)" in visible_text(page)

    refused = officer.press(page, application_id, "keputusan", decision="approve", note="  ")
    assert refused.status_code == 422
    kind, text = message(refused)
    assert kind == "error" and "catatan wajib diisi" in text
    assert buttons(refused) == {"approve", "reject"}
    assert helpers.snapshot(db_session, application_id) == before

    done = officer.press(
        refused, application_id, "keputusan", decision="approve", note="Ada jaminan"
    )
    assert message(done)[0] == "success"
    assert "Pengecualian kebijakan Ya Catatan Ada jaminan" in visible_text(done)


@pytest.mark.parametrize("identity", ["mismatch", "not_confirmed", None])
def test_the_warning_also_covers_the_identity(
    officer: Browser, db_session: Session, identity: str | None
):
    application_id = helpers.pending(db_session, identity=identity)
    assert WARNING in visible_text(officer.open(application_id))


def test_a_decision_from_an_old_page(officer: Browser, db_session: Session):
    application_id = helpers.pending(db_session)
    old_page = officer.open(application_id)
    helpers.move_as_officer(db_session, application_id, "reject", "officer-b")
    response = officer.press(old_page, application_id, "keputusan", decision="approve", note="")
    assert response.status_code == 409
    assert message(response) == (
        "error",
        "Tindakan ini tidak dilakukan karena status pengajuan sekarang “Ditolak”.",
    )
    assert '<span class="chip rejected">Ditolak</span>' in response.text
    assert buttons(response) == set()


@pytest.mark.parametrize(("length", "status"), [(500, 200), (501, 422)])
def test_the_limit_of_a_note_counts_a_line_break_once(
    officer: Browser, db_session: Session, length: int, status: int
):
    application_id = helpers.pending(db_session)
    note = "a\r\n" * 10 + "b" * (length - 20)
    response = officer.press(
        officer.open(application_id), application_id, "keputusan", decision="reject", note=note
    )
    assert response.status_code == status
    if status == 422:
        assert message(response) == (
            "error",
            "Keputusan tidak disimpan. Catatan paling banyak 500 karakter.",
        )
        assert helpers.snapshot(db_session, application_id)["status"] == "pending_approval"


def test_a_decision_that_is_not_one_of_the_buttons(officer: Browser, db_session: Session):
    application_id = helpers.pending(db_session)
    page = officer.open(application_id)
    response = officer.press(page, application_id, "keputusan", decision="disbursed")
    assert response.status_code == 422
    assert "Permintaan tidak dapat dibaca" in visible_text(response)
    assert helpers.snapshot(db_session, application_id)["status"] == "pending_approval"


def test_disburse(visitor: Browser, db_session: Session):
    application_id = helpers.approved(db_session, "officer-a")
    visitor.sign_in("officer-b")
    response = visitor.press(visitor.open(application_id), application_id, "pencairan")
    reference = helpers.snapshot(db_session, application_id)["disbursement"]
    assert response.status_code == 200
    assert message(response) == ("success", f"Pinjaman dicairkan dengan referensi {reference}.")
    assert '<span class="chip disbursed">Dicairkan</span>' in response.text


def test_the_approver_sees_why_they_cannot_disburse(officer: Browser, db_session: Session):
    application_id = helpers.approved(db_session, "officer-a")
    page = officer.open(application_id)
    assert buttons(page) == set()
    assert "jadi petugas lain yang harus mencairkannya" in visible_text(page)
    # Also when the request is sent without the button.
    response = officer.press(page, application_id, "pencairan", idempotency_key="kunci")
    assert response.status_code == 403
    assert "Petugas yang menyetujui tidak boleh mencairkannya" in message(response)[1]
    assert helpers.snapshot(db_session, application_id)["status"] == "approved"


def test_a_repeated_press_shows_the_same_success(visitor: Browser, db_session: Session):
    application_id = helpers.approved(db_session, "officer-a")
    visitor.sign_in("officer-b")
    page = visitor.open(application_id)
    first = visitor.press(page, application_id, "pencairan")
    second = visitor.press(page, application_id, "pencairan")
    assert (first.status_code, second.status_code) == (200, 200)
    assert message(first) == message(second)


def test_each_opened_page_has_its_own_key(visitor: Browser, db_session: Session):
    application_id = helpers.approved(db_session, "officer-a")
    visitor.sign_in("officer-b")
    first, second = visitor.open(application_id), visitor.open(application_id)
    assert hidden(first, "idempotency_key") != hidden(second, "idempotency_key")
    visitor.press(first, application_id, "pencairan")
    late = visitor.press(second, application_id, "pencairan")
    assert late.status_code == 409
    assert message(late) == (
        "error",
        "Pinjaman ini sudah dicairkan sebelumnya. Tidak ada pencairan kedua.",
    )


def test_a_key_of_another_application(visitor: Browser, db_session: Session):
    paid, other = helpers.approved(db_session), helpers.approved(db_session)
    visitor.sign_in("officer-b")
    page = visitor.open(paid)
    visitor.press(page, paid, "pencairan")
    response = visitor.press(
        page, other, "pencairan", idempotency_key=hidden(page, "idempotency_key")
    )
    assert response.status_code == 409
    assert message(response)[0] == "error"
    assert helpers.snapshot(db_session, other)["status"] == "approved"


def test_a_press_during_another_request_keeps_the_key(
    visitor: Browser, db_session: Session, db_engine: Engine
):
    application_id = helpers.approved(db_session, "officer-a")
    visitor.sign_in("officer-b")
    page = visitor.open(application_id)
    db_session.rollback()
    with sessionmaker(db_engine)() as other_request:
        load_application(other_request, application_id, for_update=True)
        refused = visitor.press(page, application_id, "pencairan")
    assert refused.status_code == 409
    assert "masih diproses" in message(refused)[1]
    assert hidden(refused, "idempotency_key") == hidden(page, "idempotency_key")
    assert message(visitor.press(refused, application_id, "pencairan"))[0] == "success"


@pytest.mark.parametrize("key", ["", "k" * 101])
def test_a_key_that_is_missing_or_too_long(visitor: Browser, db_session: Session, key: str):
    application_id = helpers.approved(db_session, "officer-a")
    visitor.sign_in("officer-b")
    page = visitor.open(application_id)
    response = visitor.press(page, application_id, "pencairan", idempotency_key=key)
    assert response.status_code == 422
    assert helpers.snapshot(db_session, application_id)["status"] == "approved"


def test_ten_quick_presses_create_one_disbursement(
    visitor: Browser, db_session: Session, db_engine: Engine
):
    application_id = helpers.approved(db_session, "officer-a")
    visitor.sign_in("officer-b")
    page = visitor.open(application_id)
    data = {name: hidden(page, name) for name in ("token", "idempotency_key")}
    db_session.rollback()

    new_session = sessionmaker(db_engine, expire_on_commit=False)

    def own_session():
        with new_session() as session:
            yield session

    app.dependency_overrides[get_session] = own_session

    def press(_: int) -> tuple[int, str]:
        client = TestClient(app, cookies=visitor.client.cookies)
        response = client.post(
            f"/konsol/pengajuan/{application_id}/pencairan", data=data, headers=HTMX
        )
        return response.status_code, message(response)[0]

    with ThreadPoolExecutor(10) as pool:
        answers = Counter(pool.map(press, range(10)))
    assert sum(answers.values()) == 10
    assert answers[(200, "success")] >= 1
    assert set(answers) <= {(200, "success"), (409, "error")}
    count = db_session.scalar(
        select(func.count())
        .select_from(Disbursement)
        .where(Disbursement.application_id == application_id)
    )
    assert count == 1


def test_a_lost_answer_has_a_message_for_every_form(officer: Browser, db_session: Session):
    """console.js shows it; a real browser check is in quickstart.md."""
    waiting = helpers.pending(db_session)
    approved = helpers.approved(db_session, "officer-a")
    assert "belum pasti keputusan Anda tersimpan" in officer.open(waiting).text
    officer.sign_in("officer-b")
    page = officer.open(approved)
    assert "pinjaman tidak akan dicairkan dua kali" in page.text


def test_every_status_in_a_refusal_has_a_label(officer: Browser, db_session: Session):
    statuses = ("submitted", "in_review", "approved", "disbursed")
    ids = {status: helpers.in_status(db_session, status) for status in statuses}
    for status, application_id in ids.items():
        page = officer.open(application_id)
        response = officer.press(page, application_id, "keputusan", decision="reject")
        assert response.status_code == 409
        assert f"“{display.STATUS[status]}”" in message(response)[1]
