"""Who a visitor is behind proxies (specs/007, research.md section 3)."""

import pytest
from starlette.requests import Request

from app.visitors import visitor_address, visitor_id

SECRET = "unit-test-secret"


def request(*forwarded: str, direct: str | None = "10.0.0.9") -> Request:
    headers = [(b"x-forwarded-for", line.encode()) for line in forwarded]
    client = (direct, 1234) if direct else None
    return Request({"type": "http", "headers": headers, "client": client})


def test_without_a_proxy_the_header_is_ignored() -> None:
    assert visitor_address(request("203.0.113.7"), 0) == "10.0.0.9"


@pytest.mark.parametrize(
    ("lines", "proxies", "expected"),
    [
        (["198.51.100.7"], 1, "198.51.100.7"),
        # The visitor wrote the first entry. The proxy added the real address on the right.
        (["203.0.113.66, 198.51.100.7"], 1, "198.51.100.7"),
        (["203.0.113.66", "198.51.100.7"], 1, "198.51.100.7"),
        (["203.0.113.66, 198.51.100.7, 192.0.2.10"], 2, "198.51.100.7"),
        # Fewer entries than proxies: the request did not come through all of them.
        (["198.51.100.7"], 2, "10.0.0.9"),
        ([], 1, "10.0.0.9"),
    ],
)
def test_behind_proxies_the_address_is_counted_from_the_right(
    lines: list[str], proxies: int, expected: str
) -> None:
    assert visitor_address(request(*lines), proxies) == expected


def test_a_request_without_any_address_still_has_an_identity() -> None:
    assert visitor_address(request(direct=None), 0) == ""


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("198.51.100.7", "198.51.100.7", True),
        ("198.51.100.7", "198.51.100.8", False),
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff::9", True),
        ("2001:db8:1:2::1", "2001:db8:1:3::1", False),
        ("::ffff:198.51.100.7", "198.51.100.7", True),
        ("::ffff:198.51.100.7", "::ffff:198.51.100.8", False),
        ("not an address", "another text", False),
    ],
)
def test_one_connection_is_one_visitor(one: str, other: str, same: bool) -> None:
    assert (visitor_id(one, SECRET) == visitor_id(other, SECRET)) is same


def test_the_identity_does_not_show_the_address_and_depends_on_the_secret() -> None:
    identity = visitor_id("198.51.100.7", SECRET)
    assert "198.51.100.7" not in identity
    assert identity != visitor_id("198.51.100.7", "another secret")
