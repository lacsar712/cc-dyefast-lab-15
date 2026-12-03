# -*- coding: utf-8 -*-
"""pytest 公共基建：在任何 backend 模块 import 前指定可写数据目录。

业务测试仍可通过 monkeypatch.setenv("DYEFAST_DATA", ...) 覆盖；
db.connect 惰性解析环境变量，因此此处的默认值不会锁死路径。
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

os.environ.setdefault("DYEFAST_DATA", tempfile.mkdtemp(prefix="dyefast-f15-"))

INDIGO19 = "LOT-靛青19"


def build_indigo19_triad_gap():
    """把 LOT-靛青19 推到「除三项牢度外齐套、三项仍未齐」的切口状态。

    seed 中该批：坯布已点收、配方定方、轧染轧染中、摩擦未测、皂洗缺、日晒缺、色差缺。
    处理后：轧染已落布、色差已判 A 级、皂洗达标；摩擦维持未测、日晒仍缺行。
    此时封样阻断只剩三项牢度，切口专一。
    """
    from db import connect, now_iso
    from seed import seed_data
    from services import pad_svc, wash_svc, grade_svc, card_svc
    from services import dye_gate

    seed_data()
    ts = now_iso()
    with connect() as conn:
        pad = conn.execute(
            "SELECT * FROM pad_run WHERE lot_no=? ORDER BY id DESC LIMIT 1", (INDIGO19,)
        ).fetchone()
        rub = conn.execute(
            "SELECT * FROM rub_fast WHERE lot_no=? ORDER BY id DESC LIMIT 1", (INDIGO19,)
        ).fetchone()
        conn.execute("UPDATE pad_run SET status='已落布' WHERE id=?", (pad["id"],))
        conn.execute(
            "INSERT INTO delta_grade(grade_no,lot_no,de_cmc,rank,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("DG-19", INDIGO19, 0.5, "A级", "已判", "切口夹具", "tester", ts, ts),
        )
        conn.execute(
            "INSERT INTO wash_fast(test_no,lot_no,grade,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("WS-19", INDIGO19, 4.0, "达标", "切口夹具", "tester", ts, ts),
        )
        conn.commit()
        rub_id = rub["id"]
    # 三项保持未齐：rub 仍「未测」、light 仍缺行
    assert dye_gate.fastness_bundle(INDIGO19)["all_ok"] is False
    return {
        "lot_no": INDIGO19,
        "rub_id": rub_id,
        "grade_no": "DG-19",
        "make_card": lambda card_no: card_svc.create_item(
            {"card_no": card_no, "lot_no": INDIGO19, "grade_no": "DG-19", "status": "草稿色卡"},
            "tester",
        ),
    }


def seal_cards_count(lot_no: str) -> int:
    from db import connect
    with connect() as conn:
        return int(conn.execute(
            "SELECT COUNT(*) AS c FROM shade_card WHERE lot_no=? AND status='已封样'",
            (lot_no,),
        ).fetchone()["c"])


def build_sealable_lot(lot_no: str = "LOT-F15-READY01") -> str:
    """造一条八工序齐套、且尚无已封样卡的可封样批号，供状态策略类测试使用。"""
    from db import connect, now_iso
    from services import dye_gate

    ts = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO cloth_lot(lot_no,fabric,gsm,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (lot_no, "纯棉平纹", 160.0, "已点收", "齐套夹具", "tester", ts, ts),
        )
        conn.execute(
            "INSERT INTO dye_recipe(recipe_no,lot_no,dye_code,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("RC-R1", lot_no, "DYE-R1", "定方", "齐套夹具", "tester", ts, ts),
        )
        conn.execute(
            "INSERT INTO pad_run(run_no,lot_no,recipe_no,speed_mpm,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("PAD-R1", lot_no, "RC-R1", 26.0, "已落布", "齐套夹具", "tester", ts, ts),
        )
        for sql, args in (
            ("INSERT INTO wash_fast(test_no,lot_no,grade,status,note,actor,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
             ("WS-R1", lot_no, 4.0, "达标", "齐套夹具", "tester", ts, ts)),
            ("INSERT INTO rub_fast(test_no,lot_no,dry_grade,wet_grade,status,note,actor,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
             ("RB-R1", lot_no, 4.0, 3.5, "达标", "齐套夹具", "tester", ts, ts)),
            ("INSERT INTO light_fast(test_no,lot_no,hours,grade,status,note,actor,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
             ("LT-R1", lot_no, 20.0, 4.0, "达标", "齐套夹具", "tester", ts, ts)),
            ("INSERT INTO delta_grade(grade_no,lot_no,de_cmc,rank,status,note,actor,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
             ("DG-R1", lot_no, 0.4, "A级", "已判", "齐套夹具", "tester", ts, ts)),
        ):
            conn.execute(sql, args)
        conn.commit()
    assert dye_gate.can_seal_card(lot_no)["ok"] is True
    return lot_no
