# fret_dance/tools/strings.py
"""FretDance 乐器独有工具 —— 生成弦 shape key（迁移自 fret_dance_blender/tools/moveString.py）

弦创建、移动与 shape key 生成。提供纯函数 create_string_with_shape_keys() 与
执行算子 music_doll.tool_fret_dance_create_string。
"""
from ...common import ui_utils
from ...common import performer_utils
import re

import bpy  # type: ignore
import bmesh  # type: ignore
import mathutils  # type: ignore

from ...common import i18n
T = i18n.T
bl_label_set = i18n.bl_label_set


# 推拉弦：12 品最松，向低把位递减到 1 品为零；高把位向 24 品方向继续递减。
BEND_REFERENCE_FRET = 12
BEND_ZERO_LOW_FRET = 1
BEND_ZERO_HIGH_FRET = 24
BEND_MAX_FRET = 20
# 单根独立弦没有同向相邻弦可量时，按弦长取参考推拉距离；数值接近常见琴在第 12 品处的弦距。
BEND_REFERENCE_LENGTH_RATIO = 0.015
# 同一截面各顶点沿弦向的投影几乎相同，不同截面之间才隔着一个明显的间距。
_RING_PROJECTION_GAP = 0.001
_STRING_VIBRATION_KEY_PATTERN = re.compile(r"^s(\d+)fret(\d+)(up|down)$")
_BEND_FRET12_KEY_PATTERN = re.compile(r"^s(\d+)fret12bend$")


def move_string(offset, direction_vector=None, ratio=1.0, suffix=""):
    """移动选中的顶点（offset: 移动距离；direction_vector: 方向；ratio: 衰减系数）"""
    print(f"=== move_string 开始 ===")
    print(
        f"参数: offset={offset}, direction_vector={direction_vector}, ratio={ratio}")

    if bpy.context.object.mode != 'EDIT':
        bpy.ops.object.mode_set(mode='EDIT')

    bm = bmesh.from_edit_mesh(bpy.context.object.data)
    bm.verts.ensure_lookup_table()

    if direction_vector is None:
        try:
            p0_obj = bpy.data.objects[performer_utils.resolve(
                'Fret_P0', suffix)]
            p1_obj = bpy.data.objects[performer_utils.resolve(
                'Fret_P1', suffix)]

            p0_pos = p0_obj.location
            p1_pos = p1_obj.location
            direction_vector = p0_pos - p1_pos

            if direction_vector.length > 0:
                direction_vector.normalize()
            else:
                direction_vector = mathutils.Vector((0, 1, 0))

            current_obj_matrix = bpy.context.object.matrix_world.to_3x3()
            local_direction_vector = current_obj_matrix.inverted() @ direction_vector
            local_direction_vector.normalize()
            direction_vector = local_direction_vector
            print(f"使用 p1->p0 向量作为方向: {direction_vector}")
        except KeyError:
            direction_vector = mathutils.Vector((0, 1, 0))
            print("警告: p0 或 p1 对象不存在，使用默认方向")

    selected_points = [v for v in bm.verts if v.select]
    print(f"选择顶点数量: {len(selected_points)}")

    if not selected_points:
        print("没有选择顶点")
        return

    center = mathutils.Vector()
    for v in selected_points:
        center += v.co
    center /= len(selected_points)

    max_distance = 0
    for v in selected_points:
        distance = (v.co - center).length
        if distance > max_distance:
            max_distance = distance

    moved_count = 0
    for v in selected_points:
        distance = (v.co - center).length
        if max_distance > 0:
            ratio_val = (max_distance - distance) / max_distance
            ratio_val = ratio_val ** 2 * ratio
        else:
            ratio_val = ratio

        move_offset = direction_vector * offset * ratio_val
        v.co += move_offset
        moved_count += 1

    bmesh.update_edit_mesh(bpy.context.object.data)
    print(f"移动了 {moved_count} 个顶点")
    print(f"=== move_string 结束 ===")


def calculate_fret_positions(num_fret):
    """计算品格位置"""
    string_length = 1.0
    fret_position = string_length - (string_length / (2 ** (num_fret / 12.0)))
    return fret_position


def find_closest_division(fret_position, num_divisions):
    """找到最近的细分线"""
    division_size = 1.0 / num_divisions
    closest_division = round(fret_position / division_size)
    return int(closest_division)


