"""Verify the synthetic bureau fixture and its lookup behavior."""

import asyncio
import json
import traceback
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from mcp_bureau.lookup import BureauFixtureError, BureauLookup, load_profiles
from mcp_bureau.models import CreditProfile, normalize_name

TEST_NIK = "0000000000000101"
TEST_NAME = "Contoh Rekam Uji"
MAX_DAYS_ACCEPTED_BY_LENDING = 2_147_483_647
MAX_INSTALLMENTS_ACCEPTED_BY_LENDING = 999_999_999_999_999
REGULAR_NIK = "0000000000000001"
REGULAR_NAME = "Contoh Riwayat Kuat"
THIN_FILE_NIK = "0000000000000002"
THIN_FILE_NAME = "Contoh Riwayat Tipis"
PAST_DELINQUENCY_NIK = "0000000000000003"
PAST_DELINQUENCY_NAME = "Contoh Tunggakan Lampau"
CURRENT_DELINQUENCY_NIK = "0000000000000004"
CURRENT_DELINQUENCY_NAME = "Contoh Tunggakan Berjalan"
UNAVAILABLE_NIK = "0000000000000005"
UNAVAILABLE_NAME = "Contoh Gangguan Layanan"
SLOW_NIK = "0000000000000006"
SLOW_NAME = "Contoh Respons Lambat"


@pytest.fixture
def report() -> dict[str, object]:
    return {
        "score": 720,
        "thin_file": False,
        "file_age_months": 24,
        "late_payments_24m": 0,
        "worst_delinquency_days_24m": 0,
        "report_date": "2026-11-25",
    }


@pytest.fixture
def loan() -> dict[str, object]:
    return {
        "lender": "Demo Test Lender",
        "outstanding_balance_rp": 2_000_000,
        "monthly_installment_rp": 200_000,
        "status": "current",
        "current_days_overdue": 0,
    }


@pytest.fixture
def profile(report: dict[str, object], loan: dict[str, object]) -> dict[str, object]:
    return {
        "nik": TEST_NIK,
        "registered_name": TEST_NAME,
        "category": "strong_history",
        "report": report,
        "active_loans": [loan],
    }


def write_fixture(tmp_path: Path, *profiles: dict[str, object]) -> Path:
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(profiles), encoding="utf-8")
    return path


def test_load_profiles_builds_an_index(tmp_path: Path, profile: dict[str, object]) -> None:
    path = write_fixture(tmp_path, profile)
    profiles = load_profiles(path)

    assert list(profiles) == [TEST_NIK]
    loaded = profiles[TEST_NIK]
    assert loaded.registered_name == TEST_NAME
    assert loaded.report.report_date == date(2026, 11, 25)
    assert loaded.active_loans[0].monthly_installment_rp == 200_000

    write_fixture(tmp_path, {**profile, "registered_name": "Contoh Rekam Baru"})
    assert profiles[TEST_NIK].registered_name == TEST_NAME
    assert load_profiles(path)[TEST_NIK].registered_name == "Contoh Rekam Baru"


def test_bundled_profiles_cover_foundational_cases() -> None:
    profiles = load_profiles()

    assert len(profiles) >= 6
    assert {profile.category for profile in profiles.values()} >= {
        "strong_history",
        "thin_file",
        "past_delinquency",
        "current_delinquency",
        "temporarily_unavailable",
        "slow_answer",
    }


