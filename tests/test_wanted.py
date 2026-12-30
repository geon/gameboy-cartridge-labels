import wanted

CUT = [[10, 0, 0], [0, 10, 0], [0, 0, 1]]  # 10 photo px per mm


def rec(**kw):
    return {"shape": "dmg", "cut_to_photo": CUT, **kw}


def test_wanted_by_credit_per_game_and_region_group():
    releases = {"DMG-A": {"id": "DMG-A", "title": "Game A", "system": "dmg", "cartridgeSerials": [{"serial": "DMG-A-USA"}, {"serial": "DMG-A-NOE"}]},
                "DMG-B": {"id": "DMG-B", "title": "Game B", "system": "dmg", "cartridgeSerials": [{"serial": "DMG-B-JPN"}]},
                "DMG-C": {"id": "DMG-C", "title": "Game C", "system": "dmg", "cartridgeSerials": [{"serial": "DMG-C-USA"}]},
                "DMG-D": {"id": "DMG-D", "title": "Game D", "system": "dmg", "cartridgeSerials": [{"serial": "DMG-D-JPN"}]},
                "DMG-E": {"id": "DMG-E", "title": "Game E", "system": "dmg", "cartridgeSerials": [{"serial": "DMG-E-JPN"}]},
                "DMG-U": {"id": "DMG-U", "title": "Game U", "system": "dmg", "licensing": "unlicensed",
                          "cartridgeSerials": [{"serial": "DMG-U-JPN"}]}}
    prints = [{"id": "a-usa", "keys": ["1@1,1", "2@1,1", "3@1,1"], "release": "DMG-A", "serial": "DMG-A-USA"},  # 3 good
              {"id": "a-noe", "keys": ["4@1,1", "5@1,1"], "release": "DMG-A", "serial": "DMG-A-NOE"},  # Europe: its own group
              {"id": "b", "keys": ["6@1,1", "7@1,1"], "release": "DMG-B", "serial": "DMG-B-JPN"},
              {"id": "c", "keys": ["8@1,1", "9@1,1"], "release": "DMG-C", "serial": "DMG-C-USA"},
              {"id": "c1", "keys": ["10@1,1"], "release": "DMG-C", "serial": "DMG-C-USA"},
              {"id": "e", "keys": ["11@1,1", "12@1,1", "13@1,1"], "release": "DMG-E", "serial": "DMG-E-JPN"}]  # image, 3 medium
    solved = {f"{i}@1,1": rec() for i in range(1, 14)}
    serials = {"6@1,1": {"serial": "DMG-B-JPN"}, "7@1,1": {"serial": "DMG-B-JPN"},
               "8@1,1": {"serial": "DMG-C-USA"}, "9@1,1": {"serial": "DMG-C-USA"}}
    differences = {("6@1,1", "7@1,1"): 2, ("8@1,1", "9@1,1"): 0}
    good, medium = {"detail": 1.0, "divergence": 0.0}, {"detail": 1.0, "divergence": 0.8 * wanted.optimize.DIVERGENCE_SCALE}
    measured = {"1@1,1": good, "2@1,1": good, "3@1,1": good, "11@1,1": medium, "12@1,1": medium, "13@1,1": medium}
    out = wanted.entries(prints, {"a-usa", "e"}, solved, serials, releases, {}, differences, measured)
    assert [(e["print"], e["release"], e["region"], e["short"], e["needed"], e["agree"]) for e in out] == [
        ("c", "DMG-C", "USA", 1.2, 2, True), ("b", "DMG-B", "JPN", 1.2, 2, False), ("c1", "DMG-C", "USA", 2.1, 3, None),
        ("a-noe", "DMG-A", "EUR", 1.2, 2, False),  # the USA version has an image
        (None, "DMG-D", "JPN", 3.0, 3, None), ("e", "DMG-E", "JPN", 1.8, 2, False)]  # e has an image: last
    assert [(e["photos_to_image"], e["game_has_image"]) for e in out] == [
        (1, False), (1, False), (1, False), (1, True), (3, False), (0, True)]
    none = out[-2]
    assert out[0]["px_per_mm"] == 10 and none["px_per_mm"] is None and none["serials"] == ["DMG-D-JPN"]
    assert len(wanted.games(out)) == 5  # c and c1: one row
    assert out[0]["search"] == [] and [(l["label"], l["url"].split("&q=")[1]) for l in none["search"]] == [
        ("Google Images: DMG-D-JPN", "%22DMG-D-JPN%22"), ("Google Images: Game D", "gameboy+cartridge+Game+D")]


