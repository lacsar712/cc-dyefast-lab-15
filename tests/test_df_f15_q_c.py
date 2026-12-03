# -*- coding: utf-8 -*-
"""红档 C · wash_svc 皂洗旁锁：同批封样并发不得双落。

两名联读员同时抢同一批的封样：未齐批两端都必须被三项门禁拒回（零已封样）；
齐套批也只能有一端成功，同批已封样不得双写。串行化由 wash_svc 提供的
皂洗旁锁（SQLite 锁表，进程/线程互斥）保证，card_svc 封样函强制过锁。
"""
import threading

import pytest

from conftest import build_indigo19_triad_gap, seal_cards_count
from db import connect
from services import card_svc, wash_svc
from services import dye_gate


@pytest.fixture()
def gap(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    return build_indigo19_triad_gap()


def test_wash_lock_serializes_same_lot(gap):
    """旁锁原语：同批号第二把锁必须失败，释放后可再取。"""
    lot = gap["lot_no"]
    with wash_svc.lot_seal_lock(lot, "联读员甲"):
        with pytest.raises(RuntimeError):
            with wash_svc.lot_seal_lock(lot, "联读员乙"):
                pass
    # 释放后可重新获取
    with wash_svc.lot_seal_lock(lot, "联读员甲"):
        pass


def test_concurrent_seal_on_incomplete_lot_double_refused(gap):
    """争用失败测：同一未齐批两端并发点封样，双拒、零已封样。"""
    lot = gap["lot_no"]
    card_a = gap["make_card"]("SC-F15-QC-A")
    card_b = gap["make_card"]("SC-F15-QC-B")
    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def worker(card_id: int, actor: str) -> None:
        barrier.wait()
        try:
            card_svc.seal_card(card_id, actor)
        except Exception as exc:  # noqa: BLE001 - 汇总两端拒因
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(card_a["id"], "联读员甲")),
        threading.Thread(target=worker, args=(card_b["id"], "联读员乙")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(errors) == 2
    assert seal_cards_count(lot) == 0
    assert dye_gate.can_seal_card(lot)["ok"] is False
    # 两张草稿都不得被偷偷改态
    assert card_svc.get_item(card_a["id"])["status"] == "草稿色卡"
    assert card_svc.get_item(card_b["id"])["status"] == "草稿色卡"


def test_concurrent_seal_on_complete_lot_single_winner(gap):
    """齐套后并发封样：只允许一端成功，同批已封样不得双写。"""
    lot = gap["lot_no"]
    with connect() as conn:
        conn.execute("UPDATE rub_fast SET status='达标' WHERE id=?", (gap["rub_id"],))
        conn.execute(
            "INSERT INTO light_fast(test_no,lot_no,hours,grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("LT-19", lot, 20.0, 4.0, "达标", "补齐", "tester", "ts", "ts"),
        )
        conn.commit()
    assert dye_gate.can_seal_card(lot)["ok"] is True

    card_a = gap["make_card"]("SC-F15-QC-C")
    card_b = gap["make_card"]("SC-F15-QC-D")
    winners: list[int] = []
    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def worker(card_id: int, actor: str) -> None:
        barrier.wait()
        try:
            card_svc.seal_card(card_id, actor)
            winners.append(card_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(card_a["id"], "联读员甲")),
        threading.Thread(target=worker, args=(card_b["id"], "联读员乙")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(winners) == 1
    assert len(errors) == 1
    assert seal_cards_count(lot) == 1


def test_lock_released_after_failed_gate(gap):
    """门禁拒回后旁锁必须释放，不污染下一次封样尝试。"""
    lot = gap["lot_no"]
    card = gap["make_card"]("SC-F15-QC-E")
    with pytest.raises(ValueError):
        card_svc.seal_card(card["id"], "联读员甲")
    # 锁已释放：旁锁原语可立即再取
    with wash_svc.lot_seal_lock(lot, "联读员甲"):
        pass
