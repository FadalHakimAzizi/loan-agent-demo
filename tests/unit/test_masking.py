"""Masking of NIKs and Indonesian mobile numbers (spec FR-017, Assumptions)."""

import pytest

from app.domain.masking import mask_nik, mask_text


def test_mask_nik_keeps_only_last_four_digits():
    assert mask_nik("0012345678901234") == "************1234"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("NIK 0012345678901234 diterima", "NIK ************1234 diterima"),
        ("nik:0012345678901234.", "nik:************1234."),
        ("dua 0012345678901234 dan 0098765432109876", "dua ************1234 dan ************9876"),
    ],
)
def test_mask_text_masks_every_sixteen_digit_run(text, expected):
    assert mask_text(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("hubungi 081234567890", "hubungi ********7890"),
        ("hubungi 0812-3456-7890", "hubungi ********7890"),
        ("hubungi 0812 3456 7890 ya", "hubungi ********7890 ya"),
        ("hubungi 6281234567890", "hubungi *********7890"),
        ("hubungi +62 812 3456 7890", "hubungi *********7890"),
        ("hubungi +62-812-3456-7890", "hubungi *********7890"),
        ("nomor 08123456789", "nomor *******6789"),
    ],
)
def test_mask_text_masks_indonesian_mobile_numbers(text, expected):
    assert mask_text(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Pinjaman Rp20.000.000 untuk 12 bulan",
        "Usia 30 tahun, skor 720",
        "Modal usaha warung",
        "",
    ],
)
def test_mask_text_leaves_text_without_identifiers_unchanged(text):
    assert mask_text(text) == text


def test_mask_text_masks_nik_and_phone_in_the_same_text():
    text = "NIK 0012345678901234, telepon 081234567890"
    assert mask_text(text) == "NIK ************1234, telepon ********7890"
