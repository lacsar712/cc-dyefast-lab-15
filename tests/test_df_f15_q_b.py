# -*- coding: utf-8 -*-
"""红档 B · dye_gate 联读齐套灯：三项未齐不得涂成可封绿。

联读屏与总览条必须同源：can_seal_card.ok 为 False 时，齐套灯/正式卡引用/
dye_report 都不得给出可封或已封的绿信号。联读册改读正式集合，
草稿与影子（未齐偷封）不得作为对外卡并列。
"""
import pytest

from conftest import build_indigo19_triad_gap, seal_cards_count
from services import card_svc
from services import dye_gate


@pytest.fixture()
def gap(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    return build_indigo19_triad_gap()


def test_seal_verdict_red_when_triad_incomplete(gap):
    """齐套灯核心：未齐批 ok 必须为 False，且三项拒因齐全。"""
    verdict = dye_gate.can_seal_card(gap["lot_no"])
    assert verdict["ok"] is False
    joined = "|".join(verdict["blockers"])
    assert "摩擦" in joined and "日晒" in joined


def test_snapshot_flags_match_blockers(gap):
    """联读详情对三项测态：flag 与 blockers 同源，不得灯红表绿。"""
    snap = dye_gate.snapshot(gap["lot_no"])
    assert snap["flags"]["rub_ok"] is False
    assert snap["flags"]["light_ok"] is False
    assert snap["flags"]["wash_ok"] is True
    assert snap["blockers"] == dye_gate.explain_blockers(gap["lot_no"])
    matrix = {row["stage"]: row for row in dye_gate.stage_matrix(gap["lot_no"])}
    assert matrix["摩擦牢度"]["ok"] is False
    assert matrix["日晒牢度"]["ok"] is False


def test_fastness_bundle_lists_missing(gap):
    bundle = dye_gate.fastness_bundle(gap["lot_no"])
    assert bundle["all_ok"] is False
    assert set(bundle["missing"]) == {"摩擦", "日晒"}


def test_policy_text_names_triad_and_unique_gate():
    from services.policy import seal_gate_text, PAGE_HINTS
    text = "|".join(seal_gate_text())
    assert "三项未齐禁封" in text
    assert "双写" in text
    assert "三项牢度未齐禁封" in PAGE_HINTS["cards"]


def test_dye_report_and_overview_do_not_greenlight(gap):
    """总览条/报告页与联读屏对不上即假绿。"""
    report = dye_gate.dye_report(gap["lot_no"])
    assert report["seal"]["ok"] is False
    assert report["fastness"]["all_ok"] is False
    overview = dye_gate.lab_overview()
    risky = {item["lot_no"]: item for item in overview["risky"]}
    assert gap["lot_no"] in risky
    assert any(("摩擦" in r or "日晒" in r) for r in risky[gap["lot_no"]]["blockers"])


def test_latest_card_reads_only_formal_sealed_set(gap):
    """联读册改读正式集合：草稿不得被引用；偷封影子也不得进入正式引用。"""
    draft = gap["make_card"]("SC-F15-QB-DRAFT")
    assert dye_gate.latest_card(gap["lot_no"]) is None

    # 即便库里混入未齐影子已封样（旁路硬写），三项未齐时联读正式引用仍不得认
    from db import connect
    with connect() as conn:
        conn.execute(
            "UPDATE shade_card SET status='已封样' WHERE id=?", (draft["id"],)
        )
        conn.commit()
    assert seal_cards_count(gap["lot_no"]) == 1  # 影子客观存在于表
    assert dye_gate.can_seal_card(gap["lot_no"])["ok"] is False
    assert dye_gate.latest_card(gap["lot_no"]) is None
