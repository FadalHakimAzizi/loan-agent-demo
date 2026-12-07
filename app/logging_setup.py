"""Mask applicant identifiers at the point where log records become text."""

import logging

from app.domain.masking import mask_text


class MaskingFormatter(logging.Formatter):
    def __init__(
        self, fmt: str | None = None, *, existing: logging.Formatter | None = None
    ) -> None:
        super().__init__(fmt)
        self._existing = existing

    def format(self, record: logging.LogRecord) -> str:
        text = self._existing.format(record) if self._existing else super().format(record)
        return mask_text(text)


def configure_logging(level: str) -> None:
    """Keep current handlers and mask the final text they write, including tracebacks."""
    logging.basicConfig(level=level, format="%(levelname)s %(name)s %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    # Uvicorn's error and access logs can use handlers that bypass the root logger.
    for logger in (
        root,
        logging.getLogger("uvicorn"),
        logging.getLogger("uvicorn.error"),
        logging.getLogger("uvicorn.access"),
    ):
        for handler in logger.handlers:
            if not isinstance(handler.formatter, MaskingFormatter):
                handler.setFormatter(MaskingFormatter(existing=handler.formatter))