def test_credit():
    assert wanted.credit(0.3) == 1 and wanted.credit(0.5) == 1 and wanted.credit(1.0) == 0
    assert 2 * wanted.credit(0.4) + 3 * wanted.credit(0.8) >= wanted.TARGET


def test_poor_fits_and_approximate_cuts_count_as_missing():
    solved = {"a": rec(), "b": rec(fallback="a poor fit"), "c": rec(edge={"label_used": False})}
    assert wanted.needed(["a", "b", "c"], solved) == 1
    # two approximate cuts: one short, a precise one making both three and MIN_PRECISE (1)
    assert wanted.needed(["a", "c"], {"a": rec(edge={"label_used": False}), "c": rec(edge={"label_used": False})}) == 1


def test_a_frozen_print_covers_its_group():
    releases = {"DMG-F": {"id": "DMG-F", "title": "Game F", "system": "dmg", "cartridgeSerials": [{"serial": "DMG-F-USA"}]}}
    prints = [{"id": "f", "keys": ["1@1,1", "2@1,1", "3@1,1"], "release": "DMG-F", "serial": "DMG-F-USA", "frozen": "f"},
              {"id": "f1", "keys": ["4@1,1"], "release": "DMG-F", "serial": "DMG-F-USA"}]  # its shadow
    solved = {f"{i}@1,1": rec() for i in range(1, 5)}
    bad = {"detail": 0.5, "divergence": wanted.optimize.DIVERGENCE_SCALE}  # credit 0: a foil label, say
    measured = {f"{i}@1,1": bad for i in range(1, 4)}
    assert wanted.entries(prints, {"f"}, solved, {}, releases, {}, {}, measured) == []


def test_a_game_with_several_titles_in_a_region_is_wanted_per_title():
    def release(i, title, serial):
        return {"id": i, "gameId": "DMG-G", "title": title, "system": "dmg", "cartridgeSerials": [{"serial": serial}]}
    releases = {r["id"]: r for r in (release("DMG-G", "Golden Goal", "DMG-G-NOE"), release("DMG-X", "Golden Goal", "DMG-X-EUR"),
                                     release("DMG-F", "Pro Foot", "DMG-F-FRA"), release("DMG-P", "Three Lions", "DMG-P-UKV"))}
    prints = [{"id": "g", "keys": ["1@1,1"], "release": "DMG-G", "serial": "DMG-G-NOE", "frozen": "g"},
              {"id": "x", "keys": ["2@1,1"], "release": "DMG-X", "serial": "DMG-X-EUR"},  # covered by g: the same title
              {"id": "f", "keys": ["3@1,1"], "release": "DMG-F", "serial": "DMG-F-FRA"}]
    out = wanted.entries(prints, set(), {f"{i}@1,1": rec() for i in range(1, 4)}, {}, releases, {}, {}, {})
    assert [(e["print"], e["release"]) for e in out] == [("f", "DMG-F"), (None, "DMG-P")]
    assert len(wanted.games(out)) == 2


def test_title_key():
    assert wanted.title_key("Legend of Zelda, The - Link's Awakening DX") == wanted.title_key("The Legend of Zelda: Link's Awakening DX")
    assert wanted.title_key("Pokémon Ruby") == wanted.title_key("POKEMON - Ruby") != wanted.title_key("Pokémon: Version Rubis")
    assert wanted.title_key("テニスの王子様") != wanted.title_key("ヒカルの碁")
