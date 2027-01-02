# common/object_utils.py
"""集合 / 物体幂等创建 —— 公共模块（对应各乐器插件里的 create_or_update_object 等）

提供所有乐器共用的集合创建、物体创建/更新、物体移动工具。
命名统一交给调用方（performer_utils.resolve / 各乐器 config 的 obj_name）。
"""

import bpy  # type: ignore


PARENT_INVERSE_IDENTITY_TOLERANCE = 1e-5


def _matrix_is_identity(matrix, tolerance: float = PARENT_INVERSE_IDENTITY_TOLERANCE) -> bool:
    """矩阵是否在给定容差内等于单位阵（4x4）。"""
    for row_index in range(4):
        for column_index in range(4):
            expected = 1.0 if row_index == column_index else 0.0
            if abs(matrix[row_index][column_index] - expected) > tolerance:
                return False
    return True


def normalize_parent_inverse(obj) -> bool:
    """把 OBJECT 父级的历史父级逆矩阵折进本地变换，令父级逆矩阵归单位阵。

    Blender 的世界矩阵按 ``父级世界 × 父级逆矩阵 × 本地矩阵`` 计算。父级逆矩阵
    不是单位阵时，N 面板里的 location / rotation / scale 并不是父级空间里的局部值；
    导出器只写本地值时引擎会再乘一次父级，控件就会落到别处。这里把逆矩阵从
    "父级逆矩阵"挪到"本地矩阵"里，世界位置保持不变，此后本地值才是真局部值。

    BONE / VERTEX 等非 OBJECT 父级的逆矩阵另有语义，不在处理范围内。
    返回是否做了改动。
    """
    if obj is None or obj.parent is None or obj.parent_type != "OBJECT":
        return False
    if _matrix_is_identity(obj.matrix_parent_inverse):
        return False
    bpy.context.view_layer.update()
    world_matrix = obj.matrix_world.copy()
    obj.matrix_parent_inverse.identity()
    obj.matrix_world = world_matrix
    bpy.context.view_layer.update()
    return True


def reparent_preserve_world(parent_obj, child_obj) -> None:
    """把 child 改挂到 parent 下，父级逆矩阵归零，并保持当前世界变换。

    与 Blender 菜单里的「Keep Transform Without Inverse」同口径：父级逆矩阵是单位阵，
    本地矩阵 = 父级世界矩阵⁻¹ × 世界矩阵。parent_obj 传 None 表示摘下父级。
    """
    if child_obj is None:
        return
    bpy.context.view_layer.update()
    world_matrix = child_obj.matrix_world.copy()
    if parent_obj is None:
        child_obj.parent = None
    else:
        child_obj.parent = parent_obj
        child_obj.parent_type = "OBJECT"
        child_obj.parent_bone = ""
    child_obj.matrix_parent_inverse.identity()
    child_obj.matrix_world = world_matrix
    bpy.context.view_layer.update()


def normalize_parent_inverses(collection, skip_animated: bool = True) -> dict:
    """把集合（含全部子集合）里所有 OBJECT 父级对象的父级逆矩阵归一。

    只处理已经挂着 OBJECT 父级、且父级逆矩阵不是单位阵的对象。带动画数据
    （Action / 驱动器）的对象默认跳过：它们的曲线里存的还是旧的本地值，
    直接换算本级会打断动画，需要连同动画一起重算。返回处理统计。
    """
    stats = {"fixed": [], "skipped_animated": []}
    if collection is None:
        return stats
    seen_names = set()
    stack = [collection]
    while stack:
        current = stack.pop()
        if current is None or current.name in seen_names:
            continue
        seen_names.add(current.name)
        stack.extend(list(current.children))
        for obj in current.objects:
            if obj.parent is None or obj.parent_type != "OBJECT":
                continue
            if _matrix_is_identity(obj.matrix_parent_inverse):
                continue
            animation_data = obj.animation_data
            if skip_animated and animation_data is not None and (
                    animation_data.action is not None or len(animation_data.drivers) > 0):
                stats["skipped_animated"].append(obj.name)
                continue
            if normalize_parent_inverse(obj):
                stats["fixed"].append(obj.name)
    if stats["fixed"]:
        print(f"  ✓ 已归一父级逆矩阵（{len(stats['fixed'])} 个）："
              f"{', '.join(stats['fixed'][:8])}"
              + (" …" if len(stats["fixed"]) > 8 else ""))
    if stats["skipped_animated"]:
        print(f"  ! 以下对象带动画/驱动器，未自动改父级逆矩阵："
              f"{', '.join(stats['skipped_animated'])}")
    return stats


