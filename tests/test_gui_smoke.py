"""GUI 스모크 테스트

실제 Tk 창을 띄워 위젯 구성과 '작업 시작' → 생성 완료까지의 흐름을 확인한다.
파일/목록 대화상자는 가짜 DialogService로 바꿔 끼운다.

디스플레이가 없는 환경(CI, 클라우드)에서는 Xvfb로 실행:
    xvfb-run -a python -m pytest tests/test_gui_smoke.py
"""
import os

import pandas as pd
import pytest

tk = pytest.importorskip('tkinter')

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
    box = next(w for w in _walk(app) if isinstance(w, tk.Text))
    return box.get('1.0', 'end')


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
    for expected in ['시작 측점', '끝 측점', '파정 값', '역방향 시작 측점', '시작 인덱스', '역방향', '파정 사용',
                     '대상 디렉터리 설정', '구조물 엑셀 파일 선택', 'INFO 경로 선택', '선로 설정', '오프셋 설정',
                     '작업 시작', '종료']:
        assert any(expected in t for t in texts), expected
    assert app.title() == 'BVE 선로제표 생성기'


def test_run_cancelled_logs_and_keeps_window(make_app):
    app = make_app(FakeDialogs(options=[None]))
    _button(app, '작업 시작').invoke()
    app.update()
    log = _log(app)
    assert '노선 선택 취소' in log and '사전 설정 실패' in log
    assert app.winfo_exists()


def test_run_missing_settings_reports_them(make_app):
    app = make_app(FakeDialogs(options=['도시철도', '거리표']))
    _button(app, '작업 시작').invoke()
    app.update()
    log = _log(app)
    for item in ['대상 디렉터리', '구조물 엑셀 파일', '오프셋 설정', '선로 설정']:
        assert item in log


@pytest.mark.skipif(not os.path.isdir(KM_PATHS.source_root), reason='assets 없음')
def test_full_km_run_through_gui(make_app, tmp_path, fallback_font):
    excel = tmp_path / 'structure.xlsx'
    with pd.ExcelWriter(excel) as w:
        pd.DataFrame([['A교', 1100, 1300, 200]]).to_excel(w, sheet_name='교량', header=False, index=False)
        pd.DataFrame([['B터널', 1500, 2100, 600]]).to_excel(w, sheet_name='터널', header=False, index=False)
    target = tmp_path / 'BVE' / 'Object' / 'km'
    target.mkdir(parents=True)
    dialogs = FakeDialogs(
        directory=str(target), file=str(excel), options=['도시철도', '거리표'],
        offset={'토공': (3.3, 0), '교량': (3.0, 0), '터널': (4.5, 0)},
        track={'mode': 'single', 'direction': {'main': -1, 'sub': None}, 'distance': 0,
               'index': {'main': 0, 'sub': None}},
    )
    app = make_app(dialogs)

    # 입력란: 시작 측점, 끝 측점, 파정 값, 역방향 시작 측점, 시작 인덱스 순
    entries = [w for w in _walk(app) if isinstance(w, tk.Entry)]
    for entry, value in zip(entries, ['900', '2200', '0', '0', '100']):
        entry.delete(0, 'end')
        entry.insert(0, value)

    for text in ['대상 디렉터리 설정', '구조물 엑셀 파일 선택', '오프셋 설정', '선로 설정']:
        _button(app, text).invoke()
    _button(app, '작업 시작').invoke()
    app.update()

    log = _log(app)
    assert '모든 작업이 완료됐습니다.' in log, log
    post = (target / 'km_post.txt').read_text(encoding='utf-8')
    # 도시철도 100m 간격, [900, 2200) → 900 ~ 2100 (13개)
    assert post.count('.freeobj') == 13
    assert post.startswith('900')
