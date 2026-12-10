"""Auto-detect spark targets from the Douyin web chat list.

Why this file exists
--------------------
User rule 2026-12-10 (final): NO fixed list. Every night the scanner
reads the chat list and sends to whoever HAS a spark badge beside
their chat, regardless of its colour (orange flame, grey droplet,
any colour). No spark badge -> no send.

This scanner runs *before* sending, on the same logged-in chat page:

1. Scroll the left conversation list to the bottom, collecting every
   1-to-1 row it can see (groups are skipped).
2. For each row, read its name + spark badge from the DOM.
3. Keep a row when it matches the user's rule:
   - it has a spark badge (any colour/icon: flame, droplet, …),
     with spark days >= ``min_days`` (default 1, i.e. any spark), OR
   - status is broken / reigniting: text contains 重燃 / 断 / 待重燃,
     or a progress like ``1/3`` / ``2/3``.
4. ``always_include`` is now empty by default (fixed list cancelled).
   If it is ever set again, those names are sent as-is without
   re-checking the scan.

Fragility, stated plainly
-------------------------
Douyin changes its web DOM often. The spark number is a small badge
next to the name; sometimes it is a plain number span, sometimes it is
inside an image/svg with no text at all. This parser therefore tries
several independent signals and logs the *full raw row text* for every
row into ``artifacts/spark-scan.json`` so a failed scan can be debugged
from the log instead of guessed at:

- a child element whose text is pure digits (``"759"``) *and* whose
  class / aria-label mentions spark / flame / fire / 火花, OR whose
  neighbour is a flame image;
- ``"<number>天"`` in the row text, e.g. ``"759天"``;
- ``"重燃中 1/3"`` / ``"1/3"`` / ``"断"`` / ``"待重燃"`` in the row text;
- a fallback: a pure-digit child element when the row also contains
  a flame emoji / 🔥 / 火花字样.

If none of those fire, the row is recorded as ``unknown`` and NOT
sent to — except when it is in ``always_include``. A row is never
sent to on a guessed number.

Groups are skipped when the name ends with 群, or matches
``Name(N)`` / ``Name（N）`` (member-count suffix, same rule as the
upstream search code).

Root causes found in Dry Run #3, 2026-12-10 (run 48477173364),
fixed in v3 — read before touching the matcher again:

1. The flame icon is NEVER matched by class/alt selectors.
   ``has_flame_img`` was False for all 47 scanned rows: Douyin
   renders the badge with hashed CSS-module class names and no alt
   text. The only row that matched ("悲伤荷包蛋") did so because
   its message preview "[续火花]" contains the substring "火花" —
   not because any icon was detected. The reliable signal is
   structural instead: in a row's innerText the spark day count
   sits on the line IMMEDIATELY after the name line, while
   unread-count digits sit at the END of the row (after the
   message preview). Verified against all 47 rows of the Dry Run #3
   artifact — the 9 real spark rows all have a pure-digit second
   line, and no other row does. See ``digit-after-name`` below.

2. The extracted "name" was NOT a bare name. The title element's
   innerText is "name\\n<days>\\n<time>" (e.g.
   "悲伤荷包蛋\\n37\\n昨天 16:02"), and that whole multi-line
   string became the search/open target — search can never match
   it, and the chat-header confirmation compares it against the
   bare header title, so even a clicked row could not confirm.
   The display name is always the FIRST line; ``parse_row_text``
   normalises to it, and the scan JS does the same. A secondary
   effect: group detection (name ends with 群) was broken on
   multi-line names; normalising fixes that too.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Pure parsing — unit-testable without a browser.
# ---------------------------------------------------------------------------

REIGNITING_RE = re.compile(r"重燃中\s*(\d+)\s*/\s*(\d+)")
PROGRESS_RE = re.compile(r"(?<![\d:])(\d+)\s*/\s*3(?![\d])")
DAYS_RE = re.compile(r"(\d+)\s*天")
GROUP_SUFFIX_RE = re.compile(r".+\s*[\(（]\s*\d+\s*[\)）]\s*$")
TIME_RE = re.compile(r"^\d{1,2}:\d{2}$")

BROKEN_KEYWORDS = ("重燃", "断火", "火花断", "待重燃", "续火花")
FLAME_KEYWORDS = ("火花", "🔥")


@dataclass
class SparkRow:
    name: str
    raw_text: str = ""
    days: int | None = None
    status: str = "unknown"  # lit | broken | reigniting | unknown
    reason: str = ""
    source: str = ""  # which signal matched, for debugging


def is_group_name(name: str) -> bool:
    name = (name or "").strip()
    if not name:
        return True
    if name.endswith("群"):
        return True
    return bool(GROUP_SUFFIX_RE.match(name))


def parse_row_text(name: str, raw_text: str, child_texts: list[str] | None = None) -> SparkRow:
    """Parse one conversation row from its visible text.

    ``child_texts`` is the list of each child element's text, in DOM
    order, when the JS extractor could supply it. ``raw_text`` is the
    row's full innerText as a fallback.
    """
    # Root cause 2 (Dry Run #3): the title element's innerText is
    # "name\n<days>\n<time>", NOT a bare name. Normalise to the first
    # non-empty line — the display name is always the first line.
    # Without this, search / row-click / header-confirm all compare
    # against a multi-line string and can never match, and group
    # detection (name ends with 群) breaks too.
    bare_lines = [(ln.strip()) for ln in (name or "").splitlines() if ln.strip()]
    bare_name = bare_lines[0] if bare_lines else ""
    row = SparkRow(name=bare_name, raw_text=raw_text or "")
    text = row.raw_text or ""
    children = [c.strip() for c in (child_texts or []) if c and c.strip()]

    # 1) Reigniting / broken first — it wins over a day count.
    m = REIGNITING_RE.search(text)
    if m:
        row.status = "reigniting"
        row.reason = f"重燃中 {m.group(1)}/{m.group(2)}"
        row.source = "reigniting-text"
        return row
    if any(k in text for k in ("待重燃", "火花断", "断火")):
        row.status = "broken"
        row.reason = "待重燃/断火"
        row.source = "broken-text"
        return row
    # "1/3" alone, without the word 重燃, is still a reignite progress
    # in Douyin's UI (1/3, 2/3, 3/3). Only accept it when the row also
    # mentions spark/flame, to avoid matching a date or a score.
    if PROGRESS_RE.search(text) and any(k in text for k in FLAME_KEYWORDS + ("重燃",)):
        row.status = "reigniting"
        row.reason = f"进度 {PROGRESS_RE.search(text).group(0)}"
        row.source = "progress-text"
        return row

    # 2) Structural rule — the v3 fix for Dry Run #3 (2026-12-10).
    # The spark day count sits on the line IMMEDIATELY after the name
    # line in the row's innerText; unread-count digits sit at the END
    # of the row, after the message preview. Verified against all 47
    # rows of the Dry Run #3 artifact: the 9 real spark rows all have
    # a pure-digit second line and no other row does (second lines
    # are times like "14分钟前" / "昨天 16:02" / "03:29" / "11/26").
    # This replaces the icon matching that never fired (see module
    # docstring): position, not class/alt, is the reliable signal.
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    try:
        name_idx = lines.index(bare_name)
    except ValueError:
        name_idx = 0
    if name_idx + 1 < len(lines):
        nxt = lines[name_idx + 1]
        if nxt.isdigit() and 1 <= int(nxt) <= 9999:
            row.days = int(nxt)
            row.status = "lit"
            row.reason = f"{row.days}天"
            row.source = "digit-after-name"
            return row

    # 3) Explicit "NN天".
    m = DAYS_RE.search(text)
    if m:
        row.days = int(m.group(1))
        row.status = "lit"
        row.reason = f"{row.days}天"
        row.source = "days-text"
        return row

    # 4) Pure-digit badge. Exclude clock times ("09:11") and
    # message-preview numbers by requiring digits only.
    # Sources: child elements when available, otherwise lines of the
    # raw row text. Flame may live in either source.
    # NOTE: a digit that is NOT right after the name (e.g. an unread
    # count at the end of the row) reaches here only when step 2 did
    # not fire — it is still NOT guessed without a flame signal.
    candidates = list(children)
    candidates += [line.strip() for line in text.splitlines() if line.strip()]
    pure_digits = [c for c in candidates if c.isdigit()]
    # Filter out implausible day counts (> 9999) — those are IDs, not days.
    pure_digits = [c for c in pure_digits if 1 <= int(c) <= 9999]
    if pure_digits:
        has_flame = any(k in text for k in FLAME_KEYWORDS) or any(
            k in c for c in children for k in FLAME_KEYWORDS
        )
        # The digit closest to a flame keyword in the child order wins.
        # Without child order info, take the largest plausible day count
        # that is not a clock time — spark days grow, preview counts don't.
        # In practice a row has at most one such badge.
        if has_flame:
            row.days = int(pure_digits[0])
            row.status = "lit"
            row.reason = f"{row.days}天"
            row.source = "digit-child+flame"
            return row
        # No flame marker at all: do NOT guess. Record the digit for the
        # debug log, but leave status unknown.
        row.reason = f"数字 {pure_digits[0]} 但无火焰标记，不推测"
        row.source = "digit-child-no-flame"
        return row

    # 5) Icon-only spark: the JS extractor appends a "\n火花" marker
    # when the row carries a spark icon (any colour) but no readable
    # number. That marker is a real badge, not a message preview, so
    # it counts as having a spark (user rule: 不管是什么颜色).
    if "\n火花" in text:
        row.status = "lit"
        row.reason = "有火花图标"
        row.source = "icon-only"
        return row

    # 6) "[续火花]" preview means the other side already sent today and
    # the spark is alive, but it carries no day count. Not enough alone.
    if "[续火花]" in text:
        row.reason = "有[续火花]但无天数，不推测"
        row.source = "续火花-preview"
        return row

    return row


def select_targets(
    rows: list[SparkRow],
    *,
    min_days: int = 1,
    include_broken: bool = True,
    include_reigniting: bool = True,
    always_include: list[str] | None = None,
    exclude: list[str] | None = None,
) -> tuple[list[SparkRow], list[SparkRow]]:
    """Split scanned rows into (to_send, skipped).

    Rules set by the user 2026-12-10:
    - Fixed list (``always_include``) is sent as-is, WITHOUT re-checking
      the scan. The scan result for those names is never consulted, so
      a missed badge can never drop a fixed friend.
    - New friends are only auto-added when they HAVE a spark:
      spark days >= ``min_days`` (default 1, i.e. any spark),
      or when broken / reigniting. No spark badge -> not sent.
      (User rule 2026-12-10: 有火花就发，没有就不发.)
    ``exclude`` wins over everything.
    """
    always = [n.strip() for n in (always_include or []) if n and n.strip()]
    excluded = {n.strip() for n in (exclude or []) if n and n.strip()}
    by_name = {r.name: r for r in rows if r.name and not is_group_name(r.name)}

    to_send: list[SparkRow] = []
    seen: set[str] = set()

    def _add(row: SparkRow, reason: str) -> None:
        if row.name in excluded or row.name in seen:
            return
        seen.add(row.name)
        # Copy so the caller's reason is not mutated.
        to_send.append(SparkRow(
            name=row.name, raw_text=row.raw_text, days=row.days,
            status=row.status, reason=reason, source=row.source,
        ))

    # 1) Always-include first, in the user's order — stable ordering.
    # Fixed list is NOT re-checked against the scan (user rule
    # 2026-12-10: 固定名单不用再次检索). Add purely from the list.
    for name in always:
        if name in excluded:
            continue
        _add(SparkRow(name=name, status="unknown",
                      reason="固定名单，不检索直接发送",
                      source="always-include"), "固定名单")

    # 2) Auto-detected new friends.
    for row in rows:
        if not row.name or is_group_name(row.name):
            continue
        if row.name in seen or row.name in excluded:
            continue
        if row.status == "lit" and row.days is not None and row.days >= min_days:
            _add(row, f"{row.days}天 ≥ {min_days}天")
        elif row.status == "broken" and include_broken:
            _add(row, row.reason or "火花断了")
        elif row.status == "reigniting" and include_reigniting:
            _add(row, row.reason or "重燃中")

    skipped = [r for r in rows if r.name and r.name not in seen and not is_group_name(r.name)]
    return to_send, skipped


# ---------------------------------------------------------------------------
# Browser part — runs on the already-logged-in chat page.
# ---------------------------------------------------------------------------

SCAN_JS = r"""
() => {
  const rowSels = [
    '[data-e2e="conversation-item"]',
    '[class*="conversationConversationItem"]',
    '[class*="ConversationItem"]',
  ];
  let rows = [];
  for (const sel of rowSels) {
    const found = [...document.querySelectorAll(sel)];
    // Keep only leaf rows: drop a wrapper that contains another row.
    const leaf = found.filter(el => !found.some(o => o !== el && el.contains(o)));
    if (leaf.length) { rows = leaf; break; }
  }
  const titleSels = [
    '[class*="conversationConversationItemtitle"]',
    '[class*="ConversationItemtitle"]',
    '[class*="ConversationItemTitle"]',
    '[class*="conversation-item-title"]',
  ];
  const out = [];
  for (const row of rows) {
    let name = '';
    for (const ts of titleSels) {
      const n = row.querySelector(ts);
      // v3: the title node's innerText is "name\n<days>\n<time>", not
      // a bare name (Dry Run #3). Take the first line only — a
      // multi-line "name" can never be searched or clicked open.
      if (n && (n.innerText || '').trim()) { name = n.innerText.trim().split('\n')[0].trim(); break; }
    }
    if (!name) continue;
    // Child texts in DOM order, for the pure-digit badge check.
    const childTexts = [...row.querySelectorAll('*')]
      .map(e => (e.innerText || '').trim())
      .filter(t => t && t.length <= 12);
    // De-duplicate while keeping order.
    const seen = new Set();
    const uniq = [];
    for (const t of childTexts) { if (!seen.has(t)) { seen.add(t); uniq.push(t); } }
    out.push({
      name,
      raw_text: (row.innerText || '').trim(),
      child_texts: uniq.slice(0, 40),
      // Spark badge, ANY colour: orange flame, grey droplet, etc.
      // (User rule 2026-12-10: 不管是什么颜色.) Match by icon class/alt,
      // not by colour — the DOM has no reliable colour attribute.
      // v3 note: class/alt matching NEVER fired in Dry Run #3 (hashed
      // class names, no alt text) — the digit-after-name rule in
      // parse_row_text is now the primary signal; the src-based
      // matchers below are a secondary net for CDN badge images.
      has_flame_img: !!row.querySelector('img[alt*="火"], img[alt*="焰"], img[alt*="水滴"], img[src*="flame"], img[src*="spark"], img[src*="fire"], img[src*="huo"], svg[class*="flame"], svg[class*="spark"], svg[class*="droplet"], [class*="flame"], [class*="Flame"], [class*="spark"], [class*="Spark"], [class*="droplet"], [class*="Droplet"]'),
    });
  }
  return out;
}
"""

LIST_CONTAINER_JS = r"""
() => {
  const cands = [...document.querySelectorAll('[class*="conversation"], [class*="ConversationList"], [class*="messageList"]')];
  const el = cands.find(e => e.scrollHeight > e.clientHeight + 50);
  return el ? true : false;
}
"""


async def scan_spark_targets(page, *, min_days: int = 1) -> list[SparkRow]:
    """Scroll the chat list and return one SparkRow per 1-to-1 row seen."""
    # Scroll to load lazy rows. The list is virtualised on long accounts:
    # keep scrolling until the visible set stops growing, max 30 rounds.
    seen_names: set[str] = set()
    all_rows: list[SparkRow] = []
    for _ in range(30):
        data = await page.evaluate(SCAN_JS)
        new = 0
        for item in data or []:
            name = (item.get("name") or "").strip()
            if not name or name in seen_names:
                continue
            seen_names.add(name)
            new += 1
            raw = item.get("raw_text") or ""
            children = item.get("child_texts") or []
            # If the row carries a flame image but no flame text, add a
            # marker so the pure-digit fallback can fire.
            if item.get("has_flame_img") and "火花" not in raw:
                raw = raw + "\n火花"
            all_rows.append(parse_row_text(name, raw, children))
        if new == 0:
            break
        # Scroll the list container down by one viewport.
        scrolled = await page.evaluate(
            """() => {
              const els = [...document.querySelectorAll('[class*="conversation"], [class*="ConversationList"]')];
              const el = els.find(e => e.scrollHeight > e.clientHeight + 50);
              if (!el) return false;
              el.scrollTop = el.scrollTop + el.clientHeight;
              return true;
            }"""
        )
        if not scrolled:
            break
        await page.wait_for_timeout(800)
    # Final pass after scrolling to the bottom.
    data = await page.evaluate(SCAN_JS)
    for item in data or []:
        name = (item.get("name") or "").strip()
        if not name or name in seen_names:
            continue
        seen_names.add(name)
        raw = item.get("raw_text") or ""
        if item.get("has_flame_img") and "火花" not in raw:
            raw = raw + "\n火花"
        all_rows.append(parse_row_text(name, raw, item.get("child_texts") or []))
    return all_rows


def scan_report(rows: list[SparkRow], to_send: list[SparkRow], skipped: list[SparkRow]) -> dict:
    return {
        "scanned_rows": len(rows),
        "to_send": [
            {"name": r.name, "days": r.days, "status": r.status, "reason": r.reason, "source": r.source}
            for r in to_send
        ],
        "skipped": [
            {"name": r.name, "days": r.days, "status": r.status, "reason": r.reason, "source": r.source}
            for r in skipped
        ],
        "all_rows": [
            {"name": r.name, "days": r.days, "status": r.status, "reason": r.reason,
             "source": r.source, "raw_text": r.raw_text}
            for r in rows
        ],
    }
