import fitz

from infrastructure.filemanager import FileSystemService
from curvepost.train.post_data import TrainPostData
from curvepost.train.text_layout_service import TextLayoutService

# 원곡선 구간(PC/CP/BC/EC) AI 템플릿에 캔트 자리 표시로 들어 있는 고정 글자 ('C : 150')
CANT_PLACEHOLDER = '150'
TEXT_SIZE = 160.15
WHITE = (1, 1, 1)


class TrainProcessor:
    """일반철도, 준고속철도, 고속철도용"""
    def __init__(self, source_directory: str, work_directory: str):
        self.source_directory = source_directory
        self.work_directory = work_directory

    def process(self, post_data: TrainPostData):
        ai_file = FileSystemService.find_file(self.source_directory, post_data.curvetype + '.AI')
        doc = fitz.open(ai_file)

        x_pt, y_pt = TextLayoutService.calculate_position(post_data.station, post_data.curvetype)

        # 정수부 3자리(100km 이상) 측점은 그대로 쓰면 표지판 오른쪽 밖으로 나가므로 가로로만 좁힌다
        width = fitz.get_text_length(post_data.station, fontname='helv', fontsize=TEXT_SIZE)
        scale = TextLayoutService.horizontal_scale(width, x_pt)
        morph = (fitz.Point(x_pt, y_pt), fitz.Matrix(scale, 1)) if scale < 1 else None

        for page in doc:
            page.insert_text((x_pt, y_pt), post_data.station,
                             fontname="helvetica", fontsize=TEXT_SIZE, color=WHITE, morph=morph)
            self._write_cant(page, post_data.cant)

        return doc  # 저장은 OutputManager에서 담당

    @staticmethod
    def _write_cant(page, cant: str):
        """템플릿의 고정 캔트 글자(150)를 지우고 실제 캔트(mm)를 같은 기준선에 쓴다"""
        span = next((sp for b in page.get_text('dict')['blocks'] for ln in b.get('lines', ())
                     for sp in ln['spans'] if sp['text'].strip() == CANT_PLACEHOLDER), None)
        if span is None:
            return  # 완화곡선 시·종점(SP/PS) 템플릿에는 캔트 표기가 없다
        page.add_redact_annot(fitz.Rect(span['bbox']), fill=False)  # 글자만 지우고 배경은 그대로
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
        page.insert_text(span['origin'], cant, fontname="helvetica", fontsize=span['size'], color=WHITE)
