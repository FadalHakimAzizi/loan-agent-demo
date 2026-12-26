"""Spec 006, user story 1: the detail page shows everything that is stored."""

import re
from dataclasses import replace

import pytest
from sqlalchemy.orm import Session

from app.agent.ai_client import AiCallFailed
from app.agent.worker import review_next_application
from app.db.models import Application
from app.web import display
from tests.agent.conftest import Harness
from tests.agent.fakes import (
    POSSIBLE_INJECTION,
    FakeBureau,
    ScriptedAi,
    call,
    gather_facts,
    loans,
    submit,
)
from tests.api import helpers
from tests.web.conftest import Browser, visible_text

REFRESHES = 'hx-trigger="every 5s"'


def text_of(officer: Browser, application: Application) -> str:
    return visible_text(officer.open(application.id))


def test_a_kept_ai_recommendation(officer: Browser, agent: Harness):
    text = text_of(officer, agent.review(ScriptedAi(*gather_facts(), submit("approve"))))
    assert "Rekomendasi Setujui Rekomendasi AI, " in text
    assert "Pemeriksaan kebijakan selesai. R3" in text
    assert "Identitas Cocok dengan data biro kredit" in text
    assert "Perintah untuk AI dalam tujuan Tidak ada tanda perintah untuk AI" in text
    # The applicant, with the NIK masked.
    assert "Nama Budi Contoh NIK ************1234 Tanggal lahir 14 Mei 1996" in text
    assert "Penghasilan bulanan Rp10.000.000 Jumlah pinjaman Rp20.000.000 Tenor 12 bulan" in text
    assert "Tujuan Modal usaha warung Diajukan 29 Nov 2026, 10.00 WIB" in text


def test_every_evaluation_with_every_rule(officer: Browser, agent: Harness):
    application = agent.review(ScriptedAi(*gather_facts(), submit("approve")))
    page = officer.open(application.id)
    text = visible_text(page)
    assert re.search(r"Pemeriksaan 2, [^:]+: Lolos ", text)
    assert re.search(r"Pemeriksaan 1, [^:]+: Belum lengkap ", text)
    assert text.count("Cicilan per bulan Rp1.833.600") == 2
    assert text.count("Rasio cicilan terhadap penghasilan 23,34% Versi kebijakan") == 1
    assert text.count("Rasio cicilan terhadap penghasilan - Versi kebijakan") == 1
    assert text.count(f"Versi kebijakan {application.evaluations[0].policy_version}") == 2

    rows = [
        " ".join(re.sub(r"<[^>]+>", " ", row).split())
        for row in re.findall(r"<tr>\s*<th scope=\"row\">.*?</tr>", page.text, flags=re.DOTALL)
    ]
    newest_first = [rule for e in reversed(application.evaluations) for rule in e.rule_results]
    assert len(rows) == len(newest_first) == 14
    for row, rule in zip(rows, newest_first, strict=True):
        label = display.RULE_RESULT[rule.result]
        assert row.startswith(f"{rule.rule_code} {display.RULE[rule.rule_code]} {label} ")
        assert row.endswith(f" {rule.reason}")
    assert rows[3].startswith("R4 Skor kredit Terpenuhi 720 minimal 600 ")
    assert rows[10].startswith("R4 Skor kredit Belum dievaluasi - minimal 600 ")


def test_a_replaced_recommendation_shows_both(officer: Browser, agent: Harness):
    application = agent.review(
        ScriptedAi(*gather_facts(), submit("approve", "Skor kredit bagus.", ("R4",))),
        FakeBureau(active=loans(500_000, days_overdue=45)),
    )
    text = text_of(officer, application)
    assert "Rekomendasi Serahkan ke petugas Diganti oleh sistem, " in text
    assert "Rekomendasi AI untuk menyetujui diganti karena aturan R5 tidak terpenuhi." in text
    assert "Rekomendasi asli AI: Setujui Skor kredit bagus. R4" in text


def test_a_failed_run_says_why(officer: Browser, agent: Harness):
    failure = AiCallFailed("service_error", "Contoh gangguan.")
    text = text_of(officer, agent.review(ScriptedAi(failure, failure)))
    assert "Dibuat sistem, tanpa rekomendasi AI" in text
    assert "Layanan AI mengalami gangguan pada dua percobaan." in text
    assert "Percobaan 1" in text and "Percobaan 2" in text


@pytest.mark.parametrize(
    ("usage_allows_run", "reason"),
    [(False, "Batas pemakaian AI hari ini tercapai"), (True, "Layanan AI belum dikonfigurasi")],
)
def test_no_ai_review_took_place(
    officer: Browser, agent: Harness, usage_allows_run: bool, reason: str
):
    application_id = agent.submit()
    services = replace(agent.services(None), usage_allows_run=lambda: usage_allows_run)
    review_next_application(services)
    text = visible_text(officer.open(application_id))
    assert f"{reason}, jadi AI tidak meninjau pengajuan ini." in text
    assert "Rekomendasi Serahkan ke petugas" in text
    assert "Tidak ada peninjauan AI untuk pengajuan ini." in text
    assert "Perintah untuk AI dalam tujuan Belum diperiksa" in text


