"""The file with random secrets for the demo on a laptop (specs/007, quickstart)."""

import json
from pathlib import Path

import pytest

from app.settings import Settings
from deploy.demo_env import main


def read(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if not line.startswith("#"))


def test_the_public_demo_accepts_the_generated_secrets(tmp_path: Path):
    path = tmp_path / "demo.env"
    assert main(path) == 0
    values = read(path)
    # Compose removes the quotes around the JSON.
    officer_keys = values["OFFICER_KEYS"].removeprefix("'").removesuffix("'")
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://unused",
        public_demo=True,
        redis_url="redis://unused",
        session_secret=values["SESSION_SECRET"],
        officer_keys=json.loads(officer_keys),
        agent_max_runs=1,
    )
    assert sorted(settings.officer_keys) == ["officer-a", "officer-b"]
    assert len(values["BUREAU_ACCESS_KEY"]) >= 32
    assert len(values["POSTGRES_PASSWORD"]) >= 32
    assert values["GROQ_API_KEY"] == ""


def test_an_existing_file_is_never_changed(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    path = tmp_path / "demo.env"
    path.write_text("GROQ_API_KEY=mine", encoding="utf-8")
    assert main(path) == 0
    assert path.read_text(encoding="utf-8") == "GROQ_API_KEY=mine"
    assert "was not changed" in capsys.readouterr().out


def test_every_file_gets_its_own_secrets(tmp_path: Path):
    main(tmp_path / "one")
    main(tmp_path / "two")
    one, two = read(tmp_path / "one"), read(tmp_path / "two")
    secret_names = ["POSTGRES_PASSWORD", "SESSION_SECRET", "BUREAU_ACCESS_KEY", "OFFICER_KEYS"]
    assert all(one[name] != two[name] for name in secret_names)
