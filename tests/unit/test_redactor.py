import json

import pytest

from app.domain.masking import Redactor

NIK = "0012345678901234"
redactor = Redactor("Budi Contoh")


@pytest.mark.parametrize("written", ["Budi Contoh", "budi contoh", "BUDI   CONTOH", "Budi\nContoh"])
def test_the_full_name_is_removed_however_it_is_written(written: str) -> None:
    assert redactor.text(f"Saya {written}, butuh modal.") == "Saya [nama], butuh modal."


def test_parts_of_other_words_stay() -> None:
    assert redactor.text("Budi Contohnya, modal usaha contoh") == (
        "Budi Contohnya, modal usaha contoh"
    )


def test_a_name_with_special_characters_is_matched_literally() -> None:
    assert Redactor("A. (B) *").text("nama: A. (B) *, bukan Ax (B) *") == (
        "nama: [nama], bukan Ax (B) *"
    )


def test_nested_data_is_redacted_everywhere() -> None:
    data = {
        "messages": [{"role": "user", "content": json.dumps({"purpose": f"Budi Contoh {NIK}"})}],
        "phone 081234567890": ("Budi Contoh", 20_000_000, None, True),
    }
    redacted = redactor.data(data)
    text = json.dumps(redacted)
    assert "Budi" not in text
    assert NIK not in text
    assert "081234567890" not in text
    assert "************1234" in text
    assert redacted["phone ********7890"] == ["[nama]", 20_000_000, None, True]


def test_the_original_data_is_not_changed() -> None:
    data = {"name": "Budi Contoh"}
    redactor.data(data)
    assert data == {"name": "Budi Contoh"}
