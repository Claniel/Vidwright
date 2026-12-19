import numpy as np

from vidwright.shorts import _cover_box, _track


def test_track_without_faces_stays_centered():
    assert np.allclose(_track([None, None], 30, 0.2, 30), 0.5)


def test_track_ignores_small_jitter_and_follows_real_moves():
    xs = [0.50, 0.51, 0.49, 0.52, 0.50] + [0.80] * 10
    path = _track(xs, 90, 0.2, 30)
    assert np.ptp(path[:10]) < 0.005         # jitter does not move the camera
    assert path[-1] > 0.7                    # a real move is followed


def test_track_fills_missing_detections():
    path = _track([None, 0.3, None, None, 0.3], 30, 0.2, 30)
    assert np.allclose(path, 0.3, atol=0.01)


def test_cover_box_has_vertical_shape():
    x0, y0, x1, y1 = _cover_box((1920, 1080))
    assert abs((x1 - x0) / (y1 - y0) - 1080 / 1920) < 1e-6
    assert y0 == 0 and y1 == 1080
