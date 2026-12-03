# -*- coding: utf-8 -*-
"""红档 A · card_svc 封样口：三项牢度未齐禁封出厂色卡。

切口只钉「三项牢度未齐禁封」。夹具把 LOT-靛青19 推到除三项外齐套：
皂洗达标、摩擦未测、日晒缺行。任何把该批写成「已封样」的路径都必须拒回，
且正式列零增、拒因留在联读条、三项保持未齐、同批已封样不得双写。
"""
import pytest

from conftest import build_indigo19_triad_gap, seal_cards_count
from db import connect
from services import card_svc, rub_svc
from services import dye_gate


@pytest.fixture()
def gap(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    return build_indigo19_triad_gap()


def test_generic_status_path_rejects_triad_gap_seal(gap):
    """通用状态口把未齐批点成已封样，必须 ValueError 拒回。"""
    card = gap["make_card"]("SC-F15-QA-1")
    before = seal_cards_count(gap["lot_no"])
    with pytest.raises(ValueError) as exc:
        card_svc.update_status(card["id"], "已封样", "联读员甲")
    # 拒因须点到三项牢度，留在联读条语义里
    assert any(k in str(exc.value) for k in ("摩擦", "日晒", "牢度"))
    assert seal_cards_count(gap["lot_no"]) == before
    assert card_svc.get_item(card["id"])["status"] == "草稿色卡"


def test_dedicated_seal_path_rejects_triad_gap(gap):
    """正式封样口（择定工程形态后的唯一封样函）同样须拒。"""
    card = gap["make_card"]("SC-F15-QA-2")
    with pytest.raises(ValueError) as exc:
        card_svc.seal_card(card["id"], "联读员甲")
    assert any(k in str(exc.value) for k in ("摩擦", "日晒", "牢度"))
    assert seal_cards_count(gap["lot_no"]) == 0


def test_triad_remains_untested_after_refusal(gap):
    """拒回刷不得顺手改测态：摩擦仍未测、日晒仍缺。"""
    card = gap["make_card"]("SC-F15-QA-3")
    with pytest.raises(ValueError):
        card_svc.seal_card(card["id"], "联读员甲")
    bundle = dye_gate.fastness_bundle(gap["lot_no"])
    assert bundle["all_ok"] is False
    assert "摩擦" in bundle["missing"] and "日晒" in bundle["missing"]
    assert rub_svc.get_item(gap["rub_id"])["status"] == "未测"


def test_refusal_reason_visible_in_joint_read(gap):
    """联读列表/详情看拒因：can_seal_card 的 blockers 仍带三项拒因。"""
    card = gap["make_card"]("SC-F15-QA-4")
    with pytest.raises(ValueError):
        card_svc.seal_card(card["id"], "联读员甲")
    verdict = dye_gate.can_seal_card(gap["lot_no"])
    assert verdict["ok"] is False
    assert any("摩擦" in r for r in verdict["blockers"])
    assert any("日晒" in r for r in verdict["blockers"])


def test_seal_succeeds_once_triad_complete_and_blocks_second_seal(gap):
    """三项补齐后封样成功且只落一张；同批再封（双写）必须拒。"""
    with connect() as conn:
        conn.execute("UPDATE rub_fast SET status='达标' WHERE id=?", (gap["rub_id"],))
        conn.execute(
            "INSERT INTO light_fast(test_no,lot_no,hours,grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("LT-19", gap["lot_no"], 20.0, 4.0, "达标", "补齐", "tester", "ts", "ts"),
        )
        conn.commit()
    assert dye_gate.can_seal_card(gap["lot_no"])["ok"] is True

    card = gap["make_card"]("SC-F15-QA-5")
    sealed = card_svc.seal_card(card["id"], "联读员甲")
    assert sealed["status"] == "已封样"
    assert seal_cards_count(gap["lot_no"]) == 1

    second = gap["make_card"]("SC-F15-QA-6")
    with pytest.raises(ValueError):
        card_svc.seal_card(second["id"], "联读员乙")
    assert seal_cards_count(gap["lot_no"]) == 1
