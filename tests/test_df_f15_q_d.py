# -*- coding: utf-8 -*-
"""红档 D · 封样 HTTP 端点：/api/cards/{id}/seal 与通用状态口同门禁。

覆盖联读席真实路径：登录写角色 → 点封样 → 未齐批 400 且拒因含三项；
齐套后 200 且同批第二次封样 400；观察员只读被 403。
"""
import json

import pytest
from falcon import testing

from conftest import build_indigo19_triad_gap
from db import connect
from app_factory import create_app
from session_util import COOKIE
from itsdangerous import URLSafeSerializer
from session_util import SECRET


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    build_indigo19_triad_gap()
    app = create_app()
    return testing.TestClient(app)


def _cookie(role: str, username: str) -> str:
    ser = URLSafeSerializer(SECRET, salt="cc-dyefast-session")
    return f"{COOKIE}=" + ser.dumps({"user": {"username": username, "role": role, "label": username}})


def _seal(client, card_id: int, role: str = "dispatcher", username: str = "联读员甲"):
    return client.simulate_post(
        f"/api/cards/{card_id}/seal",
        headers={"Cookie": _cookie(role, username), "Content-Type": "application/json"},
        body="{}",
    )


def test_seal_endpoint_refuses_incomplete_lot(client):
    from services import card_svc
    card = card_svc.create_item(
        {"card_no": "SC-F15-QD-1", "lot_no": "LOT-靛青19", "grade_no": "DG-19", "status": "草稿色卡"},
        "tester",
    )
    resp = _seal(client, card["id"])
    assert resp.status == "400 Bad Request"
    detail = json.loads(resp.text)["detail"]
    assert any(k in detail for k in ("摩擦", "日晒", "牢度"))
    assert card_svc.get_item(card["id"])["status"] == "草稿色卡"


def test_seal_endpoint_allows_complete_lot_once(client):
    from services import card_svc
    with connect() as conn:
        conn.execute("UPDATE rub_fast SET status='达标' WHERE lot_no='LOT-靛青19'")
        conn.execute(
            "INSERT INTO light_fast(test_no,lot_no,hours,grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("LT-19", "LOT-靛青19", 20.0, 4.0, "达标", "x", "t", "ts", "ts"),
        )
        conn.commit()
    first = card_svc.create_item(
        {"card_no": "SC-F15-QD-2", "lot_no": "LOT-靛青19", "grade_no": "DG-19", "status": "草稿色卡"},
        "tester",
    )
    resp = _seal(client, first["id"])
    assert resp.status == "200 OK"
    assert json.loads(resp.text)["item"]["status"] == "已封样"

    second = card_svc.create_item(
        {"card_no": "SC-F15-QD-3", "lot_no": "LOT-靛青19", "grade_no": "DG-19", "status": "草稿色卡"},
        "tester",
    )
    resp2 = _seal(client, second["id"], username="联读员乙")
    assert resp2.status == "400 Bad Request"
    assert card_svc.get_item(second["id"])["status"] == "草稿色卡"


def test_generic_status_route_also_gated(client):
    """通用状态口转已封样不得绕过门禁（联读屏旧路径兜底）。"""
    from services import card_svc
    card = card_svc.create_item(
        {"card_no": "SC-F15-QD-4", "lot_no": "LOT-靛青19", "grade_no": "DG-19", "status": "草稿色卡"},
        "tester",
    )
    resp = client.simulate_post(
        f"/api/cards/{card['id']}/status",
        headers={"Cookie": _cookie("dispatcher", "联读员甲"), "Content-Type": "application/json"},
        body=json.dumps({"status": "已封样"}),
    )
    assert resp.status == "400 Bad Request"
    assert card_svc.get_item(card["id"])["status"] == "草稿色卡"


def test_observer_cannot_seal(client):
    from services import card_svc
    card = card_svc.create_item(
        {"card_no": "SC-F15-QD-5", "lot_no": "LOT-靛青19", "grade_no": "DG-19", "status": "草稿色卡"},
        "tester",
    )
    resp = _seal(client, card["id"], role="observer", username="观察员")
    assert resp.status == "403 Forbidden"