def test_rejects_duplicate_niks(tmp_path: Path, profile: dict[str, object]) -> None:
    path = write_fixture(tmp_path, profile, {**profile, "registered_name": "Contoh Duplikat"})

    with pytest.raises(BureauFixtureError, match="duplicate synthetic NIKs") as error:
        load_profiles(path)

    assert TEST_NIK not in str(error.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"nik": 101},
        {"nik": TEST_NIK[:-1] + "١"},
        {"nik": "11" + TEST_NIK[2:]},
        {"nik": TEST_NIK + "\n"},
        {"registered_name": "  .—\t"},
        {"category": "unknown"},
        {"category": "thin_file"},
        {"category": "slow_answer"},
        {"category": "slow_answer", "delay_seconds": 10},
        {"category": "slow_answer", "delay_seconds": 11.0},
        {"delay_seconds": 11},
        {"delay_seconds": None},
        {"unexpected": True},
    ],
    ids=[
        "numeric-nik",
        "non-ascii-nik",
        "wrong-prefix",
        "trailing-whitespace",
        "empty-normalized-name",
        "unknown-category",
        "thin-category-with-regular-report",
        "missing-slow-delay",
        "wrong-slow-delay",
        "non-integer-slow-delay",
        "delay-on-regular-profile",
        "explicit-null-delay",
        "unknown-field",
    ],
)
def test_rejects_invalid_profile_fields(
    tmp_path: Path, profile: dict[str, object], changes: dict[str, object]
) -> None:
    with pytest.raises(BureauFixtureError, match="invalid structure or values"):
        load_profiles(write_fixture(tmp_path, {**profile, **changes}))


@pytest.mark.parametrize(
    "changes",
    [
        {"score": 299},
        {"score": 851},
        {"score": "720"},
        {"score": None},
        {"thin_file": 1},
        {"thin_file": True},
        {"thin_file": True, "score": None},
        {"late_payments_24m": -1},
        {"report_date": "2026-02-30"},
    ],
    ids=[
        "score-under-minimum",
        "score-over-maximum",
        "score-as-string",
        "regular-report-without-score",
        "non-boolean-thin-file",
        "thin-file-with-score",
        "thin-file-with-history",
        "negative-history-count",
        "invalid-calendar-date",
    ],
)
def test_rejects_invalid_reports(
    tmp_path: Path,
    profile: dict[str, object],
    report: dict[str, object],
    changes: dict[str, object],
) -> None:
    profile["report"] = {**report, **changes}

    with pytest.raises(BureauFixtureError, match="invalid structure or values"):
        load_profiles(write_fixture(tmp_path, profile))


@pytest.mark.parametrize(
    "changes",
    [
        {"lender": "   "},
        {"outstanding_balance_rp": -1},
        {"outstanding_balance_rp": True},
        {"monthly_installment_rp": 200_000.0},
        {"status": "overdue"},
        {"current_days_overdue": 1},
        {"status": "overdue", "current_days_overdue": MAX_DAYS_ACCEPTED_BY_LENDING + 1},
    ],
    ids=[
        "blank-lender",
        "negative-money",
        "boolean-money",
        "float-money",
        "overdue-with-zero-days",
        "current-with-positive-days",
        "overdue-days-over-storage-bound",
    ],
)
def test_rejects_invalid_loans(
    tmp_path: Path, profile: dict[str, object], loan: dict[str, object], changes: dict[str, object]
) -> None:
    profile["active_loans"] = [{**loan, **changes}]

    with pytest.raises(BureauFixtureError, match="invalid structure or values"):
        load_profiles(write_fixture(tmp_path, profile))


def test_rejects_more_than_five_active_loans(
    tmp_path: Path, profile: dict[str, object], loan: dict[str, object]
) -> None:
    profile["active_loans"] = [loan] * 6

    with pytest.raises(BureauFixtureError, match="invalid structure or values"):
        load_profiles(write_fixture(tmp_path, profile))


def test_accepts_lending_storage_limits(
    tmp_path: Path, profile: dict[str, object], loan: dict[str, object]
) -> None:
    profile["active_loans"] = [
        {
            **loan,
            "status": "overdue",
            "current_days_overdue": MAX_DAYS_ACCEPTED_BY_LENDING,
            "monthly_installment_rp": MAX_INSTALLMENTS_ACCEPTED_BY_LENDING,
        }
    ]

    loaded = load_profiles(write_fixture(tmp_path, profile))[TEST_NIK].active_loans[0]

    assert loaded.current_days_overdue == MAX_DAYS_ACCEPTED_BY_LENDING
    assert loaded.monthly_installment_rp == MAX_INSTALLMENTS_ACCEPTED_BY_LENDING


