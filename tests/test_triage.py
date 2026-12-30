import copy
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src.api import create_app
from src.audit import verify_chain
from src.export_gdot_log import build_log
from src.fetch_check import require_verified_snapshot
from src.rules import P1, P3, classify
from src.triage_engine import TriageEngine, load_nyc, run_batch

T0 = datetime(2026, 9, 14, 8, 0)
SIGNAL, LIGHT = "Traffic Signal Condition", "Street Light Condition"


def report(key, hours=0, kind=LIGHT, d1="Street Light Out", d2="", lat=40.7, lon=-74.0, **extra):
    return {"unique_key": key, "created_date": T0 + timedelta(hours=hours), "complaint_type": kind,
            "descriptor": d1, "descriptor_2": d2, "latitude": lat, "longitude": lon, **extra}


@pytest.mark.parametrize("kind,d1,d2,text", [
    (SIGNAL, "Controller", "Operating Improperly", ""),
    (SIGNAL, "Veh Signal Lamp", "Allout", ""),
    (SIGNAL, "Flashing Hazard", "", ""),
    (SIGNAL, "Post", "Down", ""),
    (SIGNAL, "Post", "Leaning", ""),
    (LIGHT, "Lamppost Knocked Down", "", ""),
    (LIGHT, "Lamppost Wire Exposed", "", ""),
    (LIGHT, "Street Light Out", "", "signal is flashing all red"),
    (SIGNAL, "", "", "light stuck on red"),
])
def test_hazards_are_p1(kind, d1, d2, text):
    assert classify(kind, d1, d2, text)[0] == P1


def test_routine_is_p3():
    assert classify(LIGHT, "Street Light Out")[0] == P3


def test_dedup_window_radius_and_closure():
    engine = TriageEngine()
    assert not engine.submit(report("a"), "t")["is_duplicate"]
    assert engine.submit(report("b", 1, lat=40.7001), "t")["is_duplicate"]        # ~11 m
    assert not engine.submit(report("c", 2, lat=40.701), "t")["is_duplicate"]     # ~110 m
    assert not engine.submit(report("d", 80), "t")["is_duplicate"]                # past 72 h
    engine.submit(report("e", 100, lat=41.0, closed_date=T0 + timedelta(hours=101)), "t")
    assert not engine.submit(report("f", 102, lat=41.0), "t")["is_duplicate"]     # recurrence


def test_later_hazard_escalates_ticket():
    engine = TriageEngine()
    engine.submit(report("a"), "t")
    entry = engine.submit(report("b", 1, d1="Lamppost Wire Exposed"), "t")
    assert entry["is_duplicate"] and entry["escalated_ticket"]
    assert engine.tickets[0].priority == P1


def test_audit_chain_detects_tampering():
    engine = TriageEngine()
    for i in range(3):
        engine.submit(report(str(i), i), "t")
    entries, head = engine.audit.entries, engine.audit.head
    assert verify_chain(entries, head)
    edited = copy.deepcopy(entries)
    edited[1]["ticket_priority"] = "P1"
    assert not verify_chain(edited)
    assert not verify_chain(entries[:1] + entries[2:])
    assert not verify_chain(entries[:-1], head)


def test_api(tmp_path):
    client = TestClient(create_app(tmp_path / "log.jsonl"))
    body = {"unique_key": "x1", "created_date": "2026-09-14T08:00:00", "complaint_type": SIGNAL,
            "description": "dark signal, call Jane 555-0100"}
    created = client.post("/tickets", json=body)
    assert created.status_code == 201 and created.json()["ticket_priority"] == P1
    assert client.post("/tickets", json=body).status_code == 409
    assert client.post("/tickets", json={**body, "caller_name": "x"}).status_code == 422
    assert client.get("/audit").json()["total"] == 1
    assert client.get("/audit/verify").json()["valid"]
    assert "555-0100" not in (tmp_path / "log.jsonl").read_text()


def test_snapshot_invariants():
    require_verified_snapshot()
    _, decisions, tickets = run_batch(load_nyc(), "t")
    priority = dict(zip(tickets["ticket_id"], tickets["priority"]))
    assert all(priority[t] == P1 for t in
               decisions.loc[decisions["report_priority"] == P1, "ticket_id"])
    assert tickets["n_reports"].sum() == len(decisions)
    log = build_log(tickets)
    assert log["report_date"].nunique() == 5
    assert (log["local_adjustment_action"] == "").all()
