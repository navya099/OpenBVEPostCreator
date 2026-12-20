"""오래 걸리는 작업(생성 계산·내보내기)을 작업 스레드에서 실행

QThread 를 상속해 run() 에서 fn 을 부른다. 신호는 QThread 객체(GUI 스레드 소속)의 것이라
작업 스레드에서 emit 하면 GUI 스레드의 받는 쪽으로 큐 연결된다.
객체 정리는 GUI 스레드에서 한다 (끝난 뒤 wait() → 참조 해제). deleteLater 를 작업 스레드 쪽에서
일으키면 PySide 래퍼 정리가 다른 스레드에서 GIL 을 잡아 교착될 수 있다.

같은 이유로 작업이 도는 동안 파이썬 순환 GC 를 멈춘다. 자동 GC 는 아무 스레드에서나 돌아서,
닫힌 창 같은 Qt 객체 쓰레기가 작업 스레드에서 지워지면 GUI 스레드와 교착된다.
시작 전·끝난 뒤에 GUI 스레드에서 직접 모은다.
"""
import gc

from PySide6.QtCore import QThread, Signal


class WorkerThread(QThread):
    log = Signal(str)
    succeeded = Signal(object)     # fn 의 반환값
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            result = self.fn(self.log.emit)
        except Exception as e:      # 작업 실패는 화면에 알린다
            self.failed.emit(str(e) or type(e).__name__)
            return
        self.succeeded.emit(result)


def start_worker(parent, fn, on_log, on_finished, on_failed) -> WorkerThread:
    """작업 스레드를 시작한다. 받는 쪽(on_*)은 GUI 스레드에서 불린다 — QObject 메서드를 넘길 것."""
    gc.collect()
    thread = WorkerThread(fn, parent)
    thread.gc_was_enabled = gc.isenabled()
    gc.disable()
    thread.log.connect(on_log)
    thread.succeeded.connect(on_finished)
    thread.failed.connect(on_failed)
    thread.start()
    return thread


def finish_worker(thread: WorkerThread):
    """끝난 작업 스레드를 GUI 스레드에서 정리하고 GC 를 되돌린다."""
    thread.wait()
    if thread.gc_was_enabled:
        gc.enable()
    gc.collect()
    thread.deleteLater()     # 스레드 객체는 GUI 스레드 소속 → 여기 이벤트 루프에서 지운다
