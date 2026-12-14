from model.curve.curve_object_data import CurveObjectDATA


class CurveObjectFactory:
    def __init__(self, offset):
        self.offset = offset

    def create(self, ip, curvetype, structure, station, object_index, img_f_name, object_folder, speed,
               placement=None):
        """placement: 조립 템플릿의 설치점에서 얻은 (옆 거리, y). 없으면 구조물별 offset."""
        return CurveObjectDATA(
            no=ip.IPNO,
            curvetype=curvetype,
            structure=structure,
            station=station,
            object_index=object_index,
            filename=img_f_name,
            object_path=object_folder,
            speed=speed,
            offset=tuple(placement) if placement else (self.offset[structure][0], self.offset[structure][1]),
            rotation=0
        )