def get_or_create_collection(name: str,
                             parent_collection=None) -> bpy.types.Collection:
    """按完整名获取/创建集合（不自动加后缀，调用方传入完整名）。

    - 已存在则复用；
    - 未指定父集合时挂到场景主集合下。
    """
    if name in bpy.data.collections:
        collection = bpy.data.collections[name]
    else:
        collection = bpy.data.collections.new(name)
        if parent_collection is not None:
            parent_collection.children.link(collection)
        else:
            bpy.context.scene.collection.children.link(collection)

    # 确保挂在指定父集合下
    if parent_collection is not None and \
            collection.name not in [c.name for c in parent_collection.children]:
        parent_collection.children.link(collection)
    return collection


def move_object_to_collection(obj, collection) -> None:
    """把对象从所有现有集合移除并挂到目标集合。"""
    if obj is None or collection is None:
        return
    for coll in list(obj.users_collection):
        coll.objects.unlink(obj)
    collection.objects.link(obj)


def move_children(obj, dest_coll) -> None:
    """把对象的全部子级移到目标集合。"""
    if obj is None or dest_coll is None:
        return
    for child in list(obj.children):
        move_object_to_collection(child, dest_coll)


def create_or_update_object(obj_name: str, obj_type: str = "cube",
                            collection=None, rotation_mode: str = "QUATERNION",
                            scale: float = 1.0):
    """创建或更新物体（幂等：已存在则复用并归位）。

    新建时**一律落在世界原点**（空物体显式传 location=(0,0,0)）：``empty_add``
    不传位置会落在 3D 光标上，光标不在原点时控件会带着光标坐标被创建；
    这类控件随后还要按父级/骨骼摆位，起点不干净就会多出一份偏移。

    :param obj_name: 完整物体名（调用方负责加后缀）
    :param obj_type: "cube" / "cone" / "sphere" / "circle" / "axes" / "cone_empty" / "single_arrow"
    :param collection: 物体所属集合（可空）
    :param rotation_mode: 旋转模式，默认四元数
    :param scale: 尺寸系数（sphere / circle / cone_empty 是半径倍率，cube 是缩放，
                  axes 直接是 PLAIN_AXES 的显示尺寸）
    """
    # 已存在：归位并返回
    if obj_name in bpy.data.objects:
        obj = bpy.data.objects[obj_name]
        if collection is not None and obj.name not in collection.objects:
            move_object_to_collection(obj, collection)
        return obj

    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    # 按类型创建
    if obj_type == "cube":
        bpy.ops.mesh.primitive_cube_add(
            size=0.2, enter_editmode=False, align="WORLD",
            location=(0, 0, 0), scale=(0.1 * scale, 0.1 * scale, 0.1 * scale))
    elif obj_type == "cone":
        bpy.ops.mesh.primitive_cone_add(
            enter_editmode=False, align="WORLD",
            location=(0, 0, 0), scale=(0.01, 0.01, 0.01))
    elif obj_type == "sphere":
        bpy.ops.object.empty_add(type="SPHERE", radius=0.01 * scale,
                                 location=(0, 0, 0))
    elif obj_type == "circle":
        # 空环（IK 极向量/pole 用，半径放大以便拾取）
        bpy.ops.object.empty_add(type="CIRCLE", radius=0.1 * scale,
                                 location=(0, 0, 0))
    elif obj_type == "axes":
        # 轴十字空物体（骨骼跟随器/标记用）：radius 就是显示尺寸
        bpy.ops.object.empty_add(type="PLAIN_AXES", radius=scale,
                                 location=(0, 0, 0))
    elif obj_type == "cone_empty":
        bpy.ops.object.empty_add(type="CONE", radius=0.01 * scale,
                                 location=(0, 0, 0))
    elif obj_type == "single_arrow":
        bpy.ops.object.empty_add(type="SINGLE_ARROW", radius=1.0 * scale,
                                 location=(0, 0, 0))
    else:
        # 未知类型回退到 sphere 空物体
        bpy.ops.object.empty_add(type="SPHERE", radius=0.01 * scale,
                                 location=(0, 0, 0))

    obj = bpy.context.active_object
    obj.name = obj_name

    # 旋转模式（mesh 物体没有 rotation_mode 属性）
    if hasattr(obj, "rotation_mode") and rotation_mode:
        obj.rotation_mode = rotation_mode

    if collection is not None:
        move_object_to_collection(obj, collection)

    return obj


