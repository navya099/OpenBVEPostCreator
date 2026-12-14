# OpenBVEPostCreator
OPENBVE용 선로제표 자동생성 및 편집도구 개발 프로젝트


BVE 선로제표(거리표·곡선표·기울기표) 오브젝트/구문 생성기.

## 구조

```
main.py                 진입점 (Tk GUI)
config.py               소스·작업 경로, 옵션 목록
assets/                 제표별 소스 에셋 (km_post|curve|pitch/<노선종류>/ 의 DXF·AI·CSV·텍스처)
controller/             AppController, AppState, 사전설정(PreRunSetup), MainRunner
common/
  base_generator.py     제너레이터 공통 템플릿: 디렉토리 준비 → 측점 계산 → 구조물 로드 → build → output_files
  generator_factory.py  제표 종류 → 제너레이터 매핑
  output_manager.py     .freeobj 구문/인덱스 파일 생성 + 결과 복사 공통 클래스
  bve_syntax.py         .freeobj 한 줄 생성, 회전/트랙모드 검증 등 BVE 구문 헬퍼
  info_format.py        정보 파일(.txt=BVE / .xlsx=Civil3D) 판별
kmpost/ curvepost/ gradepost/   제표별 빌더·프로세서·출력 매니저
infrastructure/         파일/CSV/DXF→이미지/구조물 엑셀 처리
gui/                    Tk 위젯 및 대화상자
tests/                  pytest
```

## 경로

- 소스 에셋: 저장소의 `assets/<km_post|curve|pitch>/<노선종류>/` 를 사용한다.
- 작업 폴더: OS 임시 폴더의 `bvepostcreator/<종류>/` (실행 시 비우고, 결과 복사 후 삭제).
- 결과물은 사용자가 고른 대상 폴더로 복사된다. 복사 대상은 오브젝트 CSV·구문 TXT와 그 CSV가 `LoadTexture`로 참조하는 텍스처뿐이며(중간 작업 파일·미사용 템플릿 제외),
  대상 폴더의 기존 파일은 지우지 않고 같은 이름만 덮어쓴다. 참조하는데 없는 텍스처가 있으면 로그에 경고한다.

새 제표 종류를 추가하려면 `BaseObjectGenerator`를 상속해 `NAME`, `PATHS`, `build()`, `output_files()`만 구현하고
`GeneratorFactory.GENERATORS` 와 `config.POST_TYPES` 에 등록한다.

## 측점 (파정·역방향)

- **오브젝트 위치는 항상 설계측점**(노선 파일과 같은 좌표)으로 쓴다. BVE 안에서의 측점 맞춤은 route.csv 의 `$Include(파일:오프셋)` 이 담당한다.
- **표지판 글자는 운영측점**이다.
  - 정방향 + 파정: 운영 = 설계 + 파정 값. 거리표는 운영측점 기준 200m(도시철도 100m) 배수 지점에 설치한다.
  - 역방향: 운영 = 역방향 시작 측점 + 설계 끝 측점 - 설계측점. "역방향 시작 측점"은 **설계 끝 지점의 운영측점**이며, 파정 값은 쓰지 않는다.
- 곡선표·기울기표는 위치를 설계측점 그대로 두고, 표지판에 적히는 측점 글자와 구조물 판정만 운영측점(설계 + 파정)으로 한다.
- 곡선표·기울기표 역방향: 위치와 오브젝트 템플릿 CSV는 설계 기준으로 두고, 표지판 **내용**은 운영 방향 기준으로 바꾼다.
  - 주요점 이름이 뒤바뀐다: SP↔PS, PC↔CP, BC↔EC, BVC↔EVC (파일명 `IP3_PS.csv` 등도 표지판 이름). IP/VIP 번호는 설계 번호 그대로.
  - 기울기는 부호가 반대이고 진입·진출이 바뀐다 (설계 진입 +3‰ → 운영 진출 -3‰). 오목·볼록은 그대로.
  - 일반철도 기울기표 거리(L)는 운영 방향으로 다음 VIP까지, 즉 설계상 이전 VIP까지의 거리.
  - 도시철도 완화곡선장(TCL)은 그 자리의 완화곡선 길이, 속도제한표는 운영 방향 원곡선 시작(설계 CP/EC 자리)에 붙는다.
  - 구조물 판정은 설계측점(역방향에서는 파정을 쓰지 않음).
- BVE pitch 입력의 종곡선은 계단식 기울기라, 종곡선 진입 기울기는 직전 구간의 마지막 기울기로 잡는다 (구간 첫 계단값이 아니다).
- 종곡선 판별 (BVE pitch): 75m 안에 이어진 기울기 변화점을 한 구간으로 묶고, 진출 기울기 전의 값들이 모두 진입~진출 기울기 **사이**면 종곡선이다 (계단 1개짜리 짧은 종곡선 포함). 첫 값이 그 범위 밖이면 종곡선 없는 변화점으로 떼어 내고 나머지를 다시 본다.
- 종곡선 BVC/EVC (BVE pitch): 계단값을 만드는 방식이 두 가지다. 구간 평균(첫·마지막 계단이 일부만 진행)이면 첫·마지막 계단 측점이 BVC/EVC, 점 샘플(첫 계단이 정확히 한 계단 진행)이면 BVC 는 첫 계단보다 한 계단 앞, EVC 는 마지막 계단 + 남은분이다. 반경 R = L / 기울기차.
  - 한계: BVE pitch 는 25m 간격이라 기울기 차이가 정수 ‰ 가 아니거나 계단이 불규칙한 종곡선은 반경이 ±3% 정도 어긋날 수 있다. 정확한 반경이 필요하면 Civil3D 종단 엑셀 입력을 쓴다.