def test_rejects_combined_installments_above_lending_limit(
    tmp_path: Path, profile: dict[str, object], loan: dict[str, object]
) -> None:
    profile["active_loans"] = [
        {**loan, "monthly_installment_rp": MAX_INSTALLMENTS_ACCEPTED_BY_LENDING},
        {**loan, "monthly_installment_rp": 1},
    ]

    with pytest.raises(BureauFixtureError, match="installment total exceeds the lending limit"):
        load_profiles(write_fixture(tmp_path, profile))


@pytest.mark.parametrize("content", ['{"incomplete": ', "null", "[]"])
def test_rejects_invalid_fixture_documents(tmp_path: Path, content: str) -> None:
    path = tmp_path / "profiles.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(BureauFixtureError, match="fixture"):
        load_profiles(path)


def test_fixture_validation_hides_record_data(tmp_path: Path, profile: dict[str, object]) -> None:
    path = write_fixture(tmp_path, {**profile, TEST_NAME: TEST_NIK})

    with pytest.raises(BureauFixtureError) as error:
        load_profiles(path)

    traceback_text = "".join(traceback.format_exception(error.value))
    assert TEST_NAME not in traceback_text
    assert TEST_NIK not in traceback_text


def test_missing_fixture_hides_local_path(tmp_path: Path) -> None:
    path = tmp_path / "private-fixture-name.json"

    with pytest.raises(BureauFixtureError, match="Unable to read the bureau fixture") as error:
        load_profiles(path)

    assert path.name not in "".join(traceback.format_exception(error.value))


@pytest.fixture
def bureau() -> BureauLookup:
    return BureauLookup(load_profiles())


@pytest.mark.parametrize(
    "full_name",
    [
        REGULAR_NAME,
        "cOnToH riwayat KUAT",
        " \tContoh    Riwayat Kuat  ",
        "Contoh—\u2003Riwayat, Kuat.",
    ],
    ids=["exact", "case", "redundant-spaces", "unicode-punctuation-and-whitespace"],
)
def test_identity_matches_after_normalization(bureau: BureauLookup, full_name: str) -> None:
    arguments = {"nik": REGULAR_NIK, "full_name": full_name}

    outcome = asyncio.run(bureau.verify_identity(arguments)).model_dump()

    assert outcome == {"result": "match", "message": "Identity matched."}
    assert asyncio.run(bureau.verify_identity(arguments)).model_dump() == outcome


@pytest.mark.parametrize(
    "full_name",
    ["Contoh Riwayat Kuad", "Contoh RiwayatKuat", "Con toh Riwayat Kuat"],
    ids=["spelling", "joined-words", "split-word"],
)
def test_identity_rejects_different_names(bureau: BureauLookup, full_name: str) -> None:
    outcome = asyncio.run(
        bureau.verify_identity({"nik": REGULAR_NIK, "full_name": full_name})
    ).model_dump()

    assert outcome == {"result": "identity_mismatch", "message": "Identity did not match."}


def test_identity_reports_an_unknown_nik(bureau: BureauLookup) -> None:
    outcome = asyncio.run(
        bureau.verify_identity({"nik": "0000000000000999", "full_name": REGULAR_NAME})
    ).model_dump()

    assert outcome == {"result": "not_found", "message": "No bureau profile was found."}


