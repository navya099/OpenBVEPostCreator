"""새 Qt 화면: 메뉴, 생성(작업 스레드) → 테이블 편집 → 재생성 정책 → 저장/열기 → 내보내기"""
import os
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')

from PySide6.QtCore import Qt  # noqa: E402

from config import CURVE_PATHS, GRADE_PATHS, KM_PATHS, GeneratorPaths  # noqa: E402
from conftest import FALLBACK_FONT  # noqa: E402
from project.project import Project, ProjectSettings  # noqa: E402
from qtui import dialogs, main_window  # noqa: E402
from qtui.dialogs import GenerateDialog, SettingsDialog  # noqa: E402
from qtui.main_window import MainWindow  # noqa: E402
from qtui.sign_model import Column  # noqa: E402

FIX = Path(__file__).parent / 'fixtures' / 'yongmun_hongcheon'
SRC = {'거리표': KM_PATHS, '곡선표': CURVE_PATHS, '기울기표': GRADE_PATHS}

pytestmark = [pytest.mark.skipif(FALLBACK_FONT is None, reason='한글 폰트 없음'),
              pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')]


@pytest.fixture(autouse=True)
def no_modal_boxes(monkeypatch):
    """메시지 상자가 테스트를 멈추지 않도록: 기록만 하고, 오류 상자는 테스트 실패로"""
    from PySide6.QtWidgets import QMessageBox
    shown = []

    def record(kind, answer=None):
        def box(*args, **kwargs):
            shown.append((kind, args[2] if len(args) > 2 else ''))
            return answer
        return box
    monkeypatch.setattr(QMessageBox, 'critical', record('critical'))
    monkeypatch.setattr(QMessageBox, 'information', record('information'))
    monkeypatch.setattr(QMessageBox, 'question', record('question', QMessageBox.Discard))
    yield shown
    errors = [text for kind, text in shown if kind == 'critical']
    assert not errors, errors


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    p = main_window.new_project()
    p.inputs.alignment_path = str(FIX / 'bve_alignment.txt')
    p.inputs.structure_excel_path = str(FIX / '구조물.xlsx')
    p.inputs.structure_station_offset = 59057.455
    p.settings.alignment_type = '준고속철도'
    p.settings.target_directory = str(tmp_path / 'BVE' / 'Object' / 'post')
    paths = {k: GeneratorPaths(v.source_root, str(tmp_path / 'work' / k)) for k, v in SRC.items()}
    w = MainWindow(p, service_paths=paths)
    qtbot.addWidget(w)
    w.confirm_discard = lambda: True     # 닫을 때 저장 질문이 뜨지 않도록 (테스트 정리 단계에서도)
    return w


def _wait(qtbot, w, timeout=120_000):
    qtbot.waitUntil(lambda: not w.busy, timeout=timeout)


def _rows(w, kind):
    return [s for s in w.project.signs if s.kind == kind]


def test_menus_and_inputs(window):
    menus = [a.text() for a in window.menuBar().actions()]
    assert menus == ['파일(&F)', '입력(&I)', '생성(&G)', '표지판(&S)', '내보내기(&E)', '보기(&V)', '도움말(&H)']
    assert '1305줄' in window.inputs.alignment_info.text()
    assert '교량' in window.inputs.structure_info.text() and '59' in window.inputs.structure_info.text()
    assert window.windowTitle().startswith('새 프로젝트')


def test_generate_edit_regenerate_save_export(window, qtbot, tmp_path, monkeypatch, fallback_font):
    w = window
    w.generate(['곡선표', '기울기표'], 59050.0, 72000.0)
    assert w.busy
    _wait(qtbot, w)
    curves, grades = _rows(w, '곡선표'), _rows(w, '기울기표')
    assert curves and grades
    assert w.model.rowCount() == len(curves) + len(grades)
    assert w.windowTitle().startswith('*')

    # 테이블에서 x 편집 → 수정 표시, 빈 값은 기본 오프셋
    row = w.model.row_of(curves[0].id)
    assert w.model.setData(w.model.index(row, Column.X), '7.5')
    assert (curves[0].x, curves[0].source) == (7.5, 'edited')
    assert w.model.data(w.model.index(row, Column.SOURCE)) == '수정'
    assert not w.model.setData(w.model.index(row, Column.STATION), 'abc')     # 숫자 아님
    new_point = 'CP' if curves[0].point != 'CP' else 'PC'
    assert w.model.setData(w.model.index(row, Column.POINT), new_point)
    assert (curves[0].point, curves[0].design_point) == (new_point, new_point)

    # 다시 생성: 묻는 창 → 보존
    asked = []
    monkeypatch.setattr(main_window, 'ask_user_signs', lambda parent, kind, n: asked.append((kind, n)) or 'keep')
    edited_id = curves[0].id
    w.generate(['곡선표'], 59050.0, 72000.0)
    _wait(qtbot, w)
    assert asked == [('곡선표', 1)]
    assert w.project.find(edited_id).x == 7.5
    assert len(_rows(w, '곡선표')) == len(curves)

    # 저장 → 열기
    path = tmp_path / 'proj.bvepost'
    assert w.save_to(str(path)) and not w.windowTitle().startswith('*')
    w2 = MainWindow(service_paths=w.service_paths)
    w2.confirm_discard = lambda: True
    qtbot.addWidget(w2)
    assert w2.open_path(str(path))
    assert len(w2.project.signs) == len(w.project.signs)
    assert w2.project.find(edited_id).x == 7.5

    # 내보내기 (작업 스레드)
    w2.on_export()
    _wait(qtbot, w2)
    target = Path(w2.project.settings.target_directory)
    post = (target / 'curve_post.txt').read_text(encoding='utf-8')
    assert ';-7.5;' in post                       # 좌측(-1) × 7.5
    assert (target / 'pitch_post.txt').exists() and not (target / 'km_post.txt').exists()

    # 다시 생성: 덮어쓰기 → 수정본 사라짐
    monkeypatch.setattr(main_window, 'ask_user_signs', lambda *a: 'overwrite')
    w2.generate(['곡선표'], 59050.0, 72000.0)
    _wait(qtbot, w2)
    assert all(s.source == 'auto' for s in _rows(w2, '곡선표'))


def test_delete_and_reset_offset(window, qtbot, fallback_font):
    w = window
    w.generate(['거리표'], 59050.0, 62000.0)
    _wait(qtbot, w)
    signs = _rows(w, '거리표')
    w.project.update_sign(signs[0].id, x=1.0, y=2.0)
    w.model.refresh()
    w.table.select_ids([signs[0].id, signs[1].id])
    assert w.table.selected_ids() == [signs[0].id, signs[1].id]
    w.on_reset_offset()
    assert (signs[0].x, signs[0].y) == (None, None)
    w.on_delete_selected()
    assert len(_rows(w, '거리표')) == len(signs) - 2


def test_generate_reports_missing_inputs(window, qtbot, monkeypatch):
    shown = []
    monkeypatch.setattr(main_window.QMessageBox, 'warning', lambda *a: shown.append(a[2]))
    window.project.inputs.structure_excel_path = ''
    window.generate(['곡선표'])
    assert not window.busy and '구조물 엑셀' in shown[0]


def test_table_filter(window, qtbot):
    from model.sign import Sign
    window.project.signs = [Sign('거리표', station=1, label_station=1, point='km표'),
                            Sign('곡선표', station=2, label_station=2, point='SP', structure='교량')]
    window.model.refresh()
    window.table.kind_checks['거리표'].setChecked(False)
    assert window.table.proxy.rowCount() == 1
    window.table.kind_checks['거리표'].setChecked(True)
    window.table.search.setText('교량')
    assert window.table.proxy.rowCount() == 1


def test_settings_dialog_maps_track(qtbot):
    s = ProjectSettings(alignment_type='도시철도', offset={'토공': (1, 0), '교량': (2, 0), '터널': (3, 0.5)})
    d = SettingsDialog(s)
    qtbot.addWidget(d)
    d.mode_double.setChecked(True)
    d.main_side.setCurrentIndex(1)       # 본선 우측
    d.reverse.setChecked(True)
    d.use_bc.setChecked(True)
    r = d.result_settings()
    assert r.track_mode == 'double' and r.track_direction == {'main': 1, 'sub': -1}
    assert r.track_index == {'main': 0, 'sub': 1}
    assert r.is_reverse and not r.isbrokenchain and r.reverse_end is None
    assert r.offset['터널'] == (3.0, 0.5) and r.alignment_type == '도시철도'
    assert s.track_mode == 'single'     # 원본은 그대로 (취소 가능)


def test_generate_dialog_range(qtbot):
    d = GenerateDialog((100.0, 900.0))
    qtbot.addWidget(d)
    assert d.station_range() == (None, None)
    d.section.setChecked(True)
    d.start.setValue(200)
    d.end.setValue(300)
    d.kind_checks['거리표'].setChecked(False)
    assert d.station_range() == (200, 300) and d.kinds() == ['곡선표', '기울기표']
    assert not GenerateDialog(None).whole.isEnabled()


# ── 임의 위치 표지판 추가 ─────────────────────────────────────────
def test_add_sign_dialog_preview(window, qtbot):
    from qtui.dialogs import AUTO, AddSignDialog
    d = AddSignDialog(window.service().sign_factory(), 61234.5, '곡선표')
    qtbot.addWidget(d)
    assert d.sign and d.sign.kind == '곡선표' and d.sign.no > 0
    assert d.preview.text().startswith(f'곡선표 IP{d.sign.no}') and 'km/h' in d.preview.text()
    d.kind.setCurrentText('거리표')
    assert d.no.isHidden() and d.sign.point == 'm표'
    d.station.setValue(61000)
    assert d.sign.point == 'km표'
    d.structure.setCurrentText('교량')
    d.x.setText('4.5')
    assert (d.sign.structure, d.sign.x, d.sign.y) == ('교량', 4.5, None)
    d.x.setText('abc')                         # 숫자가 아니면 확인 버튼을 막는다
    assert d.sign is None and d.preview.text().startswith('⚠')
    d.x.setText('')
    d.kind.setCurrentText('기울기표')
    assert d.point.currentText() == AUTO and d.sign.point in ('BVC', 'VIP', 'EVC') and '‰' in d.preview.text()


def test_add_sign_from_menu_and_viewport(window, qtbot, monkeypatch, fallback_font):
    w = window
    opened = []

    class FakeDialog:
        def __init__(self, station, kind):
            opened.append((station, kind))
            self.sign = w.service().sign_factory().make(kind, station)

        def exec(self):
            return True
    monkeypatch.setattr(w, 'add_sign_dialog', FakeDialog)

    # 메뉴: 선택한 표지판이 없으면 선형 시작 측점, 종류는 첫 번째
    w.add_action.trigger()
    assert opened[-1] == (w.service().full_range()[0], '거리표')
    first = w.project.signs[-1]
    assert first.source == 'manual' and w.table.selected_ids() == [first.id]
    assert w.windowTitle().startswith('*') and w.model.data(w.model.index(0, Column.SOURCE)) == '수동'

    # 평면 오른쪽 클릭 메뉴: 선로 가까운 점 → 그 측점
    plan = w.viewports.plan
    x, y, _ = plan.data.geometry.frame(61234.5).to_world(4.0, 0.0)      # 선로 오른쪽 4m
    menu = plan.context_menu(x, y)
    add = menu.actions()[0]
    assert add.text().startswith('여기에 표지판 추가 (측점 61,234.5')
    w.table.kind_checks['거리표'].setChecked(False)
    w.table.kind_checks['기울기표'].setChecked(False)      # 곡선표만 보이면 곡선표로
    w.table.view.clearSelection()
    add.trigger()
    assert opened[-1] == (61234.5, '곡선표')
    manual = w.project.signs[-1]
    assert manual.kind == '곡선표' and manual.params['ip'].IPNO == manual.no
    assert len(plan.signs_item.data) == 2           # 바로 그린다

    # 종단 메뉴: 가로축이 측점
    menu = w.viewports.profile.context_menu(62000.04, 0.0)
    assert '62,000.0' in menu.actions()[0].text()
    assert [a.text() for a in w.viewports.section.context_menu(0, 0).actions()] == ['전체 보기']

    # 다시 생성해도 수동 표지판은 남는다 (보존)
    monkeypatch.setattr(main_window, 'ask_user_signs', lambda *a: 'keep')
    w.generate(['곡선표'], 59050.0, 72000.0)
    _wait(qtbot, w)
    assert w.project.find(manual.id) is not None
