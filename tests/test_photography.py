import json
import numpy as np
import pytest
import cv2

from src.photography import alignment, face_margin, inspect_photo


@pytest.mark.parametrize('angle', [-4, 0, 1, 2, 5])
def test_horizon(angle):
    y, x = np.indices((320, 480))
    frame = np.where(y < 140 + x*np.tan(np.radians(angle)), 45, 195).astype('uint8')
    result = alignment(frame)
    assert result['rotationCorrectionDeg'] == pytest.approx(-angle, abs=.25)
    assert result['tiltLevel'] == {0:'level', 1:'slight', 2:'review'}.get(angle, 'strong')
    assert result['referenceLines']


def test_uprights_and_conflicts():
    y, x = np.indices((360, 480))
    upright = np.where(x < 150 - y*.07, 30, 170).astype('uint8')
    assert alignment(upright)['tiltDegrees'] == pytest.approx(4, abs=.25)
    wedge = np.where((x > 120-y*.1) & (x < 360+y*.1), 180, 30).astype('uint8')
    assert alignment(wedge)['perspectiveRisk']
    assert alignment(wedge)['tiltDegrees'] is None
    assert alignment(np.full_like(wedge, 105))['tiltDegrees'] is None
    conflict = np.where(y < 40+x*.08, 50, np.where(y < 250-x*.08, 150, 30))
    assert alignment(conflict.astype('uint8'))['rotationCorrectionDeg'] is None


def inspect(rgb, mask, studio=False):
    result = inspect_photo(rgb, cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), mask,
                           mask if studio else None, portraits=False)
    json.dumps(result, allow_nan=False)
    return result


def test_local_regions():
    rgb = np.full((320, 480, 3), 130, dtype='uint8')
    mask = np.zeros(rgb.shape[:2], bool)
    mask[80:200, 100:220] = True
    rgb[100:130, 120:150] = 255
    rgb[10:50, 10:50] = 0
    rgb[200:260, 220:280] = [255,40,10]
    r = inspect(rgb, mask)
    assert {'highlights','shadows','channel'} <= set(r['photographyWarnings'])
    assert 0 < r['frameHighlightPct'] < 1
    assert r['subjectExposure']['highlights'] == 6.25
    assert r['backgroundExposure']['shadows'] > 0
    assert r['faceBox'] is None
    assert all(0 <= i < 384 for cells in r['overlayCells'].values() for i in cells)
    assert all(r['overlayCells'].values())


def test_studio_background_and_crop():
    rgb = np.full((320, 480, 3), 255, dtype='uint8')
    mask = np.zeros(rgb.shape[:2], bool)
    mask[0:200, 100:220] = True
    rgb[mask] = 100
    r = inspect(rgb, mask, True)
    assert 'highlights' not in r['photographyWarnings']
    assert r['frameHighlightPct'] > 80 and r['overlayCells']['highlights']
    assert r['subjectEdgeContact'] == ['top']
    assert r['thirdsDistancePct'] < 3
    assert face_margin([(20, 4, 80, 85), (12, 130, 30, 30)], 480, 320)[0] == 0