@pytest.mark.parametrize(
    ("arguments", "message_fragment"),
    [
        ({"full_name": REGULAR_NAME}, "NIK"),
        ({"nik": "0001", "full_name": REGULAR_NAME}, "NIK"),
        ({"nik": "000000000000000١", "full_name": REGULAR_NAME}, "NIK"),
        ({"nik": "1000000000000001", "full_name": REGULAR_NAME}, "NIK"),
        ({"nik": 1, "full_name": REGULAR_NAME}, "NIK"),
        ({"nik": REGULAR_NIK}, "full name"),
        ({"nik": REGULAR_NIK, "full_name": ""}, "full name"),
        ({"nik": REGULAR_NIK, "full_name": " \t. — "}, "full name"),
        ({"nik": REGULAR_NIK, "full_name": 13}, "full name"),
        ({"nik": REGULAR_NIK, "full_name": REGULAR_NAME, "unexpected": "hidden"}, "only"),
        ([], "only"),
    ],
    ids=[
        "missing-nik",
        "short-nik",
        "non-ascii-nik",
        "wrong-nik-prefix",
        "numeric-nik",
        "missing-name",
        "empty-name",
        "empty-normalized-name",
        "numeric-name",
        "unexpected-field",
        "non-object",
    ],
)
def test_identity_rejects_invalid_arguments_safely(
    bureau: BureauLookup, arguments: object, message_fragment: str
) -> None:
    outcome = asyncio.run(bureau.verify_identity(arguments)).model_dump()

    assert outcome["result"] == "invalid_request"
    assert set(outcome) == {"result", "message"}
    message = outcome["message"]
    assert message_fragment in message
    assert REGULAR_NIK not in message
    assert REGULAR_NAME not in message
    assert "unexpected" not in message
    assert "hidden" not in message


