from common.bve_syntax import freeobj_line, object_folder_from, rotation_for, validate_track_mode


class KMBVESyntaxFactory:
    """거리표 BVE 구문 생성기"""
    def __init__(self, first_index=4025):
        self.first_index = first_index

    def create(self, i, sign, target_directory, track_mode, offset, track_index, track_direction,
               sub_offset=None):
        """offset: 이 표지판의 (x, y) — 구조물 기본값 또는 표지판별 값. sub_offset: 복선 상선 (None 이면 같다)"""
        index = self.first_index + i
        return (
            self.create_km_index_data(index, sign, target_directory),
            self.create_km_post_data(index, sign, track_mode, offset, track_index, track_direction, sub_offset)
        )

    @staticmethod
    def create_km_index_data(idx, sign, target_directory):
        return f'.freeobj({idx}) {object_folder_from(target_directory)}/{sign.name}.csv\n'

    @staticmethod
    def create_km_post_data(idx, sign, track_mode, offset, track_index, track_direction,
                            sub_offset=None):
        validate_track_mode(track_mode)
        x_offset, y = offset
        struc = sign.structure

        def line(track):
            direction = track_direction[track]
            x, height = sub_offset if track == 'sub' and sub_offset is not None else offset
            return freeobj_line(sign.station, track_index[track], idx,
                                direction * x, height, rotation_for(direction))

        if track_mode == 'double':
            return f',;구조물={struc}\n,;하선\n{line("main")},;상선\n{line("sub")}'
        # 단선: 주석을 같은 줄에 붙인다
        direction = track_direction['main']
        return freeobj_line(sign.station, track_index['main'], idx,
                            direction * x_offset, y, rotation_for(direction), struc)
