import logging
import sys
from io import StringIO

import pytest

from app.logging_setup import MaskingFormatter, configure_logging

NIK = "0012345678901234"
PHONE = "+62 800-0000-0000"


def record(message: str, args: tuple[str, ...] = ()) -> logging.LogRecord:
    return logging.LogRecord("test", logging.ERROR, __file__, 1, message, args, None)


def test_masks_identifiers_in_the_message() -> None:
    line = MaskingFormatter().format(record(f"NIK {NIK}, phone {PHONE}"))
    assert line == "NIK ************1234, phone *********0000"


def test_masks_identifiers_after_interpolating_arguments() -> None:
    line = MaskingFormatter().format(record("NIK %s, phone %s", (NIK, PHONE)))
    assert line == "NIK ************1234, phone *********0000"


def test_masks_identifiers_in_the_exception_traceback() -> None:
    event = record("Application could not be evaluated")
    try:
        raise ValueError(f"NIK {NIK}, phone {PHONE}")
    except ValueError:
        event.exc_info = sys.exc_info()

    line = MaskingFormatter().format(event)
    assert "Traceback (most recent call last)" in line
    assert "ValueError: NIK ************1234, phone *********0000" in line
    assert NIK not in line
    assert PHONE not in line


def test_configures_non_propagating_server_handlers_without_wrapping_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = logging.RootLogger(logging.WARNING)
    access = logging.Logger("uvicorn.access")
    access.propagate = False
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(name)s | %(message)s"))
    access.addHandler(handler)
    loggers = {
        None: root,
        "uvicorn": logging.Logger("uvicorn"),
        "uvicorn.error": logging.Logger("uvicorn.error"),
        access.name: access,
    }
    monkeypatch.setattr(logging, "root", root)
    monkeypatch.setattr(
        logging, "getLogger", lambda name=None: loggers.setdefault(name, logging.Logger(str(name)))
    )

    configure_logging("INFO")
    formatter = handler.formatter
    configure_logging("INFO")
    access.warning("Request identifier %s", NIK)

    assert root.level == logging.INFO
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, MaskingFormatter)
    assert handler.formatter is formatter
    assert stream.getvalue() == "uvicorn.access | Request identifier ************1234\n"
