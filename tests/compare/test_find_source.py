from PIL import Image
from tracelens.compare.find_source import find_source
from .helpers import scene


def test_find_source_ranks_original_first(tmp_path):
    pool = []
    for i in range(200):
        p = tmp_path / f"d{i:03d}.jpg"
        scene(1000 + i, 400, 300).save(p, quality=80)
        pool.append(p)
    orig = tmp_path / "orig.jpg"
    scene(77, 1200, 900).save(orig, quality=92)
    pool.insert(137, orig)
    suspect = tmp_path / "suspect.jpg"
    Image.open(orig).crop((100, 80, 1100, 830)).resize((800, 600)).save(suspect, quality=70)
    cache = {}
    res = find_source(suspect, pool, cache=cache)
    assert res[0].path == orig and res[0].alignment is not None
    assert len(cache) == len(pool)
