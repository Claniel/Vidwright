import numpy as np
from PIL import Image, ImageDraw

from vidwright import sfx
from vidwright.compose import _wrap_balanced, camera, caption_groups, draw_caption, font, last_before


def test_last_before():
    rows = [[0.0, "a"], [1.0, "b"], [2.5, "c"]]
    assert last_before(rows, -1) is None
    assert last_before(rows, 0.0)[1] == "a"
    assert last_before(rows, 2.4)[1] == "b"
    assert last_before(rows, 9)[1] == "c"


def test_caption_groups_split_on_punctuation_and_length():
    words = [(w, i * 0.3, i * 0.3 + 0.25) for i, w in enumerate("No login, no permission, and it already knows my city.".split())]
    groups = [" ".join(w for w, _, _ in g) for g in caption_groups(words)]
    assert groups[0] == "No login,"
    assert all(len(g.split()) <= 3 for g in groups)
    assert groups[-1].endswith("city.")


def _tl(focus):
    return {"scale": 1.5, "focus": focus}


def test_camera_box_has_region_shape_and_stays_inside():
    tl = _tl([[0, 450, 600, 1200], [1, 100, 1500, 400]])
    for t in (0, 0.3, 1.0, 5.0):
        x0, y0, x1, y1 = camera(tl, t, (1080, 1540), (1350, 1925))
        assert x0 >= -1e-6 and y0 >= -1e-6 and x1 <= 1350 + 1e-6 and y1 <= 1925 + 1e-6
        assert abs((x1 - x0) / (y1 - y0) - 1080 / 1540) < 1e-3


def test_camera_page_focus_shows_full_width_with_matching_window():
    x0, y0, x1, y1 = camera(_tl([[0, 450, 640, 1283]]), 2, (1080, 1540), (1350, 1925))
    assert x0 == 0 and abs(x1 - 1350) < 1


def test_wrap_balanced_avoids_a_lonely_last_word():
    im = Image.new("RGB", (100, 100))
    d = ImageDraw.Draw(im)
    words = [(w, False) for w in "This website knows way too much about you".split()]
    lines = _wrap_balanced(d, words, font(84), 920)
    assert lines and len(lines[-1]) > 1


def test_draw_caption_draws_only_while_words_are_spoken():
    groups = caption_groups([("Hello", 1.0, 1.4), ("world.", 1.4, 1.9)])
    im = Image.new("RGB", (1080, 400))
    draw_caption(im, groups, 0.2, 200, (61, 255, 162), 66)
    assert np.asarray(im).max() == 0
    draw_caption(im, groups, 1.5, 200, (61, 255, 162), 66)
    arr = np.asarray(im)
    assert arr.max() > 200
    assert (arr[..., 1] > 200).any()      # the spoken word is highlighted


def test_sfx_track_has_clicks_where_logged():
    from vidwright.voice import SR

    tl = {"clicks": [1.0], "typing": [[2.0, 5, 50, "address"]], "presses": [], "keys": [[3.0, "Ctrl+C", 700]]}
    y = sfx.track(tl, int(4 * SR))
    assert len(y) == 4 * SR
    loud = lambda a, b: np.abs(y[int(a * SR):int(b * SR)]).max()
    assert loud(1.0, 1.1) > 10 * loud(0.4, 0.6)
    assert loud(2.0, 2.3) > 10 * loud(0.4, 0.6)
    assert loud(3.0, 3.2) > 10 * loud(0.4, 0.6)
