"""bve_alignment.txt (bveparser 출력) 읽기"""
import pytest

from common.alignment import AlignmentRow, curve_rows, pitch_rows, read_alignment

SAMPLE = """측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height
0.0,204172.185,553320.439,19.55,1.0121278035279897,0.0,0.0,0.0,1.0
300.0,204331.20228808076,553574.8274865544,19.55,1.0373123559279767,-496.336,-0.0,0.0,-3.45
325.0,204343.9,553596.3,19.6,1.0876,-496.336,0.08,0.0025,-2.45
"""


@pytest.fixture
def alignment(tmp_path):
    path = tmp_path / 'bve_alignment.txt'
    path.write_text(SAMPLE, encoding='utf-8')
    return str(path)


def test_read_alignment(alignment):
    rows = read_alignment(alignment)
    assert len(rows) == 3
    assert rows[1] == AlignmentRow(300.0, 204331.20228808076, 553574.8274865544, 19.55, 1.0373123559279767,
                                   -496.336, -0.0, 0.0, -3.45)


def test_curve_and_pitch_rows_from_alignment(alignment):
    assert curve_rows(alignment) == [[0.0, 0.0, 0.0], [300.0, -496.336, -0.0], [325.0, -496.336, 0.08]]
    assert pitch_rows(alignment) == [[0.0, 0.0], [300.0, 0.0], [325.0, 0.0025]]


def test_legacy_info_files_still_read(tmp_path):
    curve = tmp_path / 'curve_info.txt'
    curve.write_text('0,0,0\n25,1600,0.1\n', encoding='utf-8')
    pitch = tmp_path / 'pitch_info.txt'
    pitch.write_text('0,0\n25,0.003\n', encoding='utf-8')
    assert curve_rows(str(curve)) == [['0', '0', '0'], ['25', '1600', '0.1']]
    assert pitch_rows(str(pitch)) == [['0', '0'], ['25', '0.003']]


def test_not_alignment_file(tmp_path):
    path = tmp_path / 'x.txt'
    path.write_text('0,0,0\n', encoding='utf-8')
    with pytest.raises(ValueError, match='bve_alignment'):
        read_alignment(str(path))


def test_bad_line_reports_line_number(tmp_path):
    path = tmp_path / 'a.txt'
    path.write_text('측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height\n0,a,0,0,0,0,0,0,0\n', encoding='utf-8')
    with pytest.raises(ValueError, match='2번째 줄'):
        read_alignment(str(path))
