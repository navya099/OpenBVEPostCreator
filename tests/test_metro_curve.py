"""도시철도 곡선표 (assets/curve/도시철도 DXF 템플릿) 테스트"""
import os

import ezdxf
import pytest

from config import CURVE_PATHS
from curvepost.metro.curve_calc import needs_speed_limit, to_metro_curve_type, transition_length
from curvepost.metro.dxf_modifier import DXFModifier
from model.curve.ipdata import IPdata

METRO_DIR = os.path.join(CURVE_PATHS.source_root, '도시철도')
needs_assets = pytest.mark.skipif(not os.path.isdir(METRO_DIR), reason='assets 없음')

SPIRAL = IPdata(IPNO=1, curvetype='완화곡선', radius=600, SP_STA=1000, PC_STA=1100, CP_STA=1300, PS_STA=1380)
CIRCLE = IPdata(IPNO=2, curvetype='원곡선', radius=700, BC_STA=1600, EC_STA=1900)


def test_curve_type_mapping():
    assert [to_metro_curve_type(t) for t in ['SP', 'PC', 'CP', 'PS', 'BC', 'EC']] == \
        ['BTC', 'BCC', 'ECC', 'ETC', 'BC', 'EC']
    with pytest.raises(ValueError):
        to_metro_curve_type('XX')


def test_speed_limit_on_circular_start_points_only():
    assert needs_speed_limit('BC', 97) and needs_speed_limit('PC', 90)   # PC(=BCC)도 포함
    assert not needs_speed_limit('BC', 120)
    assert not any(needs_speed_limit(t, 50) for t in ['SP', 'CP', 'PS', 'EC'])


def test_transition_length():
    assert transition_length(SPIRAL, 'SP') == 100   # PC - SP
    assert transition_length(SPIRAL, 'PS') == 80    # PS - CP
    assert transition_length(SPIRAL, 'PC') is None
    assert transition_length(CIRCLE, 'BC') is None


def _read(path):
    doc = ezdxf.readfile(path)
    texts = {e.dxf.layer: e.dxf.text for e in doc.modelspace().query('TEXT')}
    on = {l.dxf.name for l in doc.layers if l.is_on()}
    return texts, on


@needs_assets
@pytest.mark.parametrize('kind, letters, specs, hidden', [
    ('BCC', {'제원문자-앞': 'B', '제원문자-중간': 'C', '제원문자-뒤': 'C'}, {'R', 'C', 'S'}, {'TCL'}),
    ('ETC', {'제원문자-앞': 'E', '제원문자-중간': 'T', '제원문자-뒤': 'C'}, {'TCL'}, {'R', 'C', 'S'}),
    ('EC', {'제원문자-앞': 'E', '제원문자-뒤': 'C'}, {'R', 'C', 'S'}, {'TCL', '제원문자-중간'}),
])
def test_modify_curve_dxf(tmp_path, kind, letters, specs, hidden):
    out = str(tmp_path / 'out.dxf')
    assert DXFModifier.modify_curve_dxf(os.path.join(METRO_DIR, '곡선표.dxf'), out, kind,
                                        'R=600', 'C=80', 'S=4', 'TCL=100')
    texts, on = _read(out)
    for layer, text in letters.items():
        assert texts[layer] == text and layer in on
    expected = {'R': 'R=600', 'C': 'C=80', 'S': 'S=4', 'TCL': 'TCL=100'}
    for layer in specs:
        assert texts[layer] == expected[layer] and layer in on
    assert not (hidden & on)


@needs_assets
def test_modify_curve_dxf_rejects_unknown_type(tmp_path):
    assert not DXFModifier.modify_curve_dxf(os.path.join(METRO_DIR, '곡선표.dxf'), str(tmp_path / 'o.dxf'),
                                            'XX', 'R=1', 'C=1', 'S=1', '')


@needs_assets
def test_modify_speed_limit_dxf(tmp_path):
    out = str(tmp_path / 'speed.dxf')
    assert DXFModifier.modify_speed_limit_dxf(os.path.join(METRO_DIR, '속도제한표.dxf'), out, 700.4, 97)
    texts, _ = _read(out)
    assert (texts['R'], texts['V']) == ('700', '97')