def get_vertices_by_divisions(obj, all_vertices, num_divisions, deselected_vertices_num):
    """根据分割数获取顶点（按世界坐标 Z 轴排序，返回从 deselected 开始的顶点）"""
    vertex_positions = []
    for i, v in enumerate(all_vertices):
        world_coord = obj.matrix_world @ v.co
        vertex_positions.append((i, world_coord.z, v))

    vertex_positions.sort(key=lambda v: v[1], reverse=True)
    sorted_vertices = [v[2] for v in vertex_positions]

    start_idx = deselected_vertices_num
    result = sorted_vertices[start_idx:]
    return result


def generate_shape_keys_for_direction(
        obj, all_vertices, num_divisions, offset, direction_suffix,
        string_index, frets_info, vertices_per_loop, direction_vector):
    """为特定方向生成混合形状"""
    if not obj.data.shape_keys:
        obj.shape_key_add(name='Basis')

    for fret in range(0, 21):
        fret_info = frets_info[fret]
        closest_division = fret_info['closest_division']

        target_name = f"{obj.name}_fret{fret}{direction_suffix}"

        bpy.ops.object.mode_set(mode='OBJECT')
        new_obj = obj.copy()
        new_obj.data = obj.data.copy()
        new_obj.animation_data_clear()
        new_obj.name = target_name
        bpy.context.collection.objects.link(new_obj)

        bpy.ops.object.select_all(action='DESELECT')
        bpy.context.view_layer.objects.active = new_obj
        new_obj.select_set(True)

        deselected_vertices_num = closest_division * vertices_per_loop
        vertices_to_move = get_vertices_by_divisions(
            new_obj, all_vertices, num_divisions, deselected_vertices_num)

        if vertices_to_move:
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='DESELECT')

            bm = bmesh.from_edit_mesh(new_obj.data)
            bm.verts.ensure_lookup_table()

            for v in vertices_to_move:
                bm.verts[v.index].select = True
            bmesh.update_edit_mesh(new_obj.data)

            selected_verts = [v for v in bm.verts if v.select]

            center = mathutils.Vector((0, 0, 0))
            for v in selected_verts:
                center += v.co
            center /= len(selected_verts)

            max_distance = 0
            distances = []
            for v in selected_verts:
                distance = (v.co - center).length
                distances.append(distance)
                if distance > max_distance:
                    max_distance = distance

            moved_count = 0
            for i, v in enumerate(selected_verts):
                distance = distances[i]

                if max_distance > 0:
                    ratio_val = (max_distance - distance) / max_distance
                    ratio_val = ratio_val ** 2
                else:
                    ratio_val = 1.0

                move_offset = mathutils.Vector((
                    direction_vector[0] * offset * ratio_val,
                    direction_vector[1] * offset * ratio_val,
                    direction_vector[2] * offset * ratio_val
                ))
                v.co += move_offset
                moved_count += 1

            bmesh.update_edit_mesh(new_obj.data)
        else:
            print(f"没有顶点需要移动")

        bpy.ops.object.mode_set(mode='OBJECT')

        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        new_obj.select_set(False)

        new_shape_key = obj.shape_key_add(name=target_name, from_mix=False)

        for i, vert in enumerate(new_shape_key.data):
            vert.co = new_obj.data.vertices[i].co

        new_target_name = f"s{string_index}fret{fret}{direction_suffix}"
        new_shape_key.name = new_target_name
        new_shape_key.value = 0.0

        bpy.data.objects.remove(new_obj, do_unlink=True)


