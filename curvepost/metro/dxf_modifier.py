import ezdxf

# 곡선 종류 글자를 넣을 레이어 (글자 수별)
_LETTER_LAYERS = {
    2: ('제원문자-앞', '제원문자-뒤'),                   # BC, EC
    3: ('제원문자-앞', '제원문자-중간', '제원문자-뒤'),  # BTC, BCC, ECC, ETC
}
# 곡선 종류별로 표시할 제원 레이어
_SPEC_LAYERS = {
    'BC': ('R', 'C', 'S'), 'EC': ('R', 'C', 'S'),
    'BCC': ('R', 'C', 'S'), 'ECC': ('R', 'C', 'S'),
    'BTC': ('TCL',), 'ETC': ('TCL',),
}


class DXFModifier:
    """도시철도 곡선표/속도제한표 DXF 템플릿(assets/curve/도시철도) 수정"""

    @staticmethod
    def modify_curve_dxf(origin_file_path, new_file_path,
                         current_curve_type, current_radius,
                         current_cant, slack, tcl_value) -> bool:
        """곡선표.dxf 의 해당 레이어를 켜고 텍스트를 교체

        Args:
            current_curve_type: 도시철도 표기 곡선 종류 (BTC, BCC, ECC, ETC, BC, EC)
            current_radius / current_cant / slack: 'R=250', 'C=0', 'S=0' 형식 문자열
            tcl_value: 'TCL=74' 형식 문자열 (BTC/ETC에서만 사용)
        """
        try:
            if current_curve_type not in _SPEC_LAYERS:
                raise ValueError(f"지원하지 않는 곡선 종류: {current_curve_type}")

            doc = ezdxf.readfile(origin_file_path)
            msp = doc.modelspace()

            texts = dict(zip(_LETTER_LAYERS[len(current_curve_type)], current_curve_type))
            spec_values = {'R': current_radius, 'C': current_cant, 'S': slack, 'TCL': str(tcl_value)}
            texts.update({layer: spec_values[layer] for layer in _SPEC_LAYERS[current_curve_type]})

            for layer in texts:
                doc.layers.get(layer).on()
            for entity in msp.query("TEXT"):
                if entity.dxf.layer in texts:
                    entity.dxf.text = texts[entity.dxf.layer]

            doc.saveas(new_file_path)
            return True
        except Exception as e:
            print(f"❌ DXF 텍스트 교체 실패: {e}")
            return False

    @staticmethod
    def modify_speed_limit_dxf(speedfile_path, modified_speedfile_path,
                               radius, speed_value) -> bool:
        """속도제한표.dxf 의 제한속도(V)와 곡선반경(R) 텍스트를 교체"""
        try:
            doc = ezdxf.readfile(speedfile_path)
            msp = doc.modelspace()
            texts = {'V': str(speed_value), 'R': str(int(radius))}
            for entity in msp.query("TEXT"):
                if entity.dxf.layer in texts:
                    entity.dxf.text = texts[entity.dxf.layer]
            doc.saveas(modified_speedfile_path)
            return True
        except Exception as e:
            print(f"❌ 속도 제한 DXF 텍스트 교체 실패: {e}")
            return False
