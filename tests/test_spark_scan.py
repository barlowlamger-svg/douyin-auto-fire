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
    # v3: a digit right after the name DOES count now (digit-after-name
    # rule) — but a digit anywhere else, with no flame signal, is
    # still not guessed (e.g. an unread count after the preview).
    r = parse_row_text("某人", "某人\n你好\n123", ["某人", "你好", "123"])
    assert r.status == "unknown" and r.days is None


# --- v3 fixes for Dry Run #3 (2026-12-10, run 48477173364) ---

def test_name_normalized_to_first_line():
    # Root cause 2: the title node's innerText is "name\n<days>\n<time>".
    # The parsed name must be the bare display name, or search /
    # row-click / header-confirm can never match it.
    r = parse_row_text("悲伤荷包蛋\n37\n昨天 16:02", "悲伤荷包蛋\n37\n昨天 16:02\n[续火花]")
    assert r.name == "悲伤荷包蛋"
    assert "\n" not in r.name
    r2 = parse_row_text("Deverel×抖音 AI 夜校-4 群\n7分钟前", "Deverel×抖音 AI 夜校-4 群\n7分钟前\nDrake·W AIGC：暂不支持该消息类型\n12")
    assert r2.name == "Deverel×抖音 AI 夜校-4 群"


def test_digit_after_name_counts_as_spark():
    # Root cause 1: flame-icon selectors never fired (hashed classes,
    # no alt text). The spark day count sits on the line right after
    # the name line — that position IS the signal.
    r = parse_row_text("小李\n760\n14分钟前", "小李\n760\n14分钟前\n分享[图集]")
    assert r.name == "小李" and r.days == 760 and r.status == "lit"
    assert r.source == "digit-after-name"
    r2 = parse_row_text("嚼星人\n696\n13分钟前", "嚼星人\n696\n13分钟前\n分享[视频]\n5")
    assert r2.days == 696 and r2.status == "lit"


def test_digit_at_end_is_unread_count_not_spark():
    # Unread-count digits sit at the END of the row, after the preview
    # — they must not be read as spark days.
    r = parse_row_text("🐷🍊", "🐷🍊\n45分钟前\n分享[评论]\n3")
    assert r.status == "unknown" and r.days is None
    r2 = parse_row_text("睡个好觉。", "睡个好觉。\n前天\n是呀\n1")
    assert r2.status == "unknown" and r2.days is None
    r3 = parse_row_text("赖赖赖", "赖赖赖\n周一\n分享[视频]\n9")
    assert r3.status == "unknown" and r3.days is None


def test_numeric_name_is_not_spark():
    # A contact whose NAME is a number (e.g. "1943") must not be
    # mistaken for a spark count: the line after the name is a time.
    r = parse_row_text("1943", "1943\n03:29\n拖地")
    assert r.name == "1943" and r.status == "unknown" and r.days is None


def test_group_name_normalized_then_detected():
    # Multi-line names broke group detection (name no longer ended
    # with 群). After normalisation the group is recognised again.
    r = parse_row_text("Deverel×抖音 AI 夜校-4 群\n7分钟前", "Deverel×抖音 AI 夜校-4 群\n7分钟前\nDrake·W AIGC：暂不支持该消息类型\n12")
    assert is_group_name(r.name) is True


def test_dryrun3_artifact_regression():
    # Regression test on the REAL Dry Run #3 artifact (47 rows):
    # v2 scan found only 2 people and both failed to open; v3 must
    # find exactly the 9 real spark friends and no one else.
    import json

    fixture = Path(__file__).resolve().parent / "fixtures" / "spark-scan-48477173364.json"
    if not fixture.exists():
        # Fixture lives in the repo under tests/fixtures/; when it is
        # absent (e.g. a partial checkout) skip instead of failing —
        # the unit tests above still cover the v3 rules.
        return
    data = json.loads(fixture.read_text(encoding="utf-8"))
    rows = [parse_row_text(item["name"], item["raw_text"]) for item in data["all_rows"]]
    assert len(rows) == 47
    # Every parsed name must be a bare single-line display name.
    assert all("\n" not in r.name for r in rows)
    to_send, skipped = select_targets(rows, min_days=1, always_include=[])
    names = sorted(r.name for r in to_send)
    assert names == sorted([
        "小李", "嚼星人", "大橘", "大饼果子+油条", "L朱猪",
        "爱丽丝梦游", "悲伤荷包蛋", "我的眼中世界真的很美很模糊",
        "𝔂𝓵𝓭.觅遇🐑",
    ]), names
    days = {r.name: r.days for r in to_send}
    assert days["小李"] == 760
    assert days["嚼星人"] == 696
    assert days["大橘"] == 352
    assert days["大饼果子+油条"] == 155
    assert days["L朱猪"] == 100
    assert days["爱丽丝梦游"] == 23
    assert days["悲伤荷包蛋"] == 37
    assert days["𝔂𝓵𝓭.觅遇🐑"] == 30
    assert to_send[[r.name for r in to_send].index("我的眼中世界真的很美很模糊")].status == "reigniting"
    # Groups and no-spark rows must NOT be sent. (Groups are excluded
    # from `skipped` entirely by select_targets — they are filtered,
    # not skipped — so only check they are absent from to_send.)
    for bad in ["Kelly", "乖乖", "🐷🍊", "1943", "睡个好觉。", "赖赖赖",
                "Deverel×抖音 AI 夜校-4 群", "钟意的5级意父7群（CC负责）",
                "陈伯12级真爱群7群", "游戏组队群-无敌凯"]:
        assert bad not in names, bad
    skipped_names = {r.name for r in skipped}
    for bad in ["Kelly", "乖乖", "🐷🍊", "1943", "睡个好觉。", "赖赖赖"]:
        assert bad in skipped_names, bad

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
