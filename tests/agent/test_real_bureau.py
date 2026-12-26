"""The agent with the real bureau of feature 002: one profile of every category."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace

import pytest

from app.agent.ai_client import AiReply
from app.agent.bureau import Bureau, connect_bureau
from app.agent.worker import review_next_application
from app.settings import Settings
from mcp_bureau.lookup import BureauLookup, load_profiles
from mcp_bureau.server import build_server
from tests.agent.conftest import Harness
from tests.agent.fakes import ScriptedAi, client_for, gather_facts, submit


@asynccontextmanager
async def real_bureau(settings: Settings) -> AsyncIterator[Bureau]:
    timeout = settings.bureau_timeout_seconds
    client = client_for(build_server(BureauLookup(load_profiles())), timeout)
    async with connect_bureau(client, timeout) as bureau:
        yield bureau


class CarefulAi(ScriptedAi):
    """Uses every tool and then recommends what the tool results say, as the instructions ask."""

    def __init__(self) -> None:
        super().__init__(*gather_facts(), self._recommend)

    async def _recommend(self) -> AiReply:
        results = {
            message["name"]: json.loads(message["content"])
            for message in self.requests[-1]
            if message["role"] == "tool"
        }
        identity = results["verify_identity"]["result"]
        outcome = results["evaluate_policy"]["data"]["outcome"]
        if identity == "identity_mismatch" or outcome == "failed":
            return submit("reject")
        if identity == "match" and outcome == "passed":
            return submit("approve")
        return submit("refer_to_human")


@pytest.mark.parametrize(
    ("number", "name", "decision", "outcome", "identity"),
    [
        (1, "Contoh Riwayat Kuat", "approve", "passed", "match"),
        (2, "Contoh Riwayat Tipis", "refer_to_human", "incomplete", "match"),
        (3, "Contoh Tunggakan Lampau", "approve", "passed", "match"),
        (4, "Contoh Tunggakan Berjalan", "reject", "failed", "match"),
        (5, "Contoh Gangguan Layanan", "refer_to_human", "incomplete", "not_confirmed"),
        (6, "Contoh Respons Lambat", "refer_to_human", "incomplete", "not_confirmed"),
        (23, "Contoh Cicilan Tinggi Satu", "reject", "failed", "match"),
        (27, "Contoh Batas Skor Bawah", "reject", "failed", "match"),
        (28, "Contoh Batas Skor Tepat", "approve", "passed", "match"),
        (29, "Contoh Batas Hari Tepat", "approve", "passed", "match"),
        (30, "Contoh Batas Hari Lewat", "reject", "failed", "match"),
        (1, "Nama Orang Lain", "reject", "incomplete", "mismatch"),
        (99, "Tidak Terdaftar", "refer_to_human", "incomplete", "not_confirmed"),
    ],
)
def test_every_category_of_the_catalog(
    agent: Harness, number: int, name: str, decision: str, outcome: str, identity: str
) -> None:
    application_id = agent.submit(nik=f"{number:016d}", full_name=name)
    services = agent.services(CarefulAi(), bureau_timeout_seconds=0.5)
    assert review_next_application(replace(services, open_bureau=real_bureau))
    recommendation = agent.load(application_id).recommendation
    assert (recommendation.decision, recommendation.source) == (decision, "ai")
    assert recommendation.final_check.outcome == outcome
    assert recommendation.final_check.identity_result == identity
