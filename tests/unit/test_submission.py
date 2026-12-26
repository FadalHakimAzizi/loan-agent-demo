import json

import pytest

from app.agent.submission import SUBMIT_DEFINITION, InvalidSubmission, parse_submission


def arguments(**changes: object) -> str:
    return json.dumps(
        {
            "decision": "approve",
            "reasons": [{"text": "Skor kredit memenuhi batas R4.", "cites": ["R4"]}],
            **changes,
        }
    )


def with_text(text: str) -> str:
    return arguments(reasons=[{"text": text, "cites": ["R3"]}])


def problems(value: str) -> str:
    with pytest.raises(InvalidSubmission) as caught:
        parse_submission(value)
    return " | ".join(caught.value.problems)


def test_a_valid_submission_is_read() -> None:
    submission = parse_submission(
        arguments(
            reasons=[
                {"text": "  Identitas cocok. ", "cites": ["IDENTITY"]},
                {"text": "Rasio cicilan dalam batas.", "cites": ["R3", "R2"]},
            ]
        )
    )
    assert submission.decision == "approve"
    assert submission.reasons[0].text == "Identitas cocok."
    assert submission.reasons[1].cites == ["R3", "R2"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (arguments(decision="disburse"), "decision"),
        (arguments(decision=None), "decision"),
        (arguments(reasons=[]), "reasons"),
        (json.dumps({"decision": "approve"}), "reasons"),
        (arguments(reasons=[{"text": "Baik.", "cites": []}]), "reasons.0.cites"),
        (arguments(reasons=[{"text": "Baik.", "cites": ["R9"]}]), "reasons.0.cites.0"),
        (arguments(reasons=[{"text": "  ", "cites": ["R1"]}]), "reasons.0.text"),
        (arguments(reasons=[{"text": "a" * 501, "cites": ["R1"]}]), "reasons.0.text"),
        (arguments(reasons=[{"text": "Baik.", "cites": ["R1"]}] * 11), "reasons"),
        (arguments(nik="0012345678901234"), "nik"),
        ("approve", "arguments"),
        ("", "arguments"),
        ("[]", "arguments"),
    ],
)
def test_a_malformed_submission_names_the_problem(value: str, expected: str) -> None:
    assert expected in problems(value)


@pytest.mark.parametrize(
    "text",
    [
        "Rasio 38,5% dalam batas.",
        "Rasio tiga puluh persen dalam batas.",
        "Cicilan Rp1.833.600 per bulan.",
        "Cicilan rp 500 ribu.",
        "Pinjaman 20 juta wajar.",
        "Pinjaman 20jt wajar.",
        "Pinjaman dua puluh juta wajar.",
        "Pinjaman 20000000 wajar.",
        "Pinjaman 20.000 wajar.",
        "Rasio 0.38 dalam batas.",
        "Rasio 0,38 dalam batas.",
        "Nilainya dalam rupiah.",
    ],
)
def test_amounts_percentages_and_ratios_are_refused(text: str) -> None:
    assert "must not contain" in problems(with_text(text))


@pytest.mark.parametrize(
    "text",
    [
        "Tunggakan berjalan lebih dari 30 hari melanggar R5.",
        "Tenor 12 bulan dan usia 30 tahun dalam batas.",
        "Skor kredit 580 di bawah batas minimal.",
        "Riwayat kerja dan korporat baik, terpercaya.",
    ],
)
def test_durations_ages_and_plain_words_are_accepted(text: str) -> None:
    assert parse_submission(with_text(text)).reasons[0].text == text


def test_a_rule_that_does_not_exist_is_refused_in_the_text_too() -> None:
    assert "does not exist" in problems(with_text("Aturan R8 terpenuhi."))


def test_the_instructions_must_not_be_quoted() -> None:
    quote = "You prepare recommendations for loan officers of Demo Lending, a fictional lender."
    assert "must not quote the instructions" in problems(with_text(quote))


def test_every_problem_is_reported_at_once() -> None:
    reported = problems(with_text("R9 terpenuhi dengan 10% dari Rp5 juta."))
    assert "percentage" in reported
    assert "money amount" in reported
    assert "does not exist" in reported


def test_the_problem_does_not_repeat_what_was_sent() -> None:
    assert "0012345678901234" not in problems(arguments(decision="0012345678901234"))


def test_the_definition_matches_what_is_validated() -> None:
    parameters = SUBMIT_DEFINITION["function"]["parameters"]
    assert parameters["required"] == ["decision", "reasons"]
    assert parameters["additionalProperties"] is False
    assert parameters["properties"]["reasons"]["items"]["additionalProperties"] is False
