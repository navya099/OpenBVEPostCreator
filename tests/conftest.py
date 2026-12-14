import os
import sys

import pytest
from PIL import ImageFont

# 프로젝트 루트(bvepostcreator)를 import 경로에 추가
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


# Windows 전용 폰트(c:/windows/fonts/...)가 없는 환경에서 대신 쓸 한글 폰트
_FALLBACK_FONTS = [
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
    'c:/windows/fonts/malgun.ttf',
]
FALLBACK_FONT = next((f for f in _FALLBACK_FONTS if os.path.exists(f)), None)


@pytest.fixture
def fallback_font(monkeypatch):
    original = ImageFont.truetype

    def truetype(font, size=10, *args, **kwargs):
        try:
            return original(font, size, *args, **kwargs)
        except OSError:
            return original(FALLBACK_FONT, size)

    monkeypatch.setattr(ImageFont, 'truetype', truetype)