@pytest.mark.parametrize("nik", [UNAVAILABLE_NIK, SLOW_NIK], ids=["outage", "slow"])
def test_reserved_profiles_require_valid_matching_identity(
    bureau: BureauLookup, nik: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unexpected_delay(seconds: int) -> None:
        pytest.fail("Rejected arguments must finish before the reserved delay.")

    monkeypatch.setattr("mcp_bureau.lookup.sleep", unexpected_delay)

    invalid = asyncio.run(bureau.verify_identity({"nik": nik, "full_name": " "}))
    mismatch = asyncio.run(bureau.verify_identity({"nik": nik, "full_name": REGULAR_NAME}))

    assert invalid.result == "invalid_request"
    assert mismatch.result == "identity_mismatch"


def test_matching_reserved_outage_has_no_credit_data(bureau: BureauLookup) -> None:
    outcome = asyncio.run(
        bureau.verify_identity({"nik": UNAVAILABLE_NIK, "full_name": UNAVAILABLE_NAME})
    ).model_dump()

    assert outcome == {
        "result": "temporarily_unavailable",
        "message": "The bureau is temporarily unavailable.",
    }


def test_slow_identity_uses_reserved_delay_without_blocking_other_calls(
    bureau: BureauLookup, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def verify_concurrent_requests() -> None:
        delay_started = asyncio.Event()
        release_delay = asyncio.Event()

        async def controlled_delay(seconds: int) -> None:
            assert seconds == 11
            delay_started.set()
            await release_delay.wait()

        monkeypatch.setattr("mcp_bureau.lookup.sleep", controlled_delay)
        slow_call = asyncio.create_task(
            bureau.verify_identity({"nik": SLOW_NIK, "full_name": SLOW_NAME})
        )

        await asyncio.wait_for(delay_started.wait(), timeout=2)
        regular = await asyncio.wait_for(
            bureau.verify_identity({"nik": REGULAR_NIK, "full_name": REGULAR_NAME}), timeout=2
        )

        assert regular.result == "match"
        assert not slow_call.done()
        release_delay.set()
        assert (await asyncio.wait_for(slow_call, timeout=2)).result == "match"

    asyncio.run(verify_concurrent_requests())


@pytest.mark.parametrize(
    ("nik", "full_name", "expected_report"),
    [
        (
            REGULAR_NIK,
            REGULAR_NAME.upper(),
            {
                "score": 760,
                "thin_file": False,
                "file_age_months": 48,
                "late_payments_24m": 0,
                "worst_delinquency_days_24m": 0,
                "report_date": "2026-11-25",
            },
        ),
        (
            "0000000000000003",
            "Contoh Tunggakan Lampau",
            {
                "score": 645,
                "thin_file": False,
                "file_age_months": 36,
                "late_payments_24m": 2,
                "worst_delinquency_days_24m": 45,
                "report_date": "2026-11-25",
            },
        ),
    ],
    ids=["strong-history", "past-delinquency-with-active-loan"],
)
def test_credit_report_returns_only_the_dated_snapshot(
    bureau: BureauLookup, nik: str, full_name: str, expected_report: dict[str, object]
) -> None:
    outcome = asyncio.run(bureau.get_credit_report({"nik": nik, "full_name": full_name}))

    assert outcome.model_dump(mode="json") == {
        "result": "found",
        "message": "Credit report found.",
        "data": expected_report,
    }


def test_credit_report_preserves_the_null_score_for_a_thin_file(bureau: BureauLookup) -> None:
    outcome = asyncio.run(
        bureau.get_credit_report({"nik": THIN_FILE_NIK, "full_name": THIN_FILE_NAME})
    )

    assert outcome.model_dump(mode="json") == {
        "result": "found",
        "message": "Thin credit file found.",
        "data": {
            "score": None,
            "thin_file": True,
            "file_age_months": 0,
            "late_payments_24m": 0,
            "worst_delinquency_days_24m": 0,
            "report_date": "2026-11-25",
        },
    }


@pytest.mark.parametrize(
    ("arguments", "expected_result"),
    [
        ({"nik": REGULAR_NIK, "full_name": THIN_FILE_NAME}, "identity_mismatch"),
        ({"nik": REGULAR_NIK}, "invalid_request"),
        ({"nik": UNAVAILABLE_NIK, "full_name": UNAVAILABLE_NAME}, "temporarily_unavailable"),
    ],
    ids=["mismatch", "invalid-arguments", "outage"],
)
def test_credit_report_failures_omit_identity_and_credit_data(
    bureau: BureauLookup, arguments: dict[str, str], expected_result: str
) -> None:
    outcome = asyncio.run(bureau.get_credit_report(arguments)).model_dump(mode="json")

    assert outcome["result"] == expected_result
    assert set(outcome) == {"result", "message"}
    assert all(value not in outcome["message"] for value in (REGULAR_NAME, *arguments.values()))


def test_credit_report_keeps_serving_after_an_unknown_nik(bureau: BureauLookup) -> None:
    async def check_recovery() -> None:
        missing = await bureau.get_credit_report(
            {"nik": "0000000000000999", "full_name": REGULAR_NAME}
        )
        assert missing.model_dump(mode="json") == {
            "result": "not_found",
            "message": "No bureau profile was found.",
        }

        valid = await bureau.get_credit_report({"nik": REGULAR_NIK, "full_name": REGULAR_NAME})
        assert valid.result == "found"

    asyncio.run(check_recovery())


def test_credit_report_waits_for_the_slow_profile(
    bureau: BureauLookup, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[int] = []

    async def record_delay(seconds: int) -> None:
        delays.append(seconds)

    monkeypatch.setattr("mcp_bureau.lookup.sleep", record_delay)

    outcome = asyncio.run(bureau.get_credit_report({"nik": SLOW_NIK, "full_name": SLOW_NAME}))

    assert delays == [11]
    assert outcome.model_dump(mode="json") == {
        "result": "found",
        "message": "Credit report found.",
        "data": {
            "score": 715,
            "thin_file": False,
            "file_age_months": 24,
            "late_payments_24m": 0,
            "worst_delinquency_days_24m": 0,
            "report_date": "2026-11-25",
        },
    }


def test_active_loan_list_returns_zero_for_an_empty_profile(bureau: BureauLookup) -> None:
    outcome = asyncio.run(
        bureau.list_active_loans({"nik": THIN_FILE_NIK, "full_name": THIN_FILE_NAME})
    )

    assert outcome.model_dump(mode="json") == {
        "result": "found",
        "message": "Active loan lookup completed.",
        "data": {"loans": [], "total_monthly_installments_rp": 0, "max_current_days_overdue": 0},
    }


@pytest.mark.parametrize(
    ("nik", "full_name", "expected_loan", "expected_total", "expected_max"),
    [
        (
            PAST_DELINQUENCY_NIK,
            PAST_DELINQUENCY_NAME,
            {
                "lender": "Demo Credit One",
                "outstanding_balance_rp": 2_100_000,
                "monthly_installment_rp": 350_000,
                "status": "current",
                "current_days_overdue": 0,
            },
            350_000,
            0,
        ),
        (
            CURRENT_DELINQUENCY_NIK,
            CURRENT_DELINQUENCY_NAME.upper(),
            {
                "lender": "Demo Credit Two",
                "outstanding_balance_rp": 3_000_000,
                "monthly_installment_rp": 500_000,
                "status": "overdue",
                "current_days_overdue": 45,
            },
            500_000,
            45,
        ),
    ],
    ids=["past-delinquency-is-excluded", "single-current-delinquency"],
)
def test_active_loan_list_uses_only_days_currently_overdue(
    bureau: BureauLookup,
    nik: str,
    full_name: str,
    expected_loan: dict[str, object],
    expected_total: int,
    expected_max: int,
) -> None:
    outcome = asyncio.run(bureau.list_active_loans({"nik": nik, "full_name": full_name}))

    assert outcome.model_dump(mode="json") == {
        "result": "found",
        "message": "Active loan lookup completed.",
        "data": {
            "loans": [expected_loan],
            "total_monthly_installments_rp": expected_total,
            "max_current_days_overdue": expected_max,
        },
    }


@pytest.mark.parametrize(
    ("loan_count", "expected_total", "expected_max"),
    [(3, 4_275_006, 17), (5, 4_840_024, 65)],
    ids=["three-loan-high-debt", "five-loan-limit"],
)
def test_active_loan_list_preserves_order_and_aggregates_whole_rupiah(
    tmp_path: Path,
    profile: dict[str, object],
    loan: dict[str, object],
    loan_count: int,
    expected_total: int,
    expected_max: int,
) -> None:
    loans = [
        {**loan, "lender": "Demo First", "monthly_installment_rp": 1_800_001},
        {
            **loan,
            "lender": "Demo Second",
            "monthly_installment_rp": 1_475_002,
            "status": "overdue",
            "current_days_overdue": 17,
        },
        {**loan, "lender": "Demo Third", "monthly_installment_rp": 1_000_003},
        {
            **loan,
            "lender": "Demo Fourth",
            "monthly_installment_rp": 450_007,
            "status": "overdue",
            "current_days_overdue": 65,
        },
        {**loan, "lender": "Demo Fifth", "monthly_installment_rp": 115_011},
    ][:loan_count]
    path = write_fixture(
        tmp_path, {**profile, "category": "high_existing_debt", "active_loans": loans}
    )
    custom_bureau = BureauLookup(load_profiles(path))

    outcome = asyncio.run(
        custom_bureau.list_active_loans({"nik": TEST_NIK, "full_name": TEST_NAME})
    )

    payload = outcome.model_dump(mode="json")["data"]
    assert payload == {
        "loans": loans,
        "total_monthly_installments_rp": expected_total,
        "max_current_days_overdue": expected_max,
    }
    assert type(payload["total_monthly_installments_rp"]) is int
    for reported_loan in payload["loans"]:
        assert type(reported_loan["outstanding_balance_rp"]) is int
        assert type(reported_loan["monthly_installment_rp"]) is int


def test_active_loan_list_preserves_storage_limits_with_low_decimal_precision(
    tmp_path: Path, profile: dict[str, object], loan: dict[str, object]
) -> None:
    profile["active_loans"] = [
        {
            **loan,
            "monthly_installment_rp": MAX_INSTALLMENTS_ACCEPTED_BY_LENDING - 1,
            "status": "overdue",
            "current_days_overdue": MAX_DAYS_ACCEPTED_BY_LENDING,
        },
        {**loan, "monthly_installment_rp": 1},
    ]
    path = write_fixture(tmp_path, profile)

    with localcontext(prec=6):
        custom_bureau = BureauLookup(load_profiles(path))
        outcome = asyncio.run(
            custom_bureau.list_active_loans({"nik": TEST_NIK, "full_name": TEST_NAME})
        )

    payload = outcome.model_dump(mode="json")["data"]
    assert payload["total_monthly_installments_rp"] == MAX_INSTALLMENTS_ACCEPTED_BY_LENDING
    assert payload["max_current_days_overdue"] == MAX_DAYS_ACCEPTED_BY_LENDING


@pytest.mark.parametrize(
    ("arguments", "expected_result"),
    [
        ({"nik": CURRENT_DELINQUENCY_NIK, "full_name": THIN_FILE_NAME}, "identity_mismatch"),
        ({"nik": "0000000000000999", "full_name": REGULAR_NAME}, "not_found"),
        ({"nik": CURRENT_DELINQUENCY_NIK}, "invalid_request"),
        ({"nik": UNAVAILABLE_NIK, "full_name": UNAVAILABLE_NAME}, "temporarily_unavailable"),
    ],
    ids=["mismatch", "unknown-nik", "invalid-arguments", "outage"],
)
def test_active_loan_list_failures_omit_loan_data(
    bureau: BureauLookup, arguments: dict[str, str], expected_result: str
) -> None:
    outcome = asyncio.run(bureau.list_active_loans(arguments)).model_dump(mode="json")

    assert outcome["result"] == expected_result
    assert set(outcome) == {"result", "message"}
    assert all(value not in outcome["message"] for value in arguments.values())


def test_complete_fixture_covers_categories_and_policy_boundaries() -> None:
    profiles = load_profiles()
    categories: dict[str, list[CreditProfile]] = defaultdict(list)
    for profile in profiles.values():
        categories[profile.category].append(profile)

    assert len(profiles) == 30
    assert {category: len(records) for category, records in categories.items()} == {
        "strong_history": 8,
        "thin_file": 4,
        "past_delinquency": 4,
        "current_delinquency": 4,
        "high_existing_debt": 4,
        "borderline": 4,
        "temporarily_unavailable": 1,
        "slow_answer": 1,
    }
    assert all(profile.report.thin_file for profile in categories["thin_file"])
    for profile in categories["past_delinquency"]:
        assert profile.report.worst_delinquency_days_24m > 30
        assert all(loan.current_days_overdue == 0 for loan in profile.active_loans)
    for profile in categories["current_delinquency"]:
        assert any(loan.current_days_overdue > 30 for loan in profile.active_loans)
    for profile in categories["high_existing_debt"]:
        total = sum(
            (Decimal(loan.monthly_installment_rp) for loan in profile.active_loans), Decimal(0)
        )
        assert total >= Decimal(4_000_000)

    borderline = categories["borderline"]
    assert {profile.report.score for profile in borderline} >= {599, 600}
    assert {
        max((loan.current_days_overdue for loan in profile.active_loans), default=0)
        for profile in borderline
    } >= {30, 31}
    assert {profile.nik for profile in profiles.values() if profile.delay_seconds is not None} == {
        SLOW_NIK
    }
    assert categories["slow_answer"][0].delay_seconds == 11
    assert categories["temporarily_unavailable"][0].nik == UNAVAILABLE_NIK


def test_catalog_identifies_each_fixture_profile_and_distinct_mismatches() -> None:
    catalog_path = Path(__file__).resolve().parents[2] / "mcp_bureau" / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    profiles = load_profiles()
    expected_tools = {"verify_identity", "get_credit_report", "list_active_loans"}
    assert all(set(case["expected"]) == expected_tools for case in catalog.values())

    matching_cases = [case for case in catalog.values() if case["category"] != "identity_mismatch"]
    assert Counter(case["nik"] for case in matching_cases) == Counter(profiles.keys())
    for case in matching_cases:
        profile = profiles[case["nik"]]
        assert case["full_name"] == profile.registered_name
        assert case["category"] == profile.category
        assert case.get("delay_seconds") == profile.delay_seconds

    mismatches = [case for case in catalog.values() if case["category"] == "identity_mismatch"]
    identities = {(case["nik"], normalize_name(case["full_name"])) for case in mismatches}
    assert len(identities) == len(mismatches) >= 3
    for nik, name in identities:
        assert name and name != normalize_name(profiles[nik].registered_name)
    for case in mismatches:
        assert "delay_seconds" not in case
        assert {outcome["result"] for outcome in case["expected"].values()} == {"identity_mismatch"}