- 화면에서: 시작/끝 측점은 설계측점으로 입력한다. "역방향"을 체크하면 파정 입력이 비활성화되고 "역방향 시작 측점"이 활성화된다.
  입력란 아래 미리보기에 설계 시작/끝 지점의 표지판 측점(운영측점)이 표시된다.
- 설치 범위는 [시작, 끝) 이다 (끝 측점 위의 표지판은 다음 구간 몫).
- `tests/test_brokenchain.py` 가 서해선 홍성~송산 1~3공구 샘플(`tests/fixtures/seohae/`)과 출력이 같은지 검증한다.

## 에셋 메모

- 일반철도 곡선표는 완화곡선 시·종점(SP, PS)에만 설치한다. `PC_*.csv`, `CP_*.csv` 는 의도적으로 빈 오브젝트다.
- 일반철도 곡선표는 터널 구간에 설치하지 않는다 (`curvepost/curve_processor.py` 의 `NO_CURVE_POST_STRUCTURES`).
  시·종점은 같은 메시이며 종점 CSV는 시점 CSV 끝에 `RotateALL 180` + `TranslateALL -6` 을 붙인 것이다.
- 일반철도 곡선표 오브젝트는 고정 텍스처 `curve.png` 와 반경 이미지(`R.png` → `곡선표.dxf` 로 생성)만 쓴다.
  측점 표지판 AI 템플릿은 준고속·고속철도만 사용한다 (`SP.png` 등으로 변환해 텍스처로 씀).
- 준고속철도 곡선표 오브젝트는 하나의 기둥에 고속철도용 표지(표지면)와 일반철도용 표지(뒷판 `curve.png` + 반경판 `R.png`)가 함께 있다.
  부품으로 나뉘어 있다 (아래 "부품 조립식 템플릿"). 교량 EC 반경판의 텍스처가 `6000.png` 로 잘못 들어가 반경 이미지가 안 나오던 문제는 분리하면서 `R.png` 로 고쳤다.
- 템플릿 CSV가 참조하지만 생성 시 항상 교체되는 자리표시 텍스처(`R.png`, `km표.png`, `m표.png`)는 템플릿을 열어 볼 수 있도록 남겨 둔다.
- 기울기표: 종곡선 DXF(`BVC/VIP/EVC.dxf`)는 준고속·고속철도만, 터널·도시철도 기울기표 이미지는 코드에서 새로 그린다.
  곡선표 터널용 반경 이미지도 코드에서 새로 그린다 (`곡선표-터널용.dxf` 없음).
- 준고속·고속철도 곡선표 AI 템플릿의 `C : 150` 은 자리 표시다. 생성할 때 `150` 을 지우고 그 IP의 실제 캔트(mm)를 쓴다. 캔트 정보가 없으면(0) `C : 0`.
- 곡선 정보 파일(curve_info)의 캔트는 m 단위(0.14 = 140mm)로 읽어 mm로 바꾼다. 1 이상 값은 이미 mm로 본다.

## 부품 조립식 템플릿

오브젝트는 **기초 · 기둥 · 표지판** 부품을 따로 두고 조립한다 (현재 준고속철도 곡선표, 다른 제표·노선은 차례로 옮길 예정).

```
assets/curve/준고속철도/
  assembly.json          템플릿 이름(SP_토공용 …) → [{"부품": "기둥/기둥_1.88m", "위치": [x, y, z]}, …]
  parts/기초/*.csv        콘크리트 기초, 베이스 플레이트
  parts/기둥/*.csv
  parts/표지판/*.csv      표지면(표지 텍스처 + 알루미늄 판), 반경판(R.png), 뒷판(curve.png), 부속(브래킷)
```

- 부품 CSV는 기준점 (x 가운데, y 맨 아래, z 가운데)이 원점인 좌표다. `위치` 만큼 옮겨서 조립한다.
- 표지면 텍스처는 부품에 `표지.png` 로 적고, 조립할 때 템플릿의 주요점 이름(`SP.png` 등)으로 바뀐다. 그래서 SP/BC/EC가 같은 표지면 부품을 쓴다.
- 통짜 템플릿 CSV(`SP_토공용.csv`)가 있으면 그것을 쓰고, 없으면 `assembly.json` 으로 조립한다 (`infrastructure/assembly.py`).
- 통짜 CSV를 부품으로 나누기: `python tools/split_parts.py assets/<제표>/<노선>` (미리보기) → `--apply`.
  같은 모양 부품은 하나로 합치고, 조립 결과가 원래 CSV와 1.5mm 안에서 같은지 검증한 뒤에만 쓴다.

## 테스트

```
pip install -r requirements.txt
python -m pytest tests
```

- `tests/test_e2e_assets.py` 는 `assets/` 로 노선 4종 × 제표 3종을 실제로 생성해 본다.
  Windows 폰트가 없는 환경에서는 설치된 한글 폰트로 대신 그린다.
- `tests/test_brokenchain.py`, `tests/test_honam_sample.py` 는 myopenbveroutes 샘플 노선(서해선, 용산목포KTX)의
  제표 파일과 생성 결과를 비교한다.
- `tests/test_gui_smoke.py` 는 실제 Tk 창을 띄워 위젯 구성과 '작업 시작' → 생성 완료 흐름을 확인한다.
  tkinter가 없거나 디스플레이가 없으면 건너뛴다. 리눅스 서버/CI에서는 Xvfb로 실행한다.

```
# Ubuntu: Xft(한글 폰트)를 지원하는 시스템 Tk 사용
sudo apt-get install python3-tk python3-venv xvfb fonts-wqy-zenhei
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
xvfb-run -a .venv/bin/python -m pytest tests
```
