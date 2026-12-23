from model.curve.curve_object_data import CurveObjectDATA


class CurveObjectFactory:
    def __init__(self, offset):
        self.offset = offset

    def create(self, ip, sign, object_index, object_folder):
        return CurveObjectDATA(
            no=ip.IPNO,
            curvetype=sign.point,
            structure=sign.structure,
            station=sign.station,
            object_index=object_index,
            filename=sign.name,
            object_path=object_folder,
            speed=sign.params['speed'],
            offset=sign.offset(self.offset),
            sub_offset=sign.offset(self.offset, 'sub'),
            rotation=0
        )
