"""Input bounds shared by validation and the PostgreSQL models."""

MAX_MONEY = 999_999_999_999_999  # NUMERIC(15, 0)
MAX_TENOR_MONTHS = 600
MAX_DAYS_OVERDUE = 2_147_483_647  # PostgreSQL INTEGER
