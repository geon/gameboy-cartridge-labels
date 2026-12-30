import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import search_log  # noqa: E402

TODAY = "2026-12-02"


def row(release, region, short, serial=None):
    return {"release": release, "region": region, "short": short, "serials": [serial or f"{release}-{region}"]}


def search(site, date, candidates, region=None, files=None, listings=0):
    e = {"site": site, "date": date, "candidates": candidates, "listings": listings, "region": region}
    if files is not None:
        e["files"] = files
    return e


def test_due_waits_after_found_and_doubles_after_empty():
    assert search_log.due([], TODAY)
    assert not search_log.due([search("ricardo", "2026-11-28", 3)], TODAY)  # found: 7 days
    assert search_log.due([search("ricardo", "2026-11-25", 3)], TODAY)
    assert not search_log.due([search("ricardo", "2026-11-25", 0)], TODAY)  # empty: 30 days
    assert search_log.due([search("ricardo", "2026-11-02", 0)], TODAY)
    two_empty = [search("ricardo", "2026-10-01", 0), search("ricardo", "2026-11-02", 0)]  # 60 days
    assert not search_log.due(two_empty, TODAY)


def test_plan_prefers_home_region_and_short_and_yield():
    wanted = [row("AGB-AAAP", "EUR", 3.0), row("AGB-BBBE", "USA", 3.0), row("AGB-CCCP", "EUR", 1.0),
              row("AGB-DDDP", "EUR", 3.0), row("AGB-EEEP", "EUR", 0.0)]
    log = {"AGB-DDDP": [search("ricardo", "2026-11-01", 4, "EUR", files=["ricardo-category/a.jpg"]),
                        search("ricardo", "2026-11-20", 4, "EUR", files=["ricardo-category/b.jpg"])]}
    checked = {"ricardo-category/a.jpg": {"kept": False}, "ricardo-category/b.jpg": {"kept": False}}
    p = search_log.plan("ricardo", wanted, log, checked, TODAY)
    assert [x["release"] for x in p] == ["AGB-AAAP", "AGB-CCCP", "AGB-DDDP", "AGB-BBBE"]
    assert [round(x["score"], 2) for x in p] == [3.0, 1.0, 1.0, 0.9]  # DDDP: 3.0 x (0 good + 1) / (2 searches + 1)
    assert "AGB-EEEP" not in [x["release"] for x in p]  # has enough


def test_plan_per_region_of_a_shared_release_id():
    wanted = [row("DMG-SQ", "USA", 0.02), row("DMG-SQ", "EUR", 3.0, "DMG-SQ-NOE")]
    log = {"DMG-SQ": [search("ebay.com", "2026-11-30", 5, "USA")]}  # searched for the USA: not for Europe
    p = search_log.plan("ebay.de", wanted, log, {}, TODAY, skip=set())
    assert p == [{"release": "DMG-SQ", "region": "EUR", "serial": "DMG-SQ-NOE", "priority": (4, True), "score": 3.0}]
    assert search_log.plan("ebay.com", [row("DMG-SQ", "USA", 1.0)], log, {}, TODAY, skip=set()) == []  # one eBay domain


def test_record_once_per_run(tmp_path):
    f = str(tmp_path / "search-log.json")
    e = {"site": "huuto", "date": TODAY, "run": "2026-12-02-huuto", "query": "x"}
    assert search_log.record("AGB-AAAP", e, f)
    assert not search_log.record("AGB-AAAP", dict(e), f)
    assert search_log.searched("AGB-AAAP", "huuto", "2026-12-02-huuto", json.load(open(f)))


def test_migrate_drops_pass_names_keeps_dates(tmp_path):
    d = tmp_path
    json.dump({"AGB-AAAP": {"query": "a", "candidates": 2, "kept": 1, "too_small": 0, "date": "2026-11-09",
                            "passes": {"wanted1-de": {"query": "a", "candidates": 0, "kept": 0, "date": "2026-11-20"}}}},
              open(d / "searches.json", "w"))
    json.dump({"AGB-AAAP": {"wanted2": {"query": "a", "results": 3, "candidates": 1, "kept": 1, "date": "2026-11-25"}}},
              open(d / "tradera-searches.json", "w"))
    json.dump({"AGB-AAAP-EUR-ann": {"searched": "2026-11-28T10:13:25.057Z", "release": "AGB-AAAP", "label_photo": "x@1,2",
                                    "visual_matches": 40, "picked": 2}}, open(d / "google-lens-searches.json", "w"))
    assert search_log.migrate(str(d)) == 4
    assert search_log.migrate(str(d)) == 0  # once
    log = json.load(open(d / "search-log.json"))["AGB-AAAP"]
    assert [(e["site"], e["date"]) for e in log] == [("ebay.com", "2026-11-09"), ("ebay.de", "2026-11-20"),
                                                     ("tradera", "2026-11-25"), ("lens", "2026-11-28")]
    assert not any("pass" in json.dumps(e) for e in log)


def test_lens_counts_only_cartridge_image_searches():
    wanted = [row("AGB-AAAE", "USA", 2.0), row("AGB-BBBE", "USA", 2.0)]
    log = {"AGB-AAAE": [search("lens", "2026-11-30", 0, "USA")],  # label alone, nothing found: due again
           "AGB-BBBE": [{**search("lens", "2026-11-30", 0, "USA"), "image": "cartridge"}]}  # cartridge: waits
    p = search_log.plan("lens", wanted, log, {}, TODAY, skip=set())
    assert [x["release"] for x in p] == ["AGB-AAAE"]
    assert p[0]["score"] == 2.0  # the label-only search doesn't count against its yield


def test_games_nearest_a_first_image_are_searched_first(monkeypatch):
    monkeypatch.setattr(search_log, "queued", lambda *a, **k: set())  # not the real runs' queues
    wanted = [{**row("AGB-HASP", "EUR", 2.9), "photos_to_image": 0, "game_has_image": True},
              {**row("AGB-NONP", "EUR", 3.0), "photos_to_image": 3, "game_has_image": False},
              {**row("AGB-ONEP", "EUR", 2.1), "photos_to_image": 2, "game_has_image": False},
              {**row("AGB-OTHP", "EUR", 1.2), "photos_to_image": 1, "game_has_image": True},
              {**row("AGB-TWOE", "USA", 1.2), "photos_to_image": 1, "game_has_image": False}]
    order = ["AGB-TWOE", "AGB-OTHP", "AGB-ONEP", "AGB-NONP", "AGB-HASP"]
    assert [x["release"] for x in search_log.plan("ricardo", wanted, {}, {}, TODAY)] == order
    q = search_log.assign(["ricardo", "ebay.com"], 2, None, wanted, {}, {}, TODAY)
    assert [x["release"] for x in q["ebay.com"]] == ["AGB-TWOE", "AGB-NONP"]  # home region; then ricardo's queue is full
    assert [x["release"] for x in q["ricardo"]] == ["AGB-OTHP", "AGB-ONEP"]
