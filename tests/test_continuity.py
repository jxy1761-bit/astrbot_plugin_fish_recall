"""Guard scope, expiry, original wording and exact vector recall."""

from array import array
from contextlib import closing
import sqlite3
import time

from astrbot_plugin_fish_recall import book, experience, vectors
from astrbot_plugin_fish_recall.library import Library


def test_short_question_stops_at_a_hidden_expired_or_different_scope(tmp_path):
    now = time.time()
    lib = Library(tmp_path / "memory.sqlite3", "current", {}, None, None)
    with closing(sqlite3.connect(lib.path)) as db, db:
        text = "那次旅行的雨伞买到了吗？"
        book.insert(db, "earlier", "owner", now - 120, "对方原话", "拍照的事情呢？")
        rid = book.insert(db, "recent", "owner", now - 60, "对方原话", text)
        query = "那后来呢？"
        assert (
            experience.continue_query(db, "current", query, now) == text + " " + query
        )
        assert experience.continue_query(db, "other", query, now) == query
        assert experience.continue_query(db, "current", query, now + 1000) == query
        db.execute("UPDATE pieces SET expiry=? WHERE rid=?", (now - 1, rid))
        assert experience.continue_query(db, "current", query, now) == query
        db.execute("UPDATE pieces SET expiry=NULL WHERE rid=?", (rid,))
        db.execute("UPDATE records SET hidden=1 WHERE id=?", (rid,))
        assert experience.continue_query(db, "current", query, now) == query


def test_disagreement_and_reply_have_separate_sources(tmp_path):
    now = time.time()
    lib = Library(tmp_path / "memory.sqlite3", "mine", {}, None, None)
    with closing(sqlite3.connect(lib.path)) as db, db:
        book.insert(
            db, "first", "owner", now - 180, "对方原话", "我对海边相册的选择有点失望。"
        )
        reply = book.insert(db, "reply", "owner", now - 100, "对方原话", "我没有怪你。")
    query = "上次海边相册为什么失望？"

    def lookup(scope):
        return book.reference(
            lib.path, scope, query, explicit=True, followups=True, details=True
        )

    rows = lookup("mine")
    assert f"#{reply} " in rows["timeline"][0]["exchange"]
    assert "没有怪" in book.render(rows, query, True)
    assert not lookup("other")["timeline"]
    with closing(sqlite3.connect(lib.path)) as db, db:
        db.execute("UPDATE records SET hidden=1 WHERE id=?", (reply,))
    assert "没有怪" not in book.render(lookup("mine"), query, True)


def test_streamed_vectors_match_across_paths_and_ignore_expired_information(tmp_path):
    now = time.time()
    lib = Library(tmp_path / "memory.sqlite3", "mine", {}, None, None)
    unit = array("f", [1, 0])
    with closing(sqlite3.connect(lib.path)) as db, db:
        for i in range(4):
            book.insert(
                db, str(i), "owner", now - i, "手记", "一次旅行", vec=unit.tobytes()
            )
        db.execute("UPDATE pieces SET expiry=? WHERE rid=2", (now - 1,))
        db.execute("UPDATE records SET hidden=1 WHERE id=3")
        db.execute(
            "UPDATE dense SET vec=? WHERE rid=4",
            (array("f", [float("nan"), 0]).tobytes(),),
        )
        assert vectors.nearest(db, unit, now, False, False, set()) == {1: 1.0}
        assert vectors.nearest(db, unit, now, True, True, set()) == {1: 1.0}


def test_duration_and_independent_items_do_not_strip_a_condition():
    q = "参观展览用了多久？"
    checks = experience.requested(q)
    assert (
        checks
        and experience.weight(q, "参观展览用了两小时", checks)[0]
        > experience.weight(q, "上午十点参观展览", checks)[0]
    )
    assert not experience.facets("第一项如果天气好就去，第二项只能坐船")
    assert len(experience.facets("第一项展厅只能步行，第二项影院只收纸票")) == 2


def test_timeline_uses_local_date_distinct_speakers_and_hides_disputes(tmp_path):
    from astrbot_plugin_fish_recall import ledger, timeline

    now = time.time()
    lib = Library(tmp_path / "memory.sqlite3", "mine", {}, None, None)
    with closing(sqlite3.connect(lib.path)) as db, db:
        for i, (speaker, body) in enumerate(
            [
                ("对方原话", "画册的封面是蓝色"),
                ("我的原话", "画册明天送到"),
                ("手记", "画册已经送到"),
                ("对方原话", "画册的封面是绿色"),
            ]
        ):
            book.insert(db, str(i), "owner", now, speaker, body)
        db.execute("UPDATE records SET hidden=1 WHERE id=4")
        db.execute(
            "INSERT INTO revisions VALUES(?,?,?,?,?,?)",
            ("mine", "r", now, "画册已经送到", "需要核实", ""),
        )
    day = ledger.date(now)[:10]
    text = timeline.dated(lib.path, "mine", day, "画册", 6, 1450)
    assert text.index("用户") < text.index("角色")
    assert "明天" in text and "已经" not in text and "绿色" not in text
    assert not timeline.dated(lib.path, "another", day, "画册", 6, 1450)
