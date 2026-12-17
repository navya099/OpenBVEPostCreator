"""GUI 스모크 테스트

실제 Tk 창을 띄워 위젯 구성과 '작업 시작' → 생성 완료까지의 흐름을 확인한다.
파일/목록 대화상자는 가짜 DialogService로 바꿔 끼운다.

디스플레이가 없는 환경(CI, 클라우드)에서는 Xvfb로 실행:
    xvfb-run -a python -m pytest tests/test_gui_smoke.py
"""
import os
import threading
import time

import pandas as pd
import pytest

tk = pytest.importorskip('tkinter')
import tkinter.ttk  # noqa: E402,F401
import tkinter.font  # noqa: E402,F401

from config import KM_PATHS  # noqa: E402
from controller.dialogs import DialogService  # noqa: E402


def _display_available():
    if os.name == 'nt' or os.environ.get('DISPLAY'):
        try:
            tk.Tk().destroy()
            return True
        except tk.TclError:
            return False
    return False


pytestmark = pytest.mark.skipif(not _display_available(), reason='디스플레이 없음 (xvfb-run 으로 실행)')


class FakeDialogs(DialogService):
    """대화상자 대신 미리 정한 값을 돌려준다. 목록 선택은 options 순서대로 소비한다."""

    def __init__(self, master=None, *, directory=None, file=None, options=(), offset=None, track=None):
        self.directory, self.file, self.options = directory, file, list(options)
        self.offset, self.track = offset, track
        self.calls = []

    def select_file(self, title, file_ext):
        self.calls.append(('file', title))
        # file 이 dict 이면 대화상자 제목에 들어 있는 키로 고른다 (구조물 파일 / 선형 파일)
        if isinstance(self.file, dict):
            return next((v for k, v in self.file.items() if k in title), None)
        return self.file

    def select_directory(self, title):
        self.calls.append(('directory', title))
        return self.directory

    def select_option_list(self, option_list):
        self.calls.append(('option', tuple(option_list)))
        return self.options.pop(0) if self.options else None

    def open_offset_setting(self):
        return self.offset

    def open_track_setting(self):
        return self.track

    def confirm(self, title, message):
        self.calls.append(('confirm', title))
        return self.confirm_answer

    confirm_answer = False


def _walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _walk(child)


def _texts(app):
    out = []
    for w in _walk(app):
        try:
            text = w.cget('text')
        except tk.TclError:
            continue
        if text:
            out.append(str(text))
    return out


def _button(app, text):
    for w in _walk(app):
        try:
            if text in str(w.cget('text')) and 'command' in w.keys():
                return w
        except tk.TclError:
            continue
    raise AssertionError(f'버튼 없음: {text}')


def _log(app):
    _pump(app, 0.2)  # 로그는 큐를 거쳐 주기적으로 출력된다
    box = next(w for w in _walk(app) if isinstance(w, tk.Text))
    return box.get('1.0', 'end')


