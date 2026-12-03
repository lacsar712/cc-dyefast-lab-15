# -*- coding: utf-8 -*-
"""race_df_triad_15 · 双会话抢封样并发脚本。

两名单独连接（模拟两名联读员）同时对同一批号点封样：
  场景甲：LOT-靛青19 三项未齐 —— 两端必须双拒，正式已封样零增；
  场景乙：齐套批 —— 只允许一端成功，同批已封样不得双写。

用法（隔离目录、隔离解释器，避免 cwd 注入）：
  python -I race_df_triad_15.py --backend /workspace/backend --data-dir /tmp/df-race-15
退出码 0 表示并发不变量全部成立。
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import traceback


def load_backend(backend_dir: str, data_dir: str):
    os.environ["DYEFAST_DATA"] = data_dir
    sys.path.insert(0, backend_dir)
    from db import connect, ensure_db  # noqa: E402
    from seed import seed_data  # noqa: E402
    from services import card_svc  # noqa: E402
    from services import dye_gate  # noqa: E402
    ensure_db()
    seed_data()
    return connect, card_svc, dye_gate


def build_gap(connect, dye_gate):
    lot = "LOT-靛青19"
    with connect() as conn:
        conn.execute("UPDATE pad_run SET status='已落布' WHERE lot_no=?", (lot,))
        conn.execute(
            "INSERT INTO delta_grade(grade_no,lot_no,de_cmc,rank,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("DG-19", lot, 0.5, "A级", "已判", "race", "t", "ts", "ts"),
        )
        conn.execute(
            "INSERT INTO wash_fast(test_no,lot_no,grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("WS-19", lot, 4.0, "达标", "race", "t", "ts", "ts"),
        )
        conn.commit()
    assert dye_gate.can_seal_card(lot)["ok"] is False
    return lot


def build_ready(connect, dye_gate):
    lot = "LOT-RACE-READY"
    ts = "ts"
    with connect() as conn:
        conn.execute(
            "INSERT INTO cloth_lot(lot_no,fabric,gsm,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (lot, "纯棉平纹", 160.0, "已点收", "race", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO dye_recipe(recipe_no,lot_no,dye_code,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("RC-RR", lot, "DYE-RR", "定方", "race", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO pad_run(run_no,lot_no,recipe_no,speed_mpm,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("PAD-RR", lot, "RC-RR", 26.0, "已落布", "race", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO wash_fast(test_no,lot_no,grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("WS-RR", lot, 4.0, "达标", "race", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO rub_fast(test_no,lot_no,dry_grade,wet_grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("RB-RR", lot, 4.0, 3.5, "达标", "race", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO light_fast(test_no,lot_no,hours,grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("LT-RR", lot, 20.0, 4.0, "达标", "race", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO delta_grade(grade_no,lot_no,de_cmc,rank,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("DG-RR", lot, 0.4, "A级", "已判", "race", "t", ts, ts),
        )
        conn.commit()
    assert dye_gate.can_seal_card(lot)["ok"] is True
    return lot


def race_once(card_svc, connect, lot: str, card_nos: list[str], rounds: int = 20) -> dict:
    outcomes = {"ok": 0, "reject": 0, "errors": []}
    cards = [
        card_svc.create_item(
            {"card_no": f"{card_nos[0]}-{i}", "lot_no": lot, "grade_no": "DG", "status": "草稿色卡"},
            "t",
        )
        for i in range(rounds)
    ] + [
        card_svc.create_item(
            {"card_no": f"{card_nos[1]}-{i}", "lot_no": lot, "grade_no": "DG", "status": "草稿色卡"},
            "t",
        )
        for i in range(rounds)
    ]
    barrier = threading.Barrier(min(2, len(cards)))

    def worker(card_id: int, actor: str) -> None:
        barrier.wait()
        try:
            card_svc.seal_card(card_id, actor)
            outcomes["ok"] += 1
        except (ValueError, RuntimeError) as exc:
            # ValueError=三项门禁/同批双写拒回；RuntimeError=旁锁争用拒回，均为合规拒绝
            outcomes["reject"] += 1
            outcomes["errors"].append(str(exc))
        except Exception as exc:  # noqa: BLE001
            outcomes["errors"].append(f"UNEXPECTED {type(exc).__name__}: {exc}")

    threads = []
    for i in range(rounds):
        t1 = threading.Thread(target=worker, args=(cards[i]["id"], "联读员甲"))
        t2 = threading.Thread(target=worker, args=(cards[rounds + i]["id"], "联读员乙"))
        threads.extend((t1, t2))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with connect() as conn:
        sealed = int(conn.execute(
            "SELECT COUNT(*) AS c FROM shade_card WHERE lot_no=? AND status='已封样'", (lot,)
        ).fetchone()["c"])
    outcomes["sealed_rows"] = sealed
    return outcomes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default="/workspace/backend")
    parser.add_argument("--data-dir", default="/tmp/df-race-15")
    args = parser.parse_args()

    connect, card_svc, dye_gate = load_backend(args.backend, args.data_dir)
    failures: list[str] = []

    gap_lot = build_gap(connect, dye_gate)
    gap = race_once(card_svc, connect, gap_lot, ["SC-RG-A", "SC-RG-B"])
    print(f"[甲·三项未齐] 成功={gap['ok']} 拒回={gap['reject']} 已封样行数={gap['sealed_rows']}")
    if gap["ok"] != 0 or gap["sealed_rows"] != 0:
        failures.append("未齐批并发抢封出现成功封样（双成）")
    if gap["reject"] == 0:
        failures.append("未齐批抢封未产生任何拒因")

    ready_lot = build_ready(connect, dye_gate)
    ready = race_once(card_svc, connect, ready_lot, ["SC-RR-A", "SC-RR-B"])
    print(f"[乙·齐套批]   成功={ready['ok']} 拒回={ready['reject']} 已封样行数={ready['sealed_rows']}")
    if ready["sealed_rows"] != 1 or ready["ok"] != 1:
        failures.append("齐套批并发封样未保持唯一赢家（双写或零封）")

    unexpected = [e for e in (gap["errors"] + ready["errors"]) if e.startswith("UNEXPECTED")]
    if unexpected:
        failures.append("出现非预期异常：" + " | ".join(unexpected[:3]))

    if failures:
        print("RACE FAILED:")
        for f in failures:
            print(" -", f)
        return 1
    print("RACE PASSED: 未齐双拒零增、齐套单一赢家、同批无双写")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        raise SystemExit(2)
