"""오래 걸리는 작업(생성 계산·내보내기)을 작업 스레드에서 실행"""
from PySide6.QtCore import QObject, QThread, Signal


class Worker(QObject):
    """fn(log) 을 작업 스레드에서 실행. log 는 어느 스레드에서 불러도 되는 신호."""
    log = Signal(str)
    finished = Signal(object)      # fn 의 반환값
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            result = self.fn(self.log.emit)
        except Exception as e:      # 작업 실패는 화면에 알린다
            self.failed.emit(f'{type(e).__name__}: {e}' if not str(e) else str(e))
            return
        self.finished.emit(result)


def start_worker(parent, fn, on_log, on_finished, on_failed):
    """스레드를 만들어 시작하고 (thread, worker) 반환. 끝나면 스레드는 스스로 정리된다."""
    thread = QThread(parent)
    worker = Worker(fn)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.log.connect(on_log)
    worker.finished.connect(on_finished)
    worker.failed.connect(on_failed)
    for done in (worker.finished, worker.failed):
        done.connect(thread.quit)
    thread.finished.connect(worker.deleteLater)
    thread.finished.connect(thread.deleteLater)
    thread.start()
    return thread, worker
