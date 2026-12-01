import json, os
import optimize, straighten


def test_cache_lookup_record_save_and_staleness(tmp_path):
    gen = str(tmp_path)
    os.makedirs(os.path.join(gen, "straighten"))
    image = os.path.join(gen, "print.avif")
    open(image, "wb").write(b"x")
    for k in ("a@1,1", "b@1,1"):
        open(os.path.join(gen, "straighten", straighten.file_name(k)), "wb").write(b"y")
    crop = {"x": 0, "y": 0, "w": 1, "h": 1}
    jobs = [("p", image, crop, "dmg", ["a@1,1", "b@1,1"])]
    cache = {}
    found, todo, ag = optimize.lookup(gen, cache, jobs, {"b@1,1"}, "code")
    assert found == {} and [k for k, _, _ in todo[0][4]] == ["a@1,1", "b@1,1"] and todo[0][4][1][2] is True
    assert optimize.record(cache, todo[0], None, ag) == {} and cache == {}  # image unreadable: nothing kept
    optimize.record(cache, todo[0], {"a@1,1": {"detail": 1}, "b@1,1": None}, ag)
    optimize.save(gen, cache)
    cache = optimize.load(gen)
    found, todo, _ = optimize.lookup(gen, cache, jobs, {"b@1,1"}, "code")
    assert found == {"a@1,1": {"detail": 1}, "b@1,1": None} and todo == []
    os.utime(image, (1, 1))  # the print's image rewritten: measured again
    found, todo, _ = optimize.lookup(gen, cache, jobs, {"b@1,1"}, "code")
    assert found == {} and len(todo[0][4]) == 2


def test_save_keeps_what_another_process_saved(tmp_path):
    gen = str(tmp_path)
    optimize.save(gen, {"a": {"against": [1], "measures": None}})
    optimize.save(gen, {"b": {"against": [2], "measures": None}})
    assert set(json.load(open(optimize.cache_file(gen)))) == {"a", "b"}
