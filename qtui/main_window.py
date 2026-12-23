"""메인 창: 메뉴 기반 — 입력(선형·구조물) / 생성(전체·구간) / 표지판 테이블 / 내보내기 / 프로젝트 저장"""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QLabel, QMainWindow, QMessageBox,
                               QPlainTextEdit, QSplitter)

from model.sign import KINDS
from project.fitting import FitResult, fit_signs
from project.project import DEFAULT_OFFSET, EXTENSION, Project
from project.service import ProjectService
from qtui.dialogs import CANCEL, KEEP, AddSignDialog, GenerateDialog, SettingsDialog, ask_user_signs
from qtui.input_panel import InputPanel
from qtui.sign_model import SignTableModel
from qtui.sign_table import SignTable
from qtui.viewports import ViewportPanel
from qtui.worker import finish_worker, start_worker

APP_NAME = 'BVE 선로제표 생성기'
FILE_FILTER = f'선로제표 프로젝트 (*{EXTENSION});;모든 파일 (*)'


def new_project() -> Project:
    project = Project()
    project.settings.offset = dict(DEFAULT_OFFSET)
    return project


class MainWindow(QMainWindow):
    def __init__(self, project: Project | None = None, service_paths: dict | None = None):
        super().__init__()
        self.project = project or new_project()
        self.service_paths = service_paths     # 테스트에서 작업 폴더를 바꿀 때
        self.dirty = False
        self.busy = False
        self.last_range = None
        self._job = None              # 작업 스레드 (끝나면 GUI 스레드에서 wait 후 정리)
        self._fail_title = ''

        self.model = SignTableModel(self.project, self)
        self.model.edited.connect(self.mark_dirty)
        self.model.error.connect(lambda msg: self.statusBar().showMessage(f'⚠ {msg}', 5000))
        self.table = SignTable(self.model, self)
        self.viewports = ViewportPanel(self.project, self)
        self.fit_result = FitResult()
        self.model.refit = self.refit
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.viewports)
        self.splitter.addWidget(self.table)
        self.splitter.setSizes([430, 330])
        self.setCentralWidget(self.splitter)
        # 테이블 ↔ 뷰포트 선택 연동, 표지판이 바뀌면 다시 그림
        self.table.selection_changed.connect(self.viewports.set_selection)
        self.viewports.sign_clicked.connect(lambda sid: self.table.select_ids([sid]))
        self.viewports.add_requested.connect(self.on_add_sign)
        self.model.edited.connect(self.viewports.update_signs)
        self.model.modelReset.connect(self.viewports.update_signs)

        self.inputs = InputPanel(self.project, self)
        self.inputs.changed.connect(self.mark_dirty)
        self.inputs.changed.connect(self._inputs_changed)
        self.input_dock = QDockWidget('입력', self)
        self.input_dock.setObjectName('input')
        self.input_dock.setWidget(self.inputs)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.input_dock)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        self.log_dock = QDockWidget('로그', self)
        self.log_dock.setObjectName('log')
        self.log_dock.setWidget(self.log_view)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.log_dock)

        self.summary = QLabel()
        self.statusBar().addPermanentWidget(self.summary)
        self._build_menus()
        self.resize(1200, 760)
        self.resizeDocks([self.log_dock], [150], Qt.Vertical)
        self.resizeDocks([self.input_dock], [260], Qt.Horizontal)
        self.refresh_all()

    # ── 메뉴 ─────────────────────────────────────────────────────
    def _action(self, menu, text, slot, shortcut=None, tip=None):
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            action.setStatusTip(tip)
        action.triggered.connect(slot)
        menu.addAction(action)
        return action

    def _build_menus(self):
        bar = self.menuBar()
        file_menu = bar.addMenu('파일(&F)')
        self._action(file_menu, '새 프로젝트', self.on_new, QKeySequence.New)
        self._action(file_menu, '열기…', self.on_open, QKeySequence.Open)
        file_menu.addSeparator()
        self._action(file_menu, '저장', self.on_save, QKeySequence.Save)
        self._action(file_menu, '다른 이름으로 저장…', self.on_save_as, QKeySequence.SaveAs)
        file_menu.addSeparator()
        self._action(file_menu, '종료', self.close, QKeySequence.Quit)

        input_menu = bar.addMenu('입력(&I)')
        self._action(input_menu, '선형 파일 선택…', self.inputs.choose_alignment)
        self._action(input_menu, '구조물 엑셀 선택…', self.inputs.choose_structure)
        input_menu.addSeparator()
        self._action(input_menu, '프로젝트 설정…', self.on_settings, 'Ctrl+,',
                     '노선 종류, 오프셋, 선로, 파정·역방향, 대상 폴더, 번호')

        gen_menu = bar.addMenu('생성(&G)')
        self.generate_action = self._action(gen_menu, '표지판 생성…', self.on_generate, 'F5',
                                            '전체 또는 구간의 표지판을 계산해 테이블에 넣는다')

        sign_menu = bar.addMenu('표지판(&S)')
        self.add_action = self._action(sign_menu, '표지판 추가…', lambda: self.on_add_sign(), 'Ins',
                                       '임의 측점에 표지판을 추가한다 (평면·종단에서 오른쪽 클릭으로도)')
        sign_menu.addSeparator()
        self.delete_action = self._action(sign_menu, '선택 삭제', self.on_delete_selected, QKeySequence.Delete)
        self.delete_action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        self.table.addAction(self.delete_action)
        self.reset_action = self._action(sign_menu, '선택 x·y 자동으로', self.on_reset_offset, None,
                                         '표지판별 x·y 를 지우고 자동 값(터널 벽 맞춤, 구조물별 기본 오프셋)을 쓴다')
        self.table.set_context_actions([self.add_action, self.delete_action, self.reset_action])

        export_menu = bar.addMenu('내보내기(&E)')
        self.export_action = self._action(export_menu, 'BVE 파일 내보내기', self.on_export, 'Ctrl+E',
                                          '테이블의 표지판으로 오브젝트 CSV·텍스처·구문 파일을 만든다')

        view_menu = bar.addMenu('보기(&V)')
        for i, name in enumerate(('평면', '종단', '횡단', '3D')):
            self._action(view_menu, f'{name} 보기', lambda checked=False, i=i: self.viewports.setCurrentIndex(i),
                         f'Ctrl+{i + 1}')
        view_menu.addSeparator()
        view_menu.addAction(self.input_dock.toggleViewAction())
        view_menu.addAction(self.log_dock.toggleViewAction())

        help_menu = bar.addMenu('도움말(&H)')
        self._action(help_menu, '정보', lambda: QMessageBox.about(
            self, APP_NAME, f'{APP_NAME}\nOpenBVE 거리표·곡선표·기울기표 생성·편집'))

    # ── 상태 ─────────────────────────────────────────────────────
    def service(self, log=None) -> ProjectService:
        return ProjectService(self.project, log or self.log, self.service_paths)

    def log(self, message: str):
        self.log_view.appendPlainText(str(message))

    def refit(self):
        """터널 표지판 x 를 단면의 벽에 다시 맞춘다"""
        data = self.viewports.data
        data.load(self.project)
        self.fit_result = fit_signs(self.project, data.sections)

    def log_fit(self):
        if self.fit_result.fitted or self.fit_result.failed:
            self.log(str(self.fit_result))

    def _inputs_changed(self):
        self.model.refresh_offsets()
        self.viewports.reload()
        self.log_fit()

    def mark_dirty(self):
        self.dirty = True
        self.refresh_summary()

    def refresh_all(self):
        self.viewports.data.key = None               # 단면을 다시 읽고 맞춘 뒤 표·뷰포트에 보인다
        self.refit()
        self.model.set_project(self.project)
        self.inputs.set_project(self.project)
        self.viewports.set_project(self.project)
        self.refresh_summary()

    def refresh_summary(self):
        counts = ' · '.join(f'{k} {len(self.project.signs_of(k))}' for k in KINDS)
        st = self.project.settings
        self.summary.setText(f'{st.alignment_type or "노선 종류 미설정"} · {counts}')
        name = os.path.basename(self.project.path) if self.project.path else '새 프로젝트'
        self.setWindowTitle(f'{"*" if self.dirty else ""}{name} — {APP_NAME}')

    def _end_job(self):
        """작업 스레드 정리 (GUI 스레드에서) — 결과 신호를 받은 뒤 부른다"""
        if self._job is not None:
            finish_worker(self._job)
            self._job = None

    def set_busy(self, busy: bool):
        if not busy:
            self._end_job()
        self.busy = busy
        for action in (self.generate_action, self.export_action, self.delete_action, self.add_action):
            action.setEnabled(not busy)
        self.table.set_editable(not busy)
        self.inputs.setEnabled(not busy)
        if busy:
            QApplication.setOverrideCursor(Qt.BusyCursor)
        else:
            QApplication.restoreOverrideCursor()

    # ── 파일 ─────────────────────────────────────────────────────
    def confirm_discard(self) -> bool:
        """저장 안 한 변경이 있으면 묻는다. 계속해도 되면 True"""
        if not self.dirty:
            return True
        answer = QMessageBox.question(self, APP_NAME, '저장하지 않은 변경이 있습니다. 저장할까요?',
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if answer == QMessageBox.Save:
            return self.on_save()
        return answer == QMessageBox.Discard

    def set_project(self, project: Project):
        self.project = project
        self.dirty = False
        self.last_range = None
        self.refresh_all()

    def on_new(self):
        if self.busy or not self.confirm_discard():
            return
        self.set_project(new_project())
        self.log('새 프로젝트')

    def on_open(self):
        if self.busy or not self.confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, '프로젝트 열기', '', FILE_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> bool:
        try:
            project = Project.load(path)
        except Exception as e:
            QMessageBox.critical(self, '프로젝트 열기', f'열 수 없습니다.\n{e}')
            return False
        self.set_project(project)
        self.log(f'프로젝트 열기: {path} (표지판 {len(project.signs)}개)')
        return True

    def on_save(self) -> bool:
        if not self.project.path:
            return self.on_save_as()
        return self.save_to(self.project.path)

    def on_save_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, '다른 이름으로 저장', self.project.path or '', FILE_FILTER)
        return self.save_to(path) if path else False

    def save_to(self, path: str) -> bool:
        try:
            saved = self.project.save(path)
        except Exception as e:
            QMessageBox.critical(self, '저장', f'저장하지 못했습니다.\n{e}')
            return False
        self.dirty = False
        self.refresh_summary()
        self.log(f'저장: {saved}')
        return True

    def closeEvent(self, event):
        if self.busy:
            QMessageBox.information(self, APP_NAME, '작업이 끝난 뒤에 닫아 주세요.')
            event.ignore()
            return
        if self.confirm_discard():
            event.accept()
        else:
            event.ignore()

    # ── 설정 ─────────────────────────────────────────────────────
    def on_settings(self):
        dialog = SettingsDialog(self.project.settings, self)
        if dialog.exec():
            self.project.settings = dialog.result_settings()
            self.model.refresh()          # 기본 오프셋 표시가 바뀐다
            self.viewports.reload()
            self.log_fit()
            self.mark_dirty()

    # ── 생성 ─────────────────────────────────────────────────────
    def on_generate(self):
        if self.busy:
            return
        try:
            full = self.service().full_range()
        except ValueError:
            full = None
        dialog = GenerateDialog(full, self, last=self.last_range)
        if not dialog.exec():
            return
        self.generate(dialog.kinds(), *dialog.station_range())

    def generate(self, kinds, start=None, end=None):
        """작업 스레드에서 계산 → 끝나면 수정·수동 표지판 처리를 물어 테이블에 반영"""
        service = self.service()
        try:
            for kind in kinds:
                service.check_inputs(kind)
        except ValueError as e:
            QMessageBox.warning(self, '표지판 생성', str(e))
            return
        if start is not None:
            self.last_range = (start, end)

        def work(log):
            svc = self.service(log)
            return [(kind, *svc.plan(kind, start, end)) for kind in kinds]

        self.set_busy(True)
        self._fail_title = '표지판 생성'
        self._job = start_worker(self, work, self.log, self._apply_generated, self._on_failed)

    def _apply_generated(self, results):
        self.set_busy(False)
        for kind, start, end, signs in results:
            user = self.project.user_signs_in(kind, start, end)
            keep = True
            if user:
                answer = ask_user_signs(self, kind, len(user))
                if answer == CANCEL:
                    self.log(f'{kind}: 반영 취소')
                    continue
                keep = answer == KEEP
            self.project.replace_range(kind, start, end, signs, keep_user=keep)
            self.log(f'{kind}: {len(signs)}개 생성 ({start:g} ~ {end:g}){" — 수정·수동 보존" if user and keep else ""}')
        self.model.refresh()
        self.log_fit()
        self.mark_dirty()

    def _on_failed(self, message):
        # 신호는 GUI 스레드에서 받는다 (MainWindow 메서드라 큐 연결)
        self.set_busy(False)
        self.log(f'[오류] {message}')
        QMessageBox.critical(self, self._fail_title, message)

    # ── 표지판 ───────────────────────────────────────────────────
    def on_delete_selected(self):
        ids = self.table.selected_ids()
        if not ids or self.busy:
            return
        for sid in ids:
            self.project.remove_sign(sid)
        self.model.refresh()
        self.mark_dirty()
        self.log(f'표지판 {len(ids)}개 삭제')

    def add_sign_dialog(self, station, kind):
        """표지판 추가 대화상자 (테스트에서 바꿔 끼운다)"""
        return AddSignDialog(self.service().sign_factory(), station, kind, self)

    def on_add_sign(self, station: float | None = None):
        """임의 위치 표지판 추가. 측점이 없으면 선택한 표지판 자리(없으면 선형 시작)에서 시작한다."""
        if self.busy:
            return
        selected = [s for sid in self.table.selected_ids() if (s := self.project.find(sid))]
        kind = selected[0].kind if selected else self._shown_kind()
        if station is None:
            if selected:
                station = selected[0].station
            else:
                try:
                    station = self.service().full_range()[0]
                except ValueError:
                    station = 0.0
        dialog = self.add_sign_dialog(station, kind)
        if not dialog.exec() or dialog.sign is None:
            return
        self.add_sign(dialog.sign)

    def add_sign(self, sign):
        self.project.add_sign(sign)
        self.model.refresh()
        self.table.select_ids([sign.id])
        self.mark_dirty()
        self.log(f'표지판 추가: {sign.kind} {sign.point} 측점 {sign.station:g}')

    def _shown_kind(self):
        """테이블 필터에 하나만 켜져 있으면 그 종류"""
        shown = [k for k, c in self.table.kind_checks.items() if c.isChecked()]
        return shown[0] if len(shown) == 1 else KINDS[0]

    def on_reset_offset(self):
        ids = self.table.selected_ids()
        changed = 0
        for sid in ids:
            sign = self.project.find(sid)
            if sign and (sign.x is not None or sign.y is not None):
                self.project.update_sign(sid, x=None, y=None)
                changed += 1
        if changed:
            self.model.refresh()
            self.table.select_ids(ids)
            self.mark_dirty()

    # ── 내보내기 ─────────────────────────────────────────────────
    def on_export(self):
        if self.busy:
            return
        try:
            self.service().check_export()
        except ValueError as e:
            QMessageBox.warning(self, '내보내기', str(e))
            return
        if not self.project.signs:
            QMessageBox.information(self, '내보내기', '내보낼 표지판이 없습니다. 먼저 생성하세요.')
            return
        self.set_busy(True)
        self._fail_title = '내보내기'
        self._job = start_worker(self, lambda log: self.service(log).export(), self.log,
                                 self._exported, self._on_failed)

    def _exported(self, kinds):
        self.set_busy(False)
        self.statusBar().showMessage(f'내보내기 완료: {", ".join(kinds)}', 8000)
