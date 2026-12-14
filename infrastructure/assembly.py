"""부품(기초·기둥·표지판) 조립식 오브젝트 템플릿

에셋 폴더 구조 (예: assets/curve/준고속철도)::

    assembly.json          템플릿 이름 → 놓을 부품과 위치
    parts/기초/*.csv        콘크리트 기초, 베이스 플레이트
    parts/기둥/*.csv        기둥
    parts/표지판/*.csv      표지판 (뒷판, 표지면, 반경판, 브래킷 등)

부품 CSV는 BVE CSV 메시 블록(CreateMeshBuilder …)을 부품 기준점이 원점인 좌표로 담는다.
기준점은 부품 외곽의 (x 가운데, y 맨 아래, z 가운데)다. 조립할 때 assembly.json의 위치만큼 옮긴다.

표지면 텍스처는 부품에 ``표지.png`` 로 적어 두고, 조립할 때 템플릿의 주요점 이름(SP_토공용 → ``SP.png``)으로
바꾼다. 그 뒤의 텍스처 치환(``SP.png`` → ``IP3_SP.png`` 등)은 일반 템플릿과 같다.

assembly.json 예::

    {
      "SP_토공용": [
        {"부품": "기초/콘크리트기초", "위치": [-3.3, -1.157, 0.0]},
        {"부품": "기둥/기둥_1.5m", "위치": [-3.3, -1.157, 0.0]},
        {"부품": "표지판/판_200", "위치": [-3.313, 0.143, -0.025]}
      ]
    }
"""
import json
import os

ASSEMBLY_FILE = 'assembly.json'
PARTS_DIR = 'parts'
SIGN_TEXTURE = '표지.png'
_DECIMALS = 4


def load_assembly(source_directory: str) -> dict:
    path = os.path.join(source_directory, ASSEMBLY_FILE)
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith('_')}


def has_assembly(source_directory: str, template_name: str) -> bool:
    return template_name in load_assembly(source_directory)


def assemble_lines(source_directory: str, template_name: str) -> list[str]:
    """조립한 템플릿 CSV 내용 (줄 목록, 줄바꿈 포함)"""
    entries = load_assembly(source_directory).get(template_name)
    if entries is None:
        raise FileNotFoundError(f'{template_name}: 템플릿 CSV도, {ASSEMBLY_FILE} 조립 정보도 없습니다')
    sign_texture = f'{template_name.split("_")[0]}.png'
    lines = [f';{template_name} — {ASSEMBLY_FILE} 로 조립\n']
    for entry in entries:
        part_path = os.path.join(source_directory, PARTS_DIR, *entry['부품'].split('/')) + '.csv'
        lines.append(f';부품 {entry["부품"]} @ {entry["위치"]}\n')
        for line in translate_lines(read_lines(part_path), entry['위치']):
            if line.split(',')[0].strip().lower() == 'loadtexture':
                line = line.replace(SIGN_TEXTURE, sign_texture)
            lines.append(line)
    return lines


def read_lines(path: str) -> list[str]:
    with open(path, encoding='utf-8') as f:
        lines = f.readlines()
    if lines and not lines[-1].endswith('\n'):
        lines[-1] += '\n'
    return lines


def translate_lines(lines: list[str], offset) -> list[str]:
    """AddVertex 좌표만 offset만큼 옮긴다 (법선 등 나머지는 그대로)"""
    dx, dy, dz = offset
    if not (dx or dy or dz):
        return list(lines)
    out = []
    for line in lines:
        parts = line.rstrip('\n').split(',')
        if parts[0].strip().lower() == 'addvertex' and len(parts) >= 4:
            xyz = [float(parts[i]) + d for i, d in zip((1, 2, 3), (dx, dy, dz))]
            parts[1:4] = [f' {fmt(v)}' for v in xyz]
            line = ','.join(parts) + '\n'
        out.append(line)
    return out


def fmt(value: float) -> str:
    """좌표 표기: 소수 4자리까지, 뒤 0 제거"""
    text = f'{round(value, _DECIMALS):.{_DECIMALS}f}'.rstrip('0').rstrip('.')
    return '0.0' if text in ('-0', '0', '') else (text if '.' in text else text + '.0')