def make_string_shape_keys(num_divisions=80, offset_ratio=0.005, suffix="",
                           bend_is_push=True):
    """为主弦生成振动混合形状"""
    current_object = bpy.context.object

    z_coords = [v.co.z for v in current_object.data.vertices]
    z_distance = max(z_coords) - min(z_coords)
    x_coords = [v.co.x for v in current_object.data.vertices]
    x_distance = max(x_coords) - min(x_coords)
    y_coords = [v.co.y for v in current_object.data.vertices]
    y_distance = max(y_coords) - min(y_coords)
    string_length = max(z_distance, x_distance, y_distance)

    actual_offset = string_length * offset_ratio

    m = re.search(r"(\d+)", current_object.name)
    string_index = m.group(1) if m else "0"

    vertex_count = len(current_object.data.vertices)
    all_loops = num_divisions + 1
    vertices_per_loop = vertex_count // all_loops

    frets_info = []
    real_divisions = num_divisions + 1

    for num_fret in range(0, 21):
        fret_position = calculate_fret_positions(num_fret)
        closest_division = find_closest_division(fret_position, real_divisions)
        frets_info.append({
            'num_fret': num_fret,
            'closest_division': closest_division
        })

    try:
        fret_p0 = bpy.data.objects[performer_utils.resolve('Fret_P0', suffix)]
        fret_p1 = bpy.data.objects[performer_utils.resolve('Fret_P1', suffix)]

        current_obj_matrix = bpy.context.object.matrix_world.to_3x3()

        p1_location = fret_p1.location
        p0_location = fret_p0.location
        dir_y_world = p0_location - p1_location
        dir_y_world.normalize()

        local_direction = current_obj_matrix.inverted() @ dir_y_world
        local_direction.normalize()

        direction_vector_down = local_direction
        direction_vector_up = -local_direction
    except KeyError:
        direction_vector_up = mathutils.Vector((0, -1, 0))   # 向上
        direction_vector_down = mathutils.Vector((0, 1, 0))  # 向下

    all_vertices = list(current_object.data.vertices)

    generate_shape_keys_for_direction(
        current_object, all_vertices, num_divisions, abs(actual_offset), "up",
        string_index, frets_info, vertices_per_loop, direction_vector_up
    )

    generate_shape_keys_for_direction(
        current_object, all_vertices, num_divisions, abs(
            actual_offset), "down",
        string_index, frets_info, vertices_per_loop, direction_vector_down
    )

    add_bend_shape_keys_for_object(
        current_object, suffix=suffix, string_indices=[int(string_index)],
        bend_is_push=bend_is_push)

    bpy.context.view_layer.objects.active = current_object
    current_object.select_set(True)


def bend_reach_factor(fret: int) -> float:
    """某品推拉弦相对 12 品的可推动幅度。

    12 品为 1，向低把位线性降到 1 品为 0；超过 12 品后向 24 品方向继续降低。
    0 品（空弦）没有可按住的品丝，因此同样是 0。
    """
    if fret <= BEND_ZERO_LOW_FRET or fret >= BEND_ZERO_HIGH_FRET:
        return 0.0
    if fret <= BEND_REFERENCE_FRET:
        return ((fret - BEND_ZERO_LOW_FRET)
                / float(BEND_REFERENCE_FRET - BEND_ZERO_LOW_FRET))
    return ((BEND_ZERO_HIGH_FRET - fret)
            / float(BEND_ZERO_HIGH_FRET - BEND_REFERENCE_FRET))


def _copy_shape_key_coordinates(shape_key_block, vertex_count: int) -> list:
    coordinates = [0.0] * (vertex_count * 3)
    shape_key_block.data.foreach_get("co", coordinates)
    return coordinates