def create_or_update_empty(obj_name: str, collection=None):
    """创建/更新一个空物体（SPHERE）。"""
    return create_or_update_object(obj_name, "sphere", collection)


def parent_to(parent_obj, child_obj) -> None:
    """把 child 挂到 parent 下，父级类型为 OBJECT，父级逆矩阵归单位阵。

    - 新挂 / 改挂：保留 child 当前的本地 transform（location / rotation / scale），
      与 Blender 里不带 Keep Transform 的 Object 父级同义；
    - 已经挂在同一父级下：若历史文件残留了非单位父级逆矩阵，就把它折进本地变换
      （世界位置不变），让 N 面板显示真正的局部值；
    - 需要挂父级的同时保持世界位置不变，请用 reparent_preserve_world。
    """
    if parent_obj is None or child_obj is None:
        return
    bpy.context.view_layer.update()
    same_object_parent = (
        child_obj.parent == parent_obj
        and child_obj.parent_type == "OBJECT"
        and not child_obj.parent_bone)
    if not _matrix_is_identity(child_obj.matrix_parent_inverse):
        normalize_parent_inverse(child_obj)
    if not same_object_parent:
        child_obj.parent = parent_obj
        child_obj.parent_type = "OBJECT"
        child_obj.parent_bone = ""
    child_obj.matrix_parent_inverse.identity()
    bpy.context.view_layer.update()


def zero_local_transform(obj) -> None:
    """把 obj 的本地 transform 归零（位置原点、无旋转、缩放 1）。"""
    if obj is None:
        return
    obj.location = (0, 0, 0)
    obj.scale = (1, 1, 1)
    if obj.rotation_mode == "QUATERNION":
        obj.rotation_quaternion = (1, 0, 0, 0)
    elif obj.rotation_mode == "AXIS_ANGLE":
        obj.rotation_axis_angle = (0, 0, 1, 0)
    else:
        obj.rotation_euler = (0, 0, 0)


def parent_and_zero_local(parent_obj, child_obj) -> None:
    """把 child 挂到 parent 下并归零本地 transform（父级逆矩阵归单位阵）。

    前提：parent 与 child 的世界 transform 一致（如父为演奏者根、子为身体骨骼，
    根在创建时复制了骨骼的 transform，故归零后世界坐标不变）。
    """
    if parent_obj is None or child_obj is None:
        return
    parent_to(parent_obj, child_obj)
    zero_local_transform(child_obj)


def copy_transform_from(src_obj, dst_obj) -> None:
    """把 src 的位置/旋转/缩放复制给 dst（按 src 的旋转模式）。"""
    if src_obj is None or dst_obj is None:
        return
    dst_obj.location = src_obj.location
    dst_obj.rotation_mode = src_obj.rotation_mode
    if src_obj.rotation_mode == "QUATERNION":
        dst_obj.rotation_quaternion = src_obj.rotation_quaternion
    else:
        dst_obj.rotation_euler = src_obj.rotation_euler
    dst_obj.scale = src_obj.scale
