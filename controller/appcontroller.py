from controller.dialogs import DialogService
from controller.mainrunner import MainRunner
from controller.prerunsetup import PreRunSetup
from controller.state import AppState


class AppController:
    def __init__(self, dialogs: DialogService):
        self.state = AppState()
        self.dialogs = dialogs
        self._logger = None

    def set_logger(self, logger_func):
        self._logger = logger_func

    def log(self, msg):
        if self._logger:
            self._logger(msg)

    def select_directory(self, state_attr: str, title: str):
        """공통 경로 선택 메서드"""
        path = self.dialogs.select_directory(title)
        if not path:
            self.log(f"❌ {title} 선택 취소")
            return False

        setattr(self.state, state_attr, path)
        self.log(f"{title} 선택됨: {path}")
        return True

    def select_file(self, state_attr: str, title: str, file_ext):
        """공통 파일 선택 메서드"""
        path = self.dialogs.select_file(title, file_ext=file_ext)
        if not path:
            self.log(f"❌ {title} 선택 취소")
            return False

        setattr(self.state, state_attr, path)
        self.log(f"{title} 선택됨: {path}")
        return True

    def set_structure_excelfile(self):
        self.select_file('structure_excel_path', '구조물 파일', '.xlsx')

    def set_target_directory(self):
        self.select_directory('target_directory', '대상 디렉토리')

    def set_alignment_path(self):
        self.select_file('alignment_path', '선형 파일(bve_alignment.txt) 선택', '*.*')

    def prepare(self) -> bool:
        """사전작업 (노선/제표 선택, 설정 검증). 대화상자를 띄우므로 GUI(메인) 스레드에서 호출."""
        try:
            setup = PreRunSetup(dialogs=self.dialogs, state=self.state, logger=self.log)
            if not setup.run():
                self.log("사전 설정 실패")
                return False
            return True
        except Exception as ex:
            self.log(f'치명적 실행 에러: {ex}')
            return False

    def execute(self):
        """제표 생성. 대화상자를 쓰지 않으므로 작업 스레드에서 호출해도 된다."""
        try:
            MainRunner(state=self.state, logger=self.log, generator_type=self.state.posttype).run()
        except Exception as ex:
            self.log(f'치명적 실행 에러: {ex}')

    def run(self):
        """사전작업 + 생성 (동기 실행)"""
        if self.prepare():
            self.execute()

    def set_offset(self):
        result = self.dialogs.open_offset_setting()
        if result:
            self.state.offset = result
            self.log(f"오프셋 설정 완료: {result}")

    def update_state(self, gui_state: dict):
        for key, value in gui_state.items():
            setattr(self.state, key, value)
        self.log("상태 설정 완료")

    def set_track(self):
        result = self.dialogs.open_track_setting()
        if result:
            self.state.track_mode = result["mode"]
            self.state.track_direction = result["direction"]
            self.state.track_distance = result["distance"]
            self.state.track_index = result["index"]
            self.log(f"트랙 설정 완료: {result}")