def _moved_vertex_indices(shape_key_block, basis_coordinates: list,
                          vertex_count: int, tolerance: float = 1e-7) -> list:
    """相对于 Basis 有位移的顶点；用于从已有振动键反查每根弦的顶点与品丝边界。"""
    candidate_coordinates = _copy_shape_key_coordinates(
        shape_key_block, vertex_count)
    squared_tolerance = tolerance * tolerance
    moved_indices = []
    for coordinate_offset in range(0, len(basis_coordinates), 3):
        delta_x = (candidate_coordinates[coordinate_offset]
                   - basis_coordinates[coordinate_offset])
        delta_y = (candidate_coordinates[coordinate_offset + 1]
                   - basis_coordinates[coordinate_offset + 1])
        delta_z = (candidate_coordinates[coordinate_offset + 2]
                   - basis_coordinates[coordinate_offset + 2])
        if delta_x * delta_x + delta_y * delta_y + delta_z * delta_z > squared_tolerance:
            moved_indices.append(coordinate_offset // 3)
    return moved_indices


def _discover_string_vibration_blocks(target_object) -> dict:
    """按弦号、品号归档已有的振动 shape key，忽略摇把和推拉弦键。"""
    vibration_blocks = {}
    for shape_key_block in target_object.data.shape_keys.key_blocks:
        match = _STRING_VIBRATION_KEY_PATTERN.match(shape_key_block.name)
        if match is None:
            continue
        string_index = int(match.group(1))
        fret = int(match.group(2))
        direction_suffix = match.group(3)
        vibration_blocks.setdefault((string_index, fret), {})[
            direction_suffix] = shape_key_block
    return vibration_blocks


def _vibration_block_for_fret(vibration_blocks: dict, fret: int):
    fret_blocks = vibration_blocks.get(fret) or {}
    block = fret_blocks.get("up")
    if block is None:
        block = fret_blocks.get("down")
    return block


def _nut_center_world(suffix: str):
    nut_start = bpy.data.objects.get(performer_utils.resolve("Fret_P0", suffix))
    nut_end = bpy.data.objects.get(performer_utils.resolve("Fret_P1", suffix))
    if nut_start is None or nut_end is None:
        return None
    return (nut_start.matrix_world.translation
            + nut_end.matrix_world.translation) * 0.5


def _project_vertices_along_string(target_object, vertex_indices: list,
                                   basis_coordinates: list, suffix: str):
    """把弦上各顶点投到“琴桥 0 → 琴头 1”的弦向坐标，并返回弦长。"""
    vertex_count = len(vertex_indices)
    centroid_x = 0.0
    centroid_y = 0.0
    centroid_z = 0.0
    for vertex_index in vertex_indices:
        coordinate_offset = vertex_index * 3
        centroid_x += basis_coordinates[coordinate_offset]
        centroid_y += basis_coordinates[coordinate_offset + 1]
        centroid_z += basis_coordinates[coordinate_offset + 2]
    centroid_local = mathutils.Vector((
        centroid_x / vertex_count,
        centroid_y / vertex_count,
        centroid_z / vertex_count,
    ))

    world_matrix = target_object.matrix_world
    local_axis = None
    nut_center = _nut_center_world(suffix)
    if nut_center is not None:
        nut_local = world_matrix.inverted() @ nut_center
        local_axis = nut_local - centroid_local
        if local_axis.length <= 1e-9:
            local_axis = None
    if local_axis is None:
        # 缺少指板端点记录器时沿用旧生成器的世界 Z 方向作为弦向。
        local_axis = world_matrix.to_3x3().inverted() @ mathutils.Vector((0.0, 0.0, 1.0))
    local_axis.normalize()

    raw_by_vertex = {}
    for vertex_index in vertex_indices:
        coordinate_offset = vertex_index * 3
        point = mathutils.Vector((
            basis_coordinates[coordinate_offset],
            basis_coordinates[coordinate_offset + 1],
            basis_coordinates[coordinate_offset + 2],
        ))
        raw_by_vertex[vertex_index] = (point - centroid_local).dot(local_axis)

    minimum_projection = min(raw_by_vertex.values())
    maximum_projection = max(raw_by_vertex.values())
    string_length = maximum_projection - minimum_projection
    if string_length <= 1e-9:
        raise ValueError("弦的弦向长度为零，无法生成推拉弦 shape key")
    projection_by_vertex = {
        vertex_index: (raw_projection - minimum_projection) / string_length
        for vertex_index, raw_projection in raw_by_vertex.items()
    }
    return projection_by_vertex, string_length


def _cluster_ring_projections(projection_by_vertex: dict):
    """把沿弦向投影聚成横截面环，返回顶点→环号、环均值与每环顶点。"""
    ordered_vertices = sorted(
        projection_by_vertex.items(), key=lambda pair: pair[1])
    buckets = []
    for vertex_index, projection in ordered_vertices:
        if (not buckets
                or projection - buckets[-1][-1][1] > _RING_PROJECTION_GAP):
            buckets.append([])
        buckets[-1].append((vertex_index, projection))

    ring_index_by_vertex = {}
    ring_mean_values = []
    ring_members = []
    for ring_order, bucket in enumerate(buckets):
        ring_mean_values.append(
            sum(projection for _, projection in bucket) / len(bucket))
        members = tuple(vertex_index for vertex_index, _ in bucket)
        ring_members.append(members)
        for vertex_index in members:
            ring_index_by_vertex[vertex_index] = ring_order
    return ring_index_by_vertex, ring_mean_values, ring_members


def _vibration_bend_direction(target_object, vibration_blocks_by_fret: dict,
                              basis_coordinates: list, vertex_count: int,
                              suffix: str, bend_is_push: bool):
    """按用户选择返回推弦（朝低音弦侧）或拉弦（朝高音弦侧）的单位位移方向。

    现有振动键的 ``up`` 方向朝低音弦一侧，``down`` 方向朝高音弦一侧；这里只按
    用户的选择取其中一个方向，不再根据弦号决定。
    """
    fret12_blocks = vibration_blocks_by_fret.get(12, {})
    selected_suffix = "up" if bend_is_push else "down"
    fret12_block = fret12_blocks.get(selected_suffix)
    direction_sign = 1.0
    if fret12_block is None:
        selected_suffix = "down" if selected_suffix == "up" else "up"
        fret12_block = fret12_blocks.get(selected_suffix)
        direction_sign = -1.0
    if fret12_block is not None:
        candidate_coordinates = _copy_shape_key_coordinates(
            fret12_block, vertex_count)
        moved_indices = _moved_vertex_indices(
            fret12_block, basis_coordinates, vertex_count)
        if moved_indices:
            delta_x = 0.0
            delta_y = 0.0
            delta_z = 0.0
            for vertex_index in moved_indices:
                coordinate_offset = vertex_index * 3
                delta_x += (candidate_coordinates[coordinate_offset]
                            - basis_coordinates[coordinate_offset])
                delta_y += (candidate_coordinates[coordinate_offset + 1]
                            - basis_coordinates[coordinate_offset + 1])
                delta_z += (candidate_coordinates[coordinate_offset + 2]
                            - basis_coordinates[coordinate_offset + 2])
            direction_vector = mathutils.Vector((delta_x, delta_y, delta_z))
            if direction_vector.length > 1e-9:
                direction_vector.normalize()
                direction_vector *= direction_sign
                return direction_vector

    nut_start = bpy.data.objects.get(performer_utils.resolve("Fret_P0", suffix))
    nut_end = bpy.data.objects.get(performer_utils.resolve("Fret_P1", suffix))
    if nut_start is not None and nut_end is not None:
        world_direction = (nut_start.matrix_world.translation
                           - nut_end.matrix_world.translation)
        local_direction = (target_object.matrix_world.to_3x3().inverted()
                           @ world_direction)
        if local_direction.length > 1e-9:
            local_direction.normalize()
            # 与旧振动生成器同口径：up 朝低音弦侧，down 朝高音弦侧。
            direction_up = -local_direction
            return direction_up if bend_is_push else -direction_up
    return (mathutils.Vector((0.0, -1.0, 0.0)) if bend_is_push
            else mathutils.Vector((0.0, 1.0, 0.0)))


def _ring_center_local(basis_coordinates: list, ring_members) -> mathutils.Vector:
    center_x = 0.0
    center_y = 0.0
    center_z = 0.0
    for vertex_index in ring_members:
        coordinate_offset = vertex_index * 3
        center_x += basis_coordinates[coordinate_offset]
        center_y += basis_coordinates[coordinate_offset + 1]
        center_z += basis_coordinates[coordinate_offset + 2]
    member_count = len(ring_members)
    return mathutils.Vector((
        center_x / member_count,
        center_y / member_count,
        center_z / member_count,
    ))


def _reference_ring_center(record: dict):
    if BEND_REFERENCE_FRET not in record["ring_peak_by_fret"]:
        return None
    _, ring_members = record["ring_peak_by_fret"][BEND_REFERENCE_FRET]
    return _ring_center_local(record["basis_coordinates"], ring_members)


def collect_bend_string_geometry(target_object) -> dict:
    """读取网格现有 bend shape key，返回每根弦的实际推弦方向和 12 品参考距离。

    方向和距离都取网格本地坐标；第 12 品的 bend 键满值时达到该品的参考距离，
    所以所有顶点里最大的位移长度就是参考距离，位移单位向量就是推弦方向。
    导出角色数据时由 io.py 把方向转成目标坐标格式，距离不变。没有可用的
    `s{弦号}fret12bend` 键时返回空字典。
    """
    if target_object is None or target_object.type != 'MESH':
        return {}
    shape_keys = getattr(target_object.data, "shape_keys", None)
    if shape_keys is None or not shape_keys.key_blocks:
        return {}
    vertex_count = len(target_object.data.vertices)
    basis_coordinates = _copy_shape_key_coordinates(
        shape_keys.key_blocks[0], vertex_count)
    geometry = {}
    for block in shape_keys.key_blocks:
        match = _BEND_FRET12_KEY_PATTERN.match(block.name)
        if match is None:
            continue
        coordinates = _copy_shape_key_coordinates(block, vertex_count)
        bend_direction = None
        reference_distance = 0.0
        for vertex_index in range(vertex_count):
            offset = vertex_index * 3
            delta = mathutils.Vector((
                coordinates[offset] - basis_coordinates[offset],
                coordinates[offset + 1] - basis_coordinates[offset + 1],
                coordinates[offset + 2] - basis_coordinates[offset + 2],
            ))
            distance = delta.length
            if distance > reference_distance:
                reference_distance = distance
                bend_direction = delta / distance
        if bend_direction is None or reference_distance <= 1e-9:
            continue
        geometry[match.group(1)] = {
            "direction": [
                bend_direction.x, bend_direction.y, bend_direction.z],
            "reference_distance": reference_distance,
        }
    return geometry


def _reference_bend_distance(record: dict, records: dict) -> float:
    """沿实际推拉方向，取第 12 品处最近一根在方向前方的弦的中心距。

    弦数、弦号顺序都不参与判断：只比较第 12 品环中心在本弦推拉方向上的投影，
    选投影最小且明显位于该方向上的另一根弦。找不到时返回 0，由调用者按弦长回退。
    """
    own_center = _reference_ring_center(record)
    if own_center is None:
        return 0.0
    direction_vector = record["direction_vector"]
    reference_distance = 0.0
    for other_record in records.values():
        if other_record is record:
            continue
        other_center = _reference_ring_center(other_record)
        if other_center is None:
            continue
        center_delta = other_center - own_center
        projected_distance = center_delta.dot(direction_vector)
        if projected_distance <= 1e-6:
            continue
        if projected_distance < 0.5 * center_delta.length:
            continue
        if reference_distance <= 0.0 or projected_distance < reference_distance:
            reference_distance = projected_distance
    return reference_distance


def add_bend_shape_keys_for_object(target_object, suffix: str = "",
                                   string_indices=None,
                                   reference_length_ratio: float = BEND_REFERENCE_LENGTH_RATIO,
                                   bend_is_push: bool = True) -> dict:
    """为已有弦振动 shape key 的网格补充推拉弦 shape key。

    ``bend_is_push`` 由调用者选择：真时向低音弦一侧推，假时向高音弦一侧拉，
    不按弦号推断，因此不依赖弦的总数。第 12 品沿实际推拉方向寻找最近的另一根
    弦，以其品丝环中心距为参考推拉距离；没有这样的弦时按弦长回退。某品实际
    峰值按 ``bend_reach_factor(fret)`` 衰减。推拉弦键在品丝处位移最大，沿弦向
    琴桥和琴头两侧线性衰减，两个固定端保持不动；所有推拉弦键都是独立的相对
    形态键，可以与 ``s{弦号}fret{品号}up/down`` 振动键同时取非零值叠加。

    返回 ``{"strings", "bend_keys", "added", "updated", "reference_distances"}``。
    """
    if target_object is None or target_object.type != 'MESH':
        raise ValueError("请选择一个网格对象")
    shape_keys = getattr(target_object.data, "shape_keys", None)
    if shape_keys is None or not shape_keys.key_blocks:
        raise ValueError("选中的物体没有 shape key")
    vertex_count = len(target_object.data.vertices)
    basis_coordinates = _copy_shape_key_coordinates(
        shape_keys.key_blocks[0], vertex_count)
    vibration_blocks = _discover_string_vibration_blocks(target_object)
    available_strings = sorted({
        string_index for string_index, _ in vibration_blocks
    })
    if not available_strings:
        raise ValueError("没有找到 s{弦号}fret{品号}up/down 振动 shape key")

    if string_indices is None:
        requested_strings = available_strings
    else:
        requested_set = {int(string_index) for string_index in string_indices}
        requested_strings = [
            string_index for string_index in available_strings
            if string_index in requested_set
        ]
    if not requested_strings:
        raise ValueError("指定弦号没有对应的振动 shape key")

    # 为了让只处理部分弦时仍能量到同向最近邻弦的参考距离，先为网格里所有弦建立几何记录。
    records = {}
    for string_index in available_strings:
        vibration_blocks_by_fret = {}
        for (record_string_index, fret), fret_blocks in vibration_blocks.items():
            if record_string_index == string_index:
                vibration_blocks_by_fret[fret] = fret_blocks

        moved_by_fret = {}
        for fret in range(0, BEND_MAX_FRET + 1):
            vibration_block = _vibration_block_for_fret(
                vibration_blocks_by_fret, fret)
            if vibration_block is None:
                continue
            moved_indices = _moved_vertex_indices(
                vibration_block, basis_coordinates, vertex_count)
            if moved_indices:
                moved_by_fret[fret] = tuple(moved_indices)
        if not moved_by_fret:
            continue

        vertex_indices = sorted({
            vertex_index
            for moved_indices in moved_by_fret.values()
            for vertex_index in moved_indices
        })
        projection_by_vertex, string_length = _project_vertices_along_string(
            target_object, vertex_indices, basis_coordinates, suffix)
        ring_index_by_vertex, ring_mean_values, ring_members = (
            _cluster_ring_projections(projection_by_vertex))
        ring_peak_by_fret = {}
        first_ring_projection = ring_mean_values[0]
        last_ring_projection = ring_mean_values[-1]
        ring_projection_span = last_ring_projection - first_ring_projection
        if ring_projection_span <= 1e-9:
            raise ValueError("弦的琴桥到琴头方向长度为零，无法生成推拉弦 shape key")
        ring_positions = [
            (ring_projection - first_ring_projection) / ring_projection_span
            for ring_projection in ring_mean_values
        ]
        ring_position_by_vertex = {
            vertex_index: ring_positions[ring_index_by_vertex[vertex_index]]
            for vertex_index in vertex_indices
        }
        peak_ring_position_by_fret = {}
        for fret, moved_indices in moved_by_fret.items():
            boundary_ring = max(
                ring_index_by_vertex[vertex_index]
                for vertex_index in moved_indices
            )
            ring_peak_by_fret[fret] = (
                ring_mean_values[boundary_ring],
                ring_members[boundary_ring],
            )
            peak_ring_position_by_fret[fret] = ring_positions[boundary_ring]

        records[string_index] = {
            "basis_coordinates": basis_coordinates,
            "moved_by_fret": moved_by_fret,
            "vertex_indices": vertex_indices,
            "ring_position_by_vertex": ring_position_by_vertex,
            "peak_ring_position_by_fret": peak_ring_position_by_fret,
            "ring_peak_by_fret": ring_peak_by_fret,
            "string_length": string_length,
            "direction_vector": _vibration_bend_direction(
                target_object, vibration_blocks_by_fret, basis_coordinates,
                vertex_count, suffix, bend_is_push),
        }

    generated_string_indices = [
        string_index for string_index in requested_strings
        if string_index in records
    ]
    added_count = 0
    updated_count = 0
    reference_distances = {}
    for string_index in generated_string_indices:
        record = records[string_index]
        reference_distance = _reference_bend_distance(record, records)
        if reference_distance <= 1e-6:
            reference_distance = record["string_length"] * reference_length_ratio
        reference_distances[str(string_index)] = reference_distance

        direction_vector = record["direction_vector"]
        for fret in range(0, BEND_MAX_FRET + 1):
            shape_key_name = f"s{string_index}fret{fret}bend"
            bend_factor = bend_reach_factor(fret)
            coordinates = list(basis_coordinates)
            if bend_factor > 0.0 and fret in record["peak_ring_position_by_fret"]:
                peak_position = record["peak_ring_position_by_fret"][fret]
                peak_distance = reference_distance * bend_factor
                for vertex_index in record["vertex_indices"]:
                    ring_position = record["ring_position_by_vertex"][vertex_index]
                    if ring_position <= peak_position:
                        profile_ratio = ring_position / peak_position
                    else:
                        profile_ratio = (
                            (1.0 - ring_position) / (1.0 - peak_position))
                    profile_ratio = max(0.0, min(1.0, profile_ratio))
                    shift = peak_distance * profile_ratio
                    coordinate_offset = vertex_index * 3
                    coordinates[coordinate_offset] += direction_vector.x * shift
                    coordinates[coordinate_offset + 1] += direction_vector.y * shift
                    coordinates[coordinate_offset + 2] += direction_vector.z * shift

            bend_block = shape_keys.key_blocks.get(shape_key_name)
            if bend_block is None:
                bend_block = target_object.shape_key_add(
                    name=shape_key_name, from_mix=False)
                added_count += 1
            else:
                updated_count += 1
            bend_block.data.foreach_set("co", coordinates)
            bend_block.value = 0.0

    target_object.data.update()
    return {
        "strings": len(generated_string_indices),
        "bend_keys": added_count + updated_count,
        "added": added_count,
        "updated": updated_count,
        "reference_distances": reference_distances,
        "bend_is_push": bool(bend_is_push),
    }


def create_string_with_shape_keys(number, offset_ratio, suffix="",
                                  bend_is_push=True):
    """创建指定编号的弦并生成 shape keys"""
    sel = bpy.context.selected_objects
    if len(sel) != 2:
        raise Exception(T('请先选中两个对象（起点→终点）再运行脚本！'))

    start, end = sel[0], sel[1]

    p1 = start.location
    p2 = end.location
    dist = (p2 - p1).length

    cyl_name = f"string{number}" if not suffix else f"string{number}_{suffix}"
    vertice_nubmers = 8

    bpy.ops.mesh.primitive_cylinder_add(
        radius=dist/1200,
        depth=1,
        vertices=vertice_nubmers,
        enter_editmode=False,
        align='WORLD',
        location=p1,
        scale=(1, 1, 1)
    )

    cyl = bpy.context.active_object
    cyl.name = cyl_name

    for constraint in cyl.constraints:
        cyl.constraints.remove(constraint)

    track_constraint = cyl.constraints.new(type='TRACK_TO')
    track_constraint.target = end
    track_constraint.track_axis = 'TRACK_Z'
    track_constraint.up_axis = 'UP_Y'

    bpy.ops.object.visual_transform_apply()

    for constraint in cyl.constraints:
        cyl.constraints.remove(constraint)

    cyl.scale.z = dist

    center_pos = (p1 + p2) / 2
    cyl.location = center_pos

    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.loopcut_slide(
        MESH_OT_loopcut={
            "number_cuts": 80,
            "smoothness": 0,
            "falloff": 'INVERSE_SQUARE',
            "object_index": 0,
            "edge_index": vertice_nubmers+1,
            "mesh_select_mode_init": (True, False, False)
        },
        TRANSFORM_OT_edge_slide={
            "value": 0,
            "single_side": False,
            "use_even": False,
            "flipped": False,
            "use_clamp": True,
            "mirror": True,
            "snap": False,
            "snap_elements": {'INCREMENT'},
            "use_snap_project": False,
            "snap_target": 'CLOSEST',
            "use_snap_self": True,
            "use_snap_edit": True,
            "use_snap_nonedit": True,
            "use_snap_selectable": False,
            "snap_point": (0, 0, 0),
            "correct_uv": True,
            "release_confirm": False,
            "use_accurate": False,
        }
    )
    bpy.ops.object.mode_set(mode='OBJECT')

    bpy.context.view_layer.objects.active = cyl
    cyl.select_set(True)

    make_string_shape_keys(
        offset_ratio=offset_ratio, suffix=suffix, bend_is_push=bend_is_push)


# ── 执行算子 ──────────────────────────────────────────────────

class MUSICDOLL_OT_tool_fret_dance_create_string(bpy.types.Operator):
    """生成弦（含 shape key）"""
    bl_idname = "music_doll.tool_fret_dance_create_string"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return len(context.selected_objects) == 2

    def execute(self, context):
        scene = context.scene
        suffix = ui_utils.get_active_suffix(scene)
        try:
            create_string_with_shape_keys(
                scene.fret_dance_string_number,
                scene.fret_dance_string_amplitude / 1000,
                suffix=suffix,
                bend_is_push=scene.fret_dance_bend_is_push)
            self.report(
                {'INFO'}, T("已成功创建弦 %s") % scene.fret_dance_string_number)
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}


