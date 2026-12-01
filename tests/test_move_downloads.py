import json
import move_downloads
import check_downloads


def test_moves_checked_photos_with_their_entries_and_leaves_others(tmp_path):
    src, dst = tmp_path / "downloaded" / "ebay-search", tmp_path / "target" / "ebay-search"
    src.mkdir(parents=True)
    dst.mkdir(parents=True)
    (src / "a.jpg").write_bytes(b"a")
    (src / "b.jpg").write_bytes(b"b")                       # no listing entry yet: still downloading
    (src / "c.jpg").write_bytes(b"c")                       # not checked yet
    checked = {"date": "2026-12-01", "serials": ["DMG-A-USA"]}
    (src / "listing.json").write_text(json.dumps({"a.jpg": {"page_url": "u", "checked": checked}, "c.jpg": {"page_url": "c"}}))
    (dst / "listing.json").write_text(json.dumps({"old.jpg": {"page_url": "o"}}))
    moved = move_downloads.move(str(tmp_path / "downloaded"), str(tmp_path / "target"))
    assert moved == {"ebay-search": 1}
    assert (dst / "a.jpg").exists() and (src / "b.jpg").exists() and (src / "c.jpg").exists() and not (src / "a.jpg").exists()
    assert json.loads((dst / "listing.json").read_text()) == {"old.jpg": {"page_url": "o"}, "a.jpg": {"page_url": "u", "checked": checked}}
    assert json.loads((src / "listing.json").read_text()) == {"c.jpg": {"page_url": "c"}}


def test_check_results_applied_and_pending(tmp_path):
    src = tmp_path / "ebay-search"
    src.mkdir()
    for n in ("a.jpg", "b.jpg", "c.jpg"):
        (src / n).write_bytes(n.encode())
    (src / "listing.json").write_text(json.dumps({"a.jpg": {}, "b.jpg": {}, "c.jpg": {}}))
    assert check_downloads.pending(str(tmp_path), {}) == [("ebay-search", "a.jpg"), ("ebay-search", "b.jpg"), ("ebay-search", "c.jpg")]
    check_downloads.apply("ebay-search", {"a.jpg": {"kept": True, "serials": ["DMG-A-USA"]}, "b.jpg": {"kept": False, "serials": []}},
                          str(tmp_path), "2026-12-01")
    assert json.loads((src / "listing.json").read_text()) == {"a.jpg": {"checked": {"date": "2026-12-01", "serials": ["DMG-A-USA"]}}, "c.jpg": {}}
    assert not (src / "b.jpg").exists()
    assert check_downloads.pending(str(tmp_path), {}) == [("ebay-search", "c.jpg")]
