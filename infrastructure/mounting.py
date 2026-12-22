"""터널 벽 부착 표지판의 설치 높이 (철도설계참고도 궤도편 KR SD C-14090)

터널 템플릿(*_터널용)은 기둥이 없고 표지 판만 있다. 원래 메시는 판 중심 언저리가 원점이라
offset y = 0 이면 표지판이 레일면 높이에 붙는다. 템플릿을 읽을 때 기준 판의 아래 끝이
참고도의 설치 높이(레일면 기준)에 오도록 전체를 올린다 — 그래서 터널 템플릿의 원점은
**벽 쪽, 레일면 높이**가 되고(토공·교량 템플릿의 '기둥 아래'와 같은 뜻), 구조물 offset y 는
그 위로 더 올리거나 내리는 조정값이다.

참고도 설치 높이 (레일면 → 판 아래 끝):
  - 거리표 (KM표·M표 터널용, C-14090-03·07): 2.0 m
  - 곡선표 (터널용, C-14090-10): 1.5 m
  - 기울기표·종곡선표 (터널용, C-14090-13 NOTE 2): 기울기표 2.0 m, 종곡선표 1.5 m
기준 판:
  - 주요점 이름 텍스처(km표.png, SP.png, BVC.png …)의 판 — 거리표 2.0, 곡선표·종곡선표(BVC·VIP·EVC) 1.5
  - 그 판이 없고 기울기판(VIP_기울기표.png)만 있으면(일반·도시철도 VIP) 기울기표 2.0
  준고속 VIP 처럼 종곡선 판과 기울기판이 같이 있으면 종곡선 판을 1.5 에 맞추고, 기울기판은 원래 메시의
  간격대로 따라 올라간다 (아래 끝 1.998 m — 참고도 2.0 과 맞는다).
"""
TUNNEL_SUFFIX = '_터널용'
KM_HEIGHT = 2.0          # 거리표
CURVE_HEIGHT = 1.5       # 곡선표
VCURVE_HEIGHT = 1.5      # 종곡선표 (BVC·VIP·EVC 표지면)
GRADE_HEIGHT = 2.0       # 기울기표 (기울기판)
GRADE_TEXTURE = 'VIP_기울기표.png'

POINT_HEIGHT = {'km표': KM_HEIGHT, 'm표': KM_HEIGHT,
                **{p: CURVE_HEIGHT for p in ('SP', 'PC', 'CP', 'PS', 'BC', 'EC')},
                **{p: VCURVE_HEIGHT for p in ('BVC', 'VIP', 'EVC')}}


def is_tunnel(template_name: str) -> bool:
    return template_name.endswith(TUNNEL_SUFFIX)


def tunnel_lift(lines: list[str], template_name: str) -> float:
    """터널 템플릿을 올릴 높이 (m). 터널 템플릿이 아니거나 기준 판이 없으면 0."""
    if not is_tunnel(template_name):
        return 0.0
    from infrastructure.csvmesh import parse_csv_mesh
    point = template_name[:-len(TUNNEL_SUFFIX)]
    parts = parse_csv_mesh(lines)

    def bottom(texture):
        ys = [v[1] for part in parts if part.texture == texture for v in part.vertices]
        return min(ys) if ys else None

    for texture, height in ((f'{point}.png', POINT_HEIGHT.get(point)), (GRADE_TEXTURE, GRADE_HEIGHT)):
        low = bottom(texture)
        if height is not None and low is not None:
            return round(height - low, 6)
    return 0.0


def lift_lines(lift: float, template_name: str) -> list[str]:
    """CSV 끝에 붙일 줄 — 앞에서 만든 메시 전체를 lift 만큼 올린다 (TranslateAll)"""
    if not lift:
        return []
    return [f'; 터널 설치 높이: {template_name} 기준 판 아래 끝을 레일면 위로 (원점 = 벽 쪽 레일면 높이)\n',
            f'TranslateAll, 0, {lift:g}, 0\n']
