import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.spark_scan import is_group_name, parse_row_text, select_targets


def test_days_text():
    r = parse_row_text("小李", "小李\n759\n火花\n你好")
    assert r.days == 759 and r.status == "lit"

def test_days_with_tian():
    r = parse_row_text("爱丽丝梦游", "爱丽丝梦游\n23天\n🔥")
    assert r.days == 23 and r.status == "lit"

def test_reigniting():
    r = parse_row_text("我的眼中世界真的很美很模糊", "我的眼中世界真的很美很模糊\n重燃中 1/3\n火花")
    assert r.status == "reigniting"

def test_broken():
    r = parse_row_text("某人", "某人\n待重燃\n火花断了")
    assert r.status == "broken"

def test_digit_child_with_flame():
    r = parse_row_text("大橘", "大橘\n351", ["大橘", "351", "火花"])
    assert r.days == 351 and r.status == "lit"

def test_digit_child_no_flame_not_guessed():
    r = parse_row_text("某人", "某人\n123", ["某人", "123"])
    assert r.status == "unknown" and r.days is None

def test_group_skipped():
    assert is_group_name("陈伯12级真爱群7群") is True
    assert is_group_name("测试(7)") is True
    assert is_group_name("小李") is False

def test_newcomer_min_days_3():
    # Superseded by the 2026-12-10 "has spark" rule (min_days=1):
    # kept as a threshold check — 3 days still passes at min_days=1.
    rows = [
        parse_row_text("新人3天", "新人3天\n3\n火花"),
        parse_row_text("新人2天", "新人2天\n2\n火花"),
    ]
    to_send, _ = select_targets(rows, min_days=3, always_include=[])
    names = [r.name for r in to_send]
    assert "新人3天" in names
    assert "新人2天" not in names


def test_newcomer_has_spark_rule():
    # User rule 2026-12-10: 有火花就发，没有就不发 (min_days=1).
    rows = [
        parse_row_text("新人1天", "新人1天\n1\n火花"),
        parse_row_text("没火花的人", "没火花的人\n你好"),
    ]
    to_send, skipped = select_targets(rows, min_days=1, always_include=[])
    names = [r.name for r in to_send]
    assert "新人1天" in names
    assert "没火花的人" not in names


def test_auto_only_no_fixed_list():
    # User rule 2026-12-10: 取消固定名单 — only scanned spark rows send.
    rows = [
        parse_row_text("有火花的人", "有火花的人\n5\n火花"),
        parse_row_text("没火花的人", "没火花的人\n你好"),
    ]
    to_send, _ = select_targets(rows, min_days=1, always_include=[])
    assert [r.name for r in to_send] == ["有火花的人"]


def test_icon_only_spark_counts():
    # Spark icon with no readable number still counts (any colour).
    r = parse_row_text("水滴的人", "水滴的人\n你好\n火花")
    assert r.status == "lit" and r.reason == "有火花图标"


def test_fixed_list_not_rechecked():
    # User rule 2026-12-10: fixed list is sent without re-checking scan.
    # Even when the scan row says unknown / no badge, it is still sent.
    rows = [parse_row_text("小李", "小李\n你好")]
    to_send, _ = select_targets(rows, min_days=3, always_include=["小李"])
    assert [r.name for r in to_send] == ["小李"]
    assert to_send[0].reason == "固定名单"


def test_select_targets_min_days_and_always_include():
    rows = [
        parse_row_text("小李", "小李\n759\n火花"),
        parse_row_text("新人A", "新人A\n15\n火花"),
        parse_row_text("新人B", "新人B\n5\n火花"),
        parse_row_text("断了的人", "断了的人\n待重燃"),
        parse_row_text("陈伯12级真爱群7群", "陈伯12级真爱群7群\n100\n火花"),
    ]
    to_send, skipped = select_targets(
        rows, min_days=10, always_include=["小李", "𝔂𝓵𝓭.觅遇🐑"], exclude=[]
    )
    names = [r.name for r in to_send]
    assert "小李" in names
    assert "新人A" in names
    assert "新人B" not in names
    assert "断了的人" in names
    assert "𝔂𝓵𝓭.觅遇🐑" in names  # always-include even when not scanned
    assert "陈伯12级真爱群7群" not in names