class MUSICDOLL_OT_tool_fret_dance_add_bend_shape_keys(bpy.types.Operator):
    """为已有弦振动 shape key 的网格补充推拉弦 shape key"""
    bl_idname = "music_doll.tool_fret_dance_add_bend_shape_keys"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        active_object = context.active_object
        return (context.mode == 'OBJECT' and active_object is not None
                and active_object.type == 'MESH')

    def execute(self, context):
        scene = context.scene
        suffix = ui_utils.get_active_suffix(scene)
        try:
            summary = add_bend_shape_keys_for_object(
                context.active_object, suffix=suffix,
                bend_is_push=scene.fret_dance_bend_is_push)
            self.report(
                {'INFO'},
                T("已补充推拉弦 shape key：%d 根弦，新增 %d 个，更新 %d 个")
                % (summary["strings"], summary["added"], summary["updated"]))
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


def register():
    bl_label_set(MUSICDOLL_OT_tool_fret_dance_create_string, "生成弦")
    bpy.utils.register_class(MUSICDOLL_OT_tool_fret_dance_create_string)
    bl_label_set(
        MUSICDOLL_OT_tool_fret_dance_add_bend_shape_keys,
        "补充推拉弦 shape key")
    bpy.utils.register_class(MUSICDOLL_OT_tool_fret_dance_add_bend_shape_keys)


def unregister():
    bpy.utils.unregister_class(MUSICDOLL_OT_tool_fret_dance_add_bend_shape_keys)
    bpy.utils.unregister_class(MUSICDOLL_OT_tool_fret_dance_create_string)