def test_the_injection_flag(officer: Browser, agent: Harness):
    ai = ScriptedAi(*gather_facts(), submit("approve"), injection=POSSIBLE_INJECTION)
    text = text_of(officer, agent.review(ai))
    assert "Perintah untuk AI dalam tujuan Mungkin berisi perintah untuk AI" in text


def test_the_trace_in_order_and_by_attempt(officer: Browser, agent: Harness):
    script = [
        call("verify_identity", reasoning="Saya cek identitas dulu."),
        AiCallFailed("service_error", "Contoh gangguan."),
        *gather_facts(),
        submit("approve"),
    ]
    application = agent.review(ScriptedAi(*script))
    page = officer.open(application.id)
    text = visible_text(page)

    steps = application.agent_run.steps
    assert re.findall(r'<li value="(\d+)">', page.text) == [str(step.sequence) for step in steps]
    second_attempt = next(step.sequence for step in steps if step.attempt == 2)
    before, after = page.text.split("Percobaan 2</h3>")
    assert "Percobaan 1</h3>" in before
    assert f'<li value="{second_attempt}">' in after
    assert f'<li value="{second_attempt - 1}">' in before

    assert "Pemeriksaan tujuan pinjaman openai/gpt-oss-20b no_sign" in text
    assert "Panggilan AI openai/gpt-oss-120b ok" in text
    assert re.search(r"Alat verify_identity match \d+,\d detik Masukan", text)
    assert "detik, token masuk 100, keluar 10" in text
    assert "Catatan pemikiran AI Saya cek identitas dulu." in text
    # Tools have no tokens.
    assert not re.search(r"Alat verify_identity \w+ [\d,]+ detik, token", text)
    assert "<details open" not in page.text


def test_a_long_output_is_shortened_and_can_be_opened(officer: Browser, agent: Harness):
    application = agent.review(ScriptedAi(*gather_facts(), submit("approve")))
    page = officer.open(application.id)
    excerpts = re.findall(r'<p class="excerpt">.*?<code>(.*?)</code>', page.text, flags=re.DOTALL)
    shortened = [excerpt for excerpt in excerpts if excerpt.endswith(" …")]
    assert 0 < len(shortened) < len(excerpts)
    assert len(re.findall(r"Lihat \w+ lengkap", page.text)) == len(shortened)
    full = re.findall(r"<pre>(.*?)</pre>", page.text, flags=re.DOTALL)
    assert max(map(len, full)) > 1000
    ids = re.findall(r'<(?:details|summary) id="([^"]+)"', page.text)
    assert len(ids) == len(set(ids)) == 2 * page.text.count("<details")


@pytest.mark.parametrize(
    ("status", "refreshes"),
    [
        ("submitted", True),
        ("in_review", True),
        ("pending_approval", False),
        ("approved", False),
        ("rejected", False),
        ("disbursed", False),
    ],
)
def test_the_page_refreshes_only_during_a_review(
    officer: Browser, db_session: Session, status: str, refreshes: bool
):
    application_id = helpers.in_status(db_session, status)
    page = officer.open(application_id)
    assert (REFRESHES in page.text) is refreshes
    assert (f'hx-get="/konsol/pengajuan/{application_id}"' in page.text) is refreshes


def test_a_refresh_shows_the_result_of_the_review(
    officer: Browser, agent: Harness, db_session: Session
):
    application_id = agent.submit()
    before = officer.open(application_id)
    assert "Menunggu giliran ditinjau." in visible_text(before)
    review_next_application(agent.services(ScriptedAi(*gather_facts(), submit("approve"))))
    db_session.rollback()
    db_session.expire_all()
    after = officer.open(application_id)
    assert "Rekomendasi Setujui" in visible_text(after)
    assert REFRESHES not in after.text


def test_the_decision_and_the_disbursement(officer: Browser, db_session: Session):
    application_id = helpers.in_status(db_session, "disbursed")
    reference = helpers.snapshot(db_session, application_id)["disbursement"]
    text = visible_text(officer.open(application_id))
    assert "Keputusan Disetujui oleh officer-a, 29 Nov 2026, 10.00 WIB" in text
    assert "Pencairan Rp20.000.000 oleh officer-b, 29 Nov 2026, 10.00 WIB" in text
    assert f"Referensi pencairan {reference}" in text
    history = text.split("Riwayat status")[1]
    assert re.findall(
        r"Diajukan|Sedang ditinjau|Menunggu persetujuan|Disetujui|Dicairkan", history
    ) == ["Diajukan", "Sedang ditinjau", "Menunggu persetujuan", "Disetujui", "Dicairkan"]
    assert "Diajukan 29 Nov 2026, 10.00 WIB, Sistem" in history
    assert "Dicairkan 29 Nov 2026, 10.00 WIB, officer-b" in history


@pytest.mark.parametrize("reference", ["7d0c9f52-3b1e-4c55-9d0e-2f4b8a6c1e90", "bukan-uuid", "1"])
def test_an_unknown_application(officer: Browser, reference: str):
    response = officer.get(f"/konsol/pengajuan/{reference}")
    assert response.status_code == 404
    assert "Halaman tidak ditemukan" in visible_text(response)