def _pump(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.update()
        time.sleep(0.01)


def _wait_until(app, cond, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.update()
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError('시간 초과')


def _disabled(btn):
    return btn.instate(['disabled'])


FIELDS = ['시작 측점', '끝 측점', '파정 값', '역방향 시작 측점', '시작 인덱스', '구조물 측점 보정']


def _entry(app, name):
    """입력란 (화면 순서: 시작 측점, 끝 측점, 파정 값, 역방향 시작 측점, 시작 인덱스, 구조물 측점 보정)"""
    entries = [w for w in _walk(app) if isinstance(w, tk.Entry)]
    return entries[FIELDS.index(name)]


def _type(app, **values):
    """사용자가 입력하듯 값을 넣는다. 비활성 칸에는 입력되지 않는다."""
    for name, value in values.items():
        entry = _entry(app, name.replace('_', ' '))
        entry.delete(0, 'end')
        entry.insert(0, str(value))
    app.update()


def _check(app, text, on=True):
    box = next(w for w in _walk(app) if isinstance(w, tk.ttk.Checkbutton) and w.cget('text') == text)
    if box.instate(['selected']) != on:
        box.invoke()
    app.update()
    return box


def _enabled(entry):
    return str(entry.cget('state')) == 'normal'


@pytest.fixture
def make_app(monkeypatch):
    import gui.gui as gui_module
    apps = []

    def make(dialogs):
        monkeypatch.setattr(gui_module, 'TkDialogService', lambda master: dialogs)
        app = gui_module.BVEObjectApp()
        app.update()
        apps.append(app)
        return app

    yield make
    for app in apps:
        try:
            app.destroy()
        except tk.TclError:
            pass


def test_main_window_builds(make_app):
    app = make_app(FakeDialogs())
    texts = _texts(app)
    for expected in ['시작 측점', '끝 측점', '파정 값', '역방향 시작 측점', '시작 인덱스', '구조물 측점 보정', '역방향', '파정 사용',
                     '대상 디렉터리 설정', '구조물 엑셀 파일 선택', '선형 파일 선택', '선로 설정', '오프셋 설정',
                     '작업 시작', '종료']:
        assert any(expected in t for t in texts), expected
    assert app.title() == 'BVE 선로제표 생성기'


def test_run_cancelled_logs_and_keeps_window(make_app):
    app = make_app(FakeDialogs(options=[None]))
    _type(app, 시작_측점=0, 끝_측점=1000)
    _button(app, '작업 시작').invoke()
    app.update()
    log = _log(app)
    assert '노선 선택 취소' in log and '사전 설정 실패' in log
    assert app.winfo_exists()


def test_run_missing_settings_reports_them(make_app):
    app = make_app(FakeDialogs(options=['도시철도', '거리표']))
    _type(app, 시작_측점=0, 끝_측점=1000)
    _button(app, '작업 시작').invoke()
    app.update()
    log = _log(app)
    for item in ['대상 디렉터리', '구조물 엑셀 파일', '오프셋 설정', '선로 설정']:
        assert item in log


@pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')
@pytest.mark.parametrize('posttype', ['거리표', '곡선표'])
def test_full_run_through_gui(posttype, make_app, tmp_path, fallback_font):
    """GUI → 작업 스레드 생성 완료. 곡선표(도시철도)는 작업 스레드에서 matplotlib로 DXF를 그린다."""
    excel = tmp_path / 'structure.xlsx'
    with pd.ExcelWriter(excel) as w:
        pd.DataFrame([['A교', 1100, 1300, 200]]).to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame([['B터널', 1500, 2100, 600]]).to_excel(w, sheet_name='터널', header=False, index=False)
    curve = tmp_path / 'bve_alignment.txt'
    curve.write_text('측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height\n' + ''.join(
        f'{s},0,0,0,0,{r},{c},0,0\n' for s, r, c in
        [(0, 0, 0), (1000, -900, 60), (1100, -600, 80), (1300, -900, 60), (1400, 0, 0), (1600, 700, 50), (1900, 0, 0)]),
        encoding='utf-8')
    target = tmp_path / 'BVE' / 'Object' / 'post'
    target.mkdir(parents=True)
    dialogs = FakeDialogs(
        directory=str(target), file={'구조물 파일': str(excel), '선형 파일': str(curve)},
        options=['도시철도', posttype],
        offset={'토공': (3.3, 0), '교량': (3.0, 0), '터널': (4.5, 0)},
        track={'mode': 'single', 'direction': {'main': -1, 'sub': None}, 'distance': 0,
               'index': {'main': 0, 'sub': None}},
    )
    app = make_app(dialogs)

    # 입력란: 시작 측점, 끝 측점, 파정 값, 역방향 시작 측점, 시작 인덱스 순
    _type(app, 시작_측점=900, 끝_측점=2200, 시작_인덱스=100, 구조물_측점_보정=0)

    for text in ['대상 디렉터리 설정', '구조물 엑셀 파일 선택', '선형 파일 선택', '오프셋 설정', '선로 설정']:
        _button(app, text).invoke()
    run = _button(app, '작업 시작')
    run.invoke()
    # 생성은 작업 스레드에서 → 끝날 때까지 GUI 이벤트 루프를 돌리며 기다린다
    _wait_until(app, lambda: not _disabled(run))

    log = _log(app)
    assert '모든 작업이 완료됐습니다.' in log, log
    if posttype == '거리표':
        post = (target / 'km_post.txt').read_text(encoding='utf-8')
        # 도시철도 100m 간격, [900, 2200) → 900 ~ 2100 (13개)
        assert post.count('.freeobj') == 13
        assert post.startswith('900')
    else:
        post = (target / 'curve_post.txt').read_text(encoding='utf-8')
        assert post.count('.freeobj') >= 4
        assert (target / 'IP1_PC_600.png').exists()  # 작업 스레드에서 DXF→PNG 변환 결과


def test_gui_stays_responsive_while_generating(make_app, monkeypatch):
    app = make_app(FakeDialogs())
    controller = app.controller
    release = threading.Event()
    worker_thread = []

    def slow_execute():
        worker_thread.append(threading.current_thread())
        controller.log('생성 시작(가짜)')
        release.wait(10)
        controller.log('생성 끝(가짜)')

    monkeypatch.setattr(controller, 'prepare', lambda: True)
    monkeypatch.setattr(controller, 'execute', slow_execute)

    run = _button(app, '작업 시작')
    settings = _button(app, '오프셋 설정')
    run.invoke()  # 바로 돌아와야 한다 (GUI 스레드가 막히지 않음)

    # 작업 중: 이벤트 루프가 돌고(after 콜백 실행), 작업 스레드의 로그가 표시되고, 버튼이 잠긴다
    ticks = []
    app.after(10, lambda: ticks.append(1))
    _wait_until(app, lambda: ticks and '생성 시작(가짜)' in _log(app), timeout=5)
    assert worker_thread and worker_thread[0] is not threading.main_thread()
    assert _disabled(run) and _disabled(settings)
    assert '실행 중' in str(run.cget('text'))

    # 작업 중 다시 눌러도 두 번 실행되지 않는다
    run.invoke()
    assert len(worker_thread) == 1

    release.set()
    _wait_until(app, lambda: not _disabled(run), timeout=5)
    assert '생성 끝(가짜)' in _log(app)
    assert not _disabled(settings) and '작업 시작' in str(run.cget('text'))


def test_exit_while_running_asks_confirmation(make_app, monkeypatch):
    dialogs = FakeDialogs()
    app = make_app(dialogs)
    release = threading.Event()
    monkeypatch.setattr(app.controller, 'prepare', lambda: True)
    monkeypatch.setattr(app.controller, 'execute', lambda: release.wait(10))
    run = _button(app, '작업 시작')
    run.invoke()

    dialogs.confirm_answer = False
    _button(app, '종료').invoke()
    assert ('confirm', '작업 중') in dialogs.calls
    assert app.winfo_exists()  # 아니오 → 창 유지

    release.set()
    _wait_until(app, lambda: not _disabled(run), timeout=5)
    dialogs.calls.clear()
    _button(app, '종료').invoke()  # 작업이 없으면 묻지 않고 닫는다
    assert not dialogs.calls


def test_log_area_visible_at_minimum_size(make_app):
    app = make_app(FakeDialogs())
    min_w, min_h = app.minsize()
    app.geometry(f'{min_w}x{min_h}')
    _pump(app, 0.2)
    box = next(w for w in _walk(app) if isinstance(w, tk.Text))
    line_height = tk.font.Font(font=box.cget('font')).metrics('linespace')
    assert box.winfo_height() >= 4 * line_height, (box.winfo_height(), line_height)


# ── 파정·역방향 입력 ─────────────────────────────────────────────────────

def test_brokenchain_and_reverse_input_states(make_app):
    app = make_app(FakeDialogs())
    bc, rs = _entry(app, '파정 값'), _entry(app, '역방향 시작 측점')
    bc_check = _check(app, '파정 사용', on=False)
    # 기본: 정방향, 파정 미사용 → 둘 다 비활성
    assert not _enabled(bc) and not _enabled(rs)

    _check(app, '파정 사용', on=True)
    assert _enabled(bc) and not _enabled(rs)

    # 역방향: 파정은 쓰지 않으므로 파정 체크·입력 비활성, 역방향 시작 측점 활성
    _check(app, '역방향', on=True)
    assert not _enabled(bc) and _enabled(rs) and bc_check.instate(['disabled'])

    _check(app, '역방향', on=False)
    assert _enabled(bc) and not _enabled(rs) and not bc_check.instate(['disabled'])


def _preview(app):
    app.update()
    return app.widget.station_preview.cget('text')


def test_station_preview_shows_operational_stations(make_app):
    app = make_app(FakeDialogs())
    _type(app, 시작_측점=123000, 끝_측점=124000)
    assert '설계 123+000.00 → 123+000.00' in _preview(app)

    _check(app, '파정 사용')
    _type(app, 파정_값=-19345.34)
    text = _preview(app)
    assert '정방향 + 파정' in text
    assert '설계 123+000.00 → 103+654.66' in text and '설계 124+000.00 → 104+654.66' in text

    _check(app, '역방향')
    _type(app, 역방향_시작_측점=103654.66)
    text = _preview(app)
    assert '역방향' in text
    # 역방향: 설계 끝 = 역방향 시작 측점, 설계 시작 = 역방향 시작 측점 + 구간 길이 (파정 무시)
    assert '설계 123+000.00 → 104+654.66' in text and '설계 124+000.00 → 103+654.66' in text

    _type(app, 끝_측점='12a')
    assert '끝 측점에 숫자를 입력하세요' in _preview(app)
    _type(app, 끝_측점=100)
    assert '끝 측점이 시작 측점보다 커야' in _preview(app)


@pytest.mark.parametrize('values, message', [
    ({'시작_측점': 'abc', '끝_측점': 1000}, '시작 측점에 숫자를 입력하세요'),
    ({'시작_측점': 1000, '끝_측점': 1000}, '끝 측점(1000.0)은 시작 측점(1000.0)보다 커야'),
])
def test_invalid_station_input_stops_before_dialogs(make_app, values, message):
    dialogs = FakeDialogs(options=['도시철도', '거리표'])
    app = make_app(dialogs)
    _type(app, **values)
    _button(app, '작업 시작').invoke()
    assert message in _log(app)
    assert not dialogs.calls  # 노선/제표 선택 창을 띄우지 않는다


def test_reverse_run_does_not_pass_brokenchain(make_app, monkeypatch):
    app = make_app(FakeDialogs())
    monkeypatch.setattr(app.controller, 'prepare', lambda: False)
    _type(app, 시작_측점=0, 끝_측점=1000)
    _check(app, '파정 사용')
    _type(app, 파정_값=-50)
    _check(app, '역방향')
    _type(app, 역방향_시작_측점=500)
    _button(app, '작업 시작').invoke()
    state = app.controller.state
    assert (state.is_reverse, state.reverse_start, state.isbrokenchain, state.effective_brokenchain) == \
        (True, 500.0, False, 0.0)
