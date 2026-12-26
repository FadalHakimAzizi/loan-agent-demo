"""Spec 006, user story 4: the applicant form, the confirmation, and the status page."""

import re
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Application
from app.db.repository import load_application
from app.web.demo_applicants import DEMO_APPLICANTS
from mcp_bureau.lookup import load_profiles
from tests.agent.conftest import Harness
from tests.agent.fakes import POSSIBLE_INJECTION, ScriptedAi, gather_facts, submit
from tests.api import helpers
from tests.web.conftest import HTMX, Browser, visible_text

FORM = {
    "full_name": "Budi Contoh",
    "nik": "0012345678901234",
    "birth_date": "1996-05-14",
    "monthly_income": "10.000.000",
    "requested_amount": "20000000",
    "tenor_months": "12",
    "purpose": "Modal usaha\r\nwarung",
}


def field_error(response, name: str) -> str | None:
    found = re.search(rf'<p id="{name}-bantuan" class="field-error">(.*?)</p>', response.text)
    return found and found.group(1)


def field_value(response, name: str) -> str:
    if name == "purpose":
        return re.search(r"<textarea[^>]*>\n(.*?)</textarea>", response.text, re.DOTALL).group(1)
    return re.search(rf'<input id="{name}"[^>]*? value="([^"]*)"', response.text).group(1)


def stored(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Application))


def test_the_first_page_is_the_form(visitor: Browser):
    response = visitor.get("/")
    assert (response.status_code, response.headers["location"]) == (303, "/ajukan")
    form = visitor.get("/ajukan")
    assert form.status_code == 200
    assert {name: field_value(form, name) for name in FORM} == dict.fromkeys(FORM, "")


def test_submit_and_follow_the_application(visitor: Browser, db_session: Session):
    response = visitor.post("/ajukan", FORM)
    assert response.status_code == 303
    address = response.headers["location"]
    reference = address.removeprefix("/ajukan/diterima/")

    confirmation = visitor.get(address)
    assert "Pengajuan Anda sudah kami terima Simpan referensi ini." in visible_text(confirmation)
    assert reference in visible_text(confirmation)
    assert f'href="/status/{reference}"' in confirmation.text

    application = load_application(db_session, UUID(reference))
    assert application.status == "submitted"
    assert (application.monthly_income, application.requested_amount) == (10_000_000, 20_000_000)
    assert application.purpose == "Modal usaha\nwarung"

    visitor.sign_in()
    assert reference[:8] in visitor.get("/konsol").text


def test_an_htmx_submit_opens_the_confirmation(visitor: Browser):
    response = visitor.post("/ajukan", FORM, headers=HTMX)
    assert response.status_code == 204
    assert response.headers["HX-Redirect"].startswith("/ajukan/diterima/")


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("full_name", "  ", "Isi nama lengkap, paling banyak 100 karakter."),
        ("full_name", "a" * 101, "Isi nama lengkap, paling banyak 100 karakter."),
        ("nik", "3212345678901234", "NIK harus 16 digit dan diawali 00."),
        ("nik", "00123", "NIK harus 16 digit dan diawali 00."),
        ("birth_date", "", "Isi tanggal lahir yang benar."),
        ("birth_date", "1996-02-30", "Isi tanggal lahir yang benar."),
        ("birth_date", "2026-11-30", "Tanggal lahir tidak boleh di masa depan."),
        ("monthly_income", "", "Isi penghasilan dengan angka bulat, misalnya 10.000.000."),
        ("monthly_income", "-1", "Isi penghasilan dengan angka bulat, misalnya 10.000.000."),
        ("monthly_income", "10.00", "Isi penghasilan dengan angka bulat, misalnya 10.000.000."),
        ("requested_amount", "0", "Isi jumlah pinjaman dengan angka bulat, misalnya 20.000.000."),
        ("requested_amount", "1,5", "Isi jumlah pinjaman dengan angka bulat, misalnya 20.000.000."),
        pytest.param(
            "requested_amount",
            "9" * 5000,
            "Isi jumlah pinjaman dengan angka bulat, misalnya 20.000.000.",
            id="too many digits",
        ),
        ("tenor_months", "601", "Isi tenor dengan angka bulat, 1 sampai 600 bulan."),
        ("tenor_months", "setahun", "Isi tenor dengan angka bulat, 1 sampai 600 bulan."),
        ("purpose", "", "Isi tujuan pinjaman, paling banyak 500 karakter."),
        ("purpose", "a" * 501, "Isi tujuan pinjaman, paling banyak 500 karakter."),
    ],
)
def test_an_invalid_field_is_marked_and_the_others_are_kept(
    visitor: Browser, db_session: Session, name: str, value: str, expected: str
):
    response = visitor.post("/ajukan", {**FORM, name: value})
    assert response.status_code == 422
    assert field_error(response, name) == expected
    assert response.text.count('aria-invalid="true"') == 1
    assert "Perbaiki 1 isian yang ditandai." in visible_text(response)
    for other in FORM.keys() - {name, "purpose"}:
        assert field_value(response, other) == FORM[other]
    if name != "purpose":
        assert field_value(response, "purpose").split() == ["Modal", "usaha", "warung"]
    assert stored(db_session) == 0


