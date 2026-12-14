class TextLayoutService:
    """텍스트 좌표 계산 서비스"""
    @staticmethod
    def calculate_position(station: str, curvetype: str):
        text_parts = station.split('.')
        digit = len(text_parts[0]) if len(text_parts) == 2 else 0

        if digit == 1:
            cooradjust = 20
        elif digit == 2:
            cooradjust = 0
        elif digit == 3:
            cooradjust = -10
        else:
            cooradjust = 0

        if curvetype in ['PC', 'CP', 'BC', 'EC']:
            x, y = 121 + cooradjust, 92
        else:
            x, y = 121 + cooradjust, 115

        return x * 2.83465, y * 2.83465  # mm → pt 변환

    # 측점 글자가 넘지 말아야 할 오른쪽 끝 (pt). 정수부 2자리 측점이 끝나는 자리와 같다 (페이지 너비 850pt).
    RIGHT_LIMIT = 833.0

    @staticmethod
    def horizontal_scale(text_width: float, x: float) -> float:
        """글자가 오른쪽 끝을 넘으면 가로로만 좁힐 배율 (넘지 않으면 1)"""
        available = TextLayoutService.RIGHT_LIMIT - x
        return min(1.0, available / text_width) if text_width > 0 else 1.0
