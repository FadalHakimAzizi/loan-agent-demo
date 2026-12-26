"""Spec 006, FR-001: the list of applications."""

import re
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from app.domain.status import Status
from app.web import display
from tests.agent.conftest import Harness
from tests.agent.fakes import ScriptedAi, gather_facts, submit
from tests.api import helpers
from tests.conftest import FIXED_NOW
from tests.web.conftest import Browser, visible_text


def listed(response) -> list[str]:
    """The short identifiers in the table, from top to bottom."""
    assert response.status_code == 200
    return re.findall(r'<td><a class="code" href="[^"]*">([0-9a-f]{8})</a></td>', response.text)


def test_newest_first_and_20_per_page(officer: Browser, db_session: Session):
    ids = [helpers.submit(db_session, FIXED_NOW + timedelta(minutes=i)) for i in range(45)]
    newest_first = [str(id_)[:8] for id_ in reversed(ids)]

    first = officer.get("/konsol")
    assert listed(first) == newest_first[:20]
    assert "Halaman 1 dari 3" in visible_text(first)
    assert "Lebih lama" in first.text and "Lebih baru" not in first.text
    assert listed(officer.get("/konsol?halaman=2")) == newest_first[20:40]
    last = officer.get("/konsol?halaman=3")
    assert listed(last) == newest_first[40:]
    assert "Lebih lama" not in last.text and "Lebih baru" in last.text


def test_equal_times_never_repeat_or_lose_a_row(officer: Browser, db_session: Session):
    ids = {str(helpers.submit(db_session))[:8] for _ in range(25)}
    rows = [row for page in (1, 2) for row in listed(officer.get(f"/konsol?halaman={page}"))]
    assert len(rows) == 25
    assert set(rows) == ids


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("99", 2),
        ("0", 1),
        ("-1", 1),
        ("abc", 1),
        ("", 1),
        pytest.param("9" * 5000, 1, id="too many digits"),
    ],
)
def test_a_page_that_does_not_exist(officer: Browser, db_session: Session, value: str, shown: int):
    for _ in range(21):
        helpers.submit(db_session)
    page = officer.get("/konsol", params={"halaman": value})
    assert f"Halaman {shown} dari 2" in visible_text(page)


def test_a_filter_for_every_status(officer: Browser, db_session: Session):
    ids = {status: str(helpers.in_status(db_session, status))[:8] for status in display.STATUSES}
    for status, short_id in ids.items():
        page = officer.get(f"/konsol?status={status}")
        assert listed(page) == [short_id]
        assert f"{display.STATUS[status]} 1" in visible_text(page)
    assert sorted(listed(officer.get("/konsol"))) == sorted(ids.values())
    assert sorted(listed(officer.get("/konsol?status=unknown"))) == sorted(ids.values())


def test_the_filter_stays_on_the_next_page(officer: Browser, db_session: Session):
    for _ in range(21):
        helpers.submit(db_session)
    page = officer.get("/konsol?status=submitted")
    assert 'href="/konsol?status=submitted&amp;halaman=2"' in page.text


@pytest.mark.parametrize("status", ["", *display.STATUSES])
def test_an_empty_list_says_so(officer: Browser, status: Status | str):
    page = officer.get("/konsol", params={"status": status})
    assert listed(page) == []
    assert "<table" not in page.text
    expected = (
        f"Tidak ada pengajuan dengan status “{display.STATUS[status]}”."
        if status
        else "Belum ada pengajuan."
    )
    assert expected in visible_text(page)


def test_a_row_shows_the_summary(officer: Browser, agent: Harness):
    agent.review(ScriptedAi(*gather_facts(), submit("approve")))
    waiting = agent.submit(now=FIXED_NOW - timedelta(hours=1), full_name="Sari 081234567890")
    text = visible_text(officer.get("/konsol"))
    assert (
        "Budi Contoh Rp20.000.000 12 bulan Menunggu persetujuan Setujui 29 Nov 2026, 10.00 WIB"
    ) in text
    assert (
        f"{str(waiting)[:8]} Sari ********7890 Rp20.000.000 12 bulan Diajukan - "
        "29 Nov 2026, 09.00 WIB"
    ) in text