def test_several_errors_at_once(visitor: Browser):
    response = visitor.post("/ajukan", {})
    assert response.status_code == 422
    assert response.text.count('aria-invalid="true"') == len(FORM)
    assert f"Perbaiki {len(FORM)} isian" in visible_text(response)


def test_there_is_a_demo_applicant_for_every_category_of_the_bureau():
    profiles = load_profiles()
    assert set(DEMO_APPLICANTS) == {profile.category for profile in profiles.values()}
    for demo in DEMO_APPLICANTS.values():
        profile = profiles[demo.nik]
        assert (profile.registered_name, profile.category) == (demo.full_name, demo.key)


@pytest.mark.parametrize("key", DEMO_APPLICANTS)
def test_a_demo_applicant_fills_the_form_and_can_be_sent(visitor: Browser, key: str):
    form = visitor.get(f"/ajukan?contoh={key}")
    values = {name: field_value(form, name) for name in FORM}
    demo = asdict(DEMO_APPLICANTS[key])
    assert values == {name: demo[name] for name in FORM}
    assert f'href="/ajukan?contoh={key}" aria-current="true"' in form.text
    assert visitor.post("/ajukan", values).status_code == 303


def test_an_unknown_demo_applicant_gives_an_empty_form(visitor: Browser):
    form = visitor.get("/ajukan?contoh=tidak-ada")
    assert form.status_code == 200
    assert field_value(form, "nik") == ""


def test_an_invalid_policy_gives_a_page(visitor: Browser, policy_file: Path, db_session: Session):
    policy_file.write_text("min_age: tua", encoding="utf-8")
    response = visitor.post("/ajukan", FORM)
    assert response.status_code == 503
    assert "Pengajuan Anda belum tersimpan." in visible_text(response)
    assert stored(db_session) == 0


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("submitted", "Pengajuan diterima"),
        ("in_review", "Sedang ditinjau"),
        ("pending_approval", "Menunggu persetujuan petugas"),
        ("approved", "Disetujui"),
        ("rejected", "Tidak disetujui"),
        ("disbursed", "Dicairkan"),
    ],
)
def test_the_status_page(visitor: Browser, db_session: Session, status: str, expected: str):
    application_id = helpers.in_status(db_session, status)
    page = visitor.get(f"/status/{application_id}")
    text = visible_text(page)
    assert page.status_code == 200
    assert f"Status pengajuan {expected} " in text
    assert (
        f"Referensi {application_id} Diajukan 29 Nov 2026, 10.00 WIB "
        "Jumlah pinjaman Rp20.000.000 Tenor 12 bulan"
    ) in text


def test_the_status_page_shows_nothing_about_the_review(
    visitor: Browser, agent: Harness, db_session: Session
):
    ai = ScriptedAi(
        *gather_facts(),
        submit("approve", "Alasan rahasia AI.", ("R4",)),
        injection=POSSIBLE_INJECTION,
    )
    application = agent.review(ai)
    helpers.move_as_officer(db_session, application.id, "reject")
    for address in (f"/status/{application.id}", f"/ajukan/diterima/{application.id}"):
        page = visitor.get(address)
        assert page.status_code == 200
        assert "Budi" not in page.text and "1234" not in page.text.replace(str(application.id), "")
        for internal in (
            "Rekomendasi",
            "Alasan",
            "R4",
            "Skor",
            "kebijakan",
            "Percobaan",
            "verify_identity",
            "officer",
            "Perintah",
            "gpt-oss",
        ):
            assert internal.lower() not in page.text.lower()


@pytest.mark.parametrize("reference", ["7d0c9f52-3b1e-4c55-9d0e-2f4b8a6c1e90", "bukan-uuid"])
@pytest.mark.parametrize("address", ["/status/", "/ajukan/diterima/"])
def test_a_guessed_reference_reveals_nothing(visitor: Browser, address: str, reference: str):
    response = visitor.get(address + reference)
    assert response.status_code == 404
    text = visible_text(response)
    assert "Tidak ada pengajuan dengan referensi ini." in text
    assert reference not in text
