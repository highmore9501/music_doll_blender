# key_ripple/io.py
"""KeyRipple 乐器模块 —— .avatar 导入导出（迁移自 key_ripple_blender/tools/avatar_io.py）

.avatar 使用 control_schema_version=2：HP 只在 hand_pivots 输出当前快照，
肘部在 elbow_recorders 输出六状态局部位置/旋转与相对 controller_root 的位置。
状态数据存骨骼（key_ripple_state_data），键盘基准点从 Empty 物体读取。
"""

import json
import math
import os
from collections import defaultdict

import bpy  # type: ignore

from ..common import io_utils
from ..common import ext_utils
from .config import KeyRipple, KeyType, PositionType
from .state import (
    set_state_data,
    clean_legacy_pivots,
    get_controller_location_in_root,
)


CONTROL_SCHEMA_VERSION = 2
_ELBOW_RECORDER_SIDES = (
    ("left_elbow_recorders", "left_elbow"),
    ("right_elbow_recorders", "right_elbow"),
)
_RECORDER_REGIONS = ("low", "middle", "high")
_RECORDER_COLORS = ("white", "black")
_HAND_PIVOT_NAMES = ("HP_L", "HP_R")


def _require_number_vector(raw_value, expected_length: int, context: str) -> list:
    """校验并返回有限数值向量；格式不完整直接报出可定位的字段。"""
    if not isinstance(raw_value, (list, tuple)) or len(raw_value) != expected_length:
        raise ValueError(
            f"{context} 必须是 {expected_length} 元数值数组，实际为 {raw_value!r}")
    cleaned_values = []
    for component in raw_value:
        if isinstance(component, bool) or not isinstance(component, (int, float)):
            raise ValueError(f"{context} 含非数值分量：{component!r}")
        numeric_component = float(component)
        if not math.isfinite(numeric_component):
            raise ValueError(f"{context} 含非有限数：{component!r}")
        cleaned_values.append(numeric_component)
    return cleaned_values


def validate_avatar_schema_v2(avatar_data: dict) -> None:
    """严格校验 .avatar 的版本 2 结构；不满足就抛 ValueError。"""
    schema_version = avatar_data.get("control_schema_version")
    if schema_version != CONTROL_SCHEMA_VERSION:
        raise ValueError(
            "拒绝导入旧格式 .avatar：必须带 control_schema_version=2，"
            f"实际为 {schema_version!r}；请用新版角色插件重新导出")

    elbow_recorders = avatar_data.get("elbow_recorders")
    if not isinstance(elbow_recorders, dict):
        raise ValueError("缺失 elbow_recorders（左右肘各六条参考位）")
    for section_key, elbow_short in _ELBOW_RECORDER_SIDES:
        group = elbow_recorders.get(section_key)
        if not isinstance(group, dict):
            raise ValueError(f"缺失 elbow_recorders.{section_key}")
        for region in _RECORDER_REGIONS:
            for color in _RECORDER_COLORS:
                recorder_name = f"{region}_{color}_{elbow_short}"
                context = f"elbow_recorders.{section_key}.{recorder_name}"
                entry = group.get(recorder_name)
                if not isinstance(entry, dict):
                    raise ValueError(f"缺失 {context}")
                _require_number_vector(entry.get("location"), 3, f"{context}.location")
                _require_number_vector(
                    entry.get("rotation_quaternion"), 4,
                    f"{context}.rotation_quaternion")
                if entry.get("rotation_mode") != "QUATERNION":
                    raise ValueError(f"{context}.rotation_mode 必须是 QUATERNION")
                _require_number_vector(
                    entry.get("location_in_controller_root"), 3,
                    f"{context}.location_in_controller_root")

    hand_pivots = avatar_data.get("hand_pivots")
    if not isinstance(hand_pivots, dict):
        raise ValueError("缺失 hand_pivots（HP_L / HP_R 当前快照）")
    for pivot_name in _HAND_PIVOT_NAMES:
        pivot_entry = hand_pivots.get(pivot_name)
        if not isinstance(pivot_entry, dict):
            raise ValueError(f"缺失 hand_pivots.{pivot_name}")
        _require_number_vector(
            pivot_entry.get("location"), 3,
            f"hand_pivots.{pivot_name}.location")
        _require_number_vector(
            pivot_entry.get("location_in_controller_root"), 3,
            f"hand_pivots.{pivot_name}.location_in_controller_root")

    hand_recorders = avatar_data.get("hand_recorders")
    if not isinstance(hand_recorders, dict):
        raise ValueError("缺失 hand_recorders")
    for section_key in ("left_hand_recorders", "right_hand_recorders"):
        recorders = hand_recorders.get(section_key)
        if not isinstance(recorders, dict):
            raise ValueError(f"缺失 hand_recorders.{section_key}")
        for recorder_name in recorders:
            if "_HP_" in recorder_name:
                raise ValueError(
                    f"hand_recorders.{section_key} 不应再含 HP 记录 {recorder_name}")


def _old_pole_short(key_ripple: KeyRipple, pole_short: str) -> str | None:
    """新 pole 短名 → 旧命名短名（一次性迁移）：'pole_0' → '0_L_pole'"""
    if pole_short.startswith("pole_"):
        try:
            key = int(pole_short[5:])
        except ValueError:
            return None
        ctrl = key_ripple.finger_controllers.get(key)
        return f"{ctrl}_pole" if ctrl else None
    return None


def _resolve_pole_obj(key_ripple: KeyRipple, pole_short: str):
    """按新名查找 pole 物体；找不到时回退旧命名并把物体改名为新名（幂等迁移）"""
    full = key_ripple.obj_name(pole_short)
    obj = bpy.data.objects.get(full)
    if obj is not None:
        return obj
    old_short = _old_pole_short(key_ripple, pole_short)
    if old_short:
        old_full = key_ripple.obj_name(old_short)
        old_obj = bpy.data.objects.get(old_full)
        if old_obj is not None:
            old_obj.name = full
            print(f"  [迁移] pole 控件 {old_full} → {full}")
            return old_obj
    return None


def export_avatar(
    file_path: str,
    key_ripple: KeyRipple,
    skeleton,
    for_unreal: bool = False,
) -> None:
    """导出 control_schema_version=2 的 .avatar 文件。

    for_unreal=True 时坐标转换为 Unreal 空间，is_unreal 字段随之置 True。
    """
    if not file_path.endswith(".avatar"):
        file_path = os.path.splitext(file_path)[0] + ".avatar"

    _pos = io_utils.to_unreal_position if for_unreal else (lambda p: p)
    _rot = io_utils.to_unreal_rotation if for_unreal else (lambda r: r)

    def nested_dict():
        return defaultdict(nested_dict)

    result = nested_dict()
    result["control_schema_version"] = CONTROL_SCHEMA_VERSION
    clean_legacy_pivots(skeleton)

    # ── 配置参数 ──────────────────────────────────────────────
    result["config"]["one_hand_finger_number"] = key_ripple.one_hand_finger_number
    result["config"]["leftest_position"] = key_ripple.leftest_position
    result["config"]["left_position"] = key_ripple.left_position
    result["config"]["middle_left_position"] = key_ripple.middle_left_position
    result["config"]["middle_right_position"] = key_ripple.middle_right_position
    result["config"]["right_position"] = key_ripple.right_position
    result["config"]["rightest_position"] = key_ripple.rightest_position
    result["config"]["min_key"] = key_ripple.min_key
    result["config"]["max_key"] = key_ripple.max_key
    result["config"]["hand_range"] = key_ripple.hand_range
    result["config"]["is_unreal"] = for_unreal

    # ── 从骨骼读取全部 state_data，转换为旧版 recorder 格式 ──
    raw = skeleton.get("key_ripple_state_data")
    all_states = json.loads(raw) if raw else []

    def get_recorder_section(ctrl_name):
        """返回 (top_key, sub_key) 如 ('finger_recorders', 'left_finger_recorders')"""
        # 手指控制器（骨骼/avatar 数据键 = 短名，无演奏者后缀）
        for fn, name in key_ripple.finger_controllers.items():
            if ctrl_name == name:
                side = "left_finger_recorders" if ctrl_name.endswith(
                    "_L") else "right_finger_recorders"
                return ("finger_recorders", side)
        # 手掌控制器
        for role, name in key_ripple.hand_controllers.items():
            if ctrl_name == name:
                side = "left_hand_recorders" if ctrl_name.endswith(
                    "_L") else "right_hand_recorders"
                return ("hand_recorders", side)
        # 肘部控制器
        for elbow_short in key_ripple.elbow_controllers.values():
            if ctrl_name == elbow_short:
                side = "left_elbow_recorders" if elbow_short.startswith(
                    "left_") else "right_elbow_recorders"
                return ("elbow_recorders", side)
        # Head_Control
        if ctrl_name == "Head_Control":
            return ("target_points_recorders", "head_position_recorders")
        return None

    for state_entry in all_states:
        key_type_str = state_entry.get("key_type")      # "white" / "black"
        pos_type_str = state_entry.get(
            "position_type")  # "high" / "low" / "middle"
        controllers = state_entry.get("controllers", {})
        for ctrl_name, ctrl_data in controllers.items():
            section = get_recorder_section(ctrl_name)
            if section is None:
                continue
            top_key, sub_key = section
            recorder_name = f"{pos_type_str}_{key_type_str}_{ctrl_name}"
            entry = {
                "location": _pos(ctrl_data.get("location", [0, 0, 0])),
                "rotation_mode": "QUATERNION",
                "rotation_quaternion": _rot(ctrl_data.get("rotation", [1, 0, 0, 0])),
            }
            if top_key == "elbow_recorders":
                root_location = ctrl_data.get("location_in_controller_root")
                if not isinstance(root_location, (list, tuple)) or len(root_location) != 3:
                    raise ValueError(
                        f"{recorder_name} 缺少 location_in_controller_root，"
                        "请先迁移六状态肘部记录")
                entry["location_in_controller_root"] = _pos(list(root_location))
            # 特殊处理旧版 Head_Control 嵌套结构
            if top_key == "target_points_recorders":
                result[top_key]["head_position_recorders"][recorder_name] = entry
            else:
                result[top_key][sub_key][recorder_name] = entry

    missing_elbow_recorders = []
    for section_key, elbow_short in _ELBOW_RECORDER_SIDES:
        section = result.get("elbow_recorders", {}).get(section_key, {})
        for region in _RECORDER_REGIONS:
            for color in _RECORDER_COLORS:
                recorder_name = f"{region}_{color}_{elbow_short}"
                if recorder_name not in section:
                    missing_elbow_recorders.append(f"{section_key}.{recorder_name}")
    if missing_elbow_recorders:
        raise ValueError(
            "导出失败：肘部六状态记录不完整，缺少 "
            + "、".join(missing_elbow_recorders))

    # ── HP 当前快照（只作为 import/export 的当前位置，不按六个状态存） ──
    hand_pivots = {}
    for pivot_short in key_ripple.hand_pivots.values():
        pivot_obj = key_ripple.obj(pivot_short)
        if pivot_obj is None:
            raise ValueError(
                f"导出失败：找不到枢轴控制器 {key_ripple.obj_name(pivot_short)}")
        root_location = get_controller_location_in_root(key_ripple, pivot_obj)
        hand_pivots[pivot_short] = {
            "location": _pos(list(pivot_obj.location)),
            "location_in_controller_root": _pos(list(root_location)),
        }
    result["hand_pivots"] = hand_pivots

    # ── 键盘基准点 ──────────────────────────────────────────
    for position_key, obj_name in key_ripple.key_board_positions.items():
        full = key_ripple.obj_name(obj_name)
        if full in bpy.data.objects:
            obj = bpy.data.objects[full]
            result["key_board_positions"][position_key] = {
                "name": obj_name,
                "location": _pos(list(obj.location)),
            }

    # ── pole 控件（挂在 ext 下的手指极向量，局部位置） ──
    pole_controllers = {}
    pole_shorts = key_ripple.get_pole_controller_names()
    pole_found = 0
    for pole_short in pole_shorts:
        obj = _resolve_pole_obj(key_ripple, pole_short)
        if obj is not None:
            pole_controllers[pole_short] = {
                "location": _pos(list(obj.location)),
            }
            pole_found += 1
        else:
            print(f"  • pole 控件 {key_ripple.obj_name(pole_short)} 不存在，跳过（请先 Setup 创建）")
    result["pole_controller"] = pole_controllers
    print(f"  • pole 控件：{pole_found}/{len(pole_shorts)} 个")

    # ── head 记录器（手指大关节，挂在手掌 H_* 下，记局部位置） ──
    finger_shorts = list(key_ripple.finger_controllers.values())
    head_controllers = ext_utils.head_controller_entries(
        key_ripple, finger_shorts, _pos)
    result["head_controller"] = head_controllers
    print(f"  • head 记录器：{len(head_controllers)}/{len(finger_shorts)} 个")

    # ── 脚部控件（脚 IK 与脚 pole）：坐姿演奏者摆放脚用，不参与演奏计算 ──
    foot_controllers = {}
    foot_found = 0
    for controller_key, controller_short in key_ripple.foot_controllers.items():
        full = key_ripple.obj_name(controller_short)
        obj = bpy.data.objects.get(full)
        if obj is None:
            print(f"  • 脚部控件 {full} 不存在，跳过（请先 Setup 创建）")
            continue
        entry = {"location": _pos(list(obj.location))}
        # 脚 pole 只取位置；脚 IK 控件还要带旋转（决定脚的朝向）
        if not controller_key.endswith("_pole"):
            entry["rotation_quaternion"] = _rot(list(obj.rotation_quaternion))
        foot_controllers[controller_short] = entry
        foot_found += 1
    result["foot_controller"] = foot_controllers
    print(f"  • 脚部控件：{foot_found}/{len(key_ripple.foot_controllers)} 个")

    # ── 写入文件 ────────────────────────────────────────────
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(result, f, default=list, indent=4, ensure_ascii=False)
    print(f".avatar 已导出到 {file_path}")


def import_avatar(
    file_path: str,
    key_ripple: KeyRipple,
    skeleton,
) -> bool:
    """从 .avatar 文件导入数据。

    状态数据写入骨骼自定义属性，键盘基准点应用到 Empty 物体。
    """
    if not file_path.endswith(".avatar"):
        print("错误: 选择的文件不是 .avatar 文件")
        return False

    if not os.path.exists(file_path):
        print(f"错误: 文件不存在: {file_path}")
        return False

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"成功读取 .avatar 文件: {file_path}")
        try:
            validate_avatar_schema_v2(data)
        except ValueError as schema_error:
            print(f"错误: {schema_error}")
            return False

        # ── 解析 recorder 格式，按 (key_type, position_type) 分组 ──
        def parse_recorder_name(name):
            parts = name.split("_")
            if len(parts) < 3:
                return None
            pos_type = parts[0]      # "high" / "low" / "middle"
            key_type = parts[1]      # "white" / "black"
            ctrl_name = "_".join(parts[2:])  # 可能带后缀，如 "0_L_Jd"
            return (pos_type, key_type, ctrl_name)

        grouped = defaultdict(dict)

        # 手指记录器
        for side_key in ("left_finger_recorders", "right_finger_recorders"):
            recorders = data.get("finger_recorders", {}).get(side_key, {})
            for rec_name, rec_info in recorders.items():
                parsed = parse_recorder_name(rec_name)
                if parsed is None:
                    continue
                pos_type, key_type, ctrl_name = parsed
                entry = {
                    "location": rec_info.get("location", [0, 0, 0]),
                    "rotation": rec_info.get("rotation_quaternion", [1, 0, 0, 0]),
                }
                grouped[(key_type, pos_type)][ctrl_name] = entry

        # 手掌记录器
        for side_key in ("left_hand_recorders", "right_hand_recorders"):
            recorders = data.get("hand_recorders", {}).get(side_key, {})
            for rec_name, rec_info in recorders.items():
                parsed = parse_recorder_name(rec_name)
                if parsed is None:
                    continue
                pos_type, key_type, ctrl_name = parsed
                entry = {
                    "location": rec_info.get("location", [0, 0, 0]),
                    "rotation": rec_info.get("rotation_quaternion", [1, 0, 0, 0]),
                }
                grouped[(key_type, pos_type)][ctrl_name] = entry

        # 肘部记录器（局部位置/旋转 + 相对 controller_root 的位置）
        elbow_recorders = data.get("elbow_recorders", {})
        for side_key in ("left_elbow_recorders", "right_elbow_recorders"):
            recorders = elbow_recorders.get(side_key, {})
            for rec_name, rec_info in recorders.items():
                parsed = parse_recorder_name(rec_name)
                if parsed is None:
                    continue
                pos_type, key_type, ctrl_name = parsed
                entry = {
                    "location": list(rec_info.get("location", [0, 0, 0])),
                    "rotation": list(
                        rec_info.get("rotation_quaternion", [1, 0, 0, 0])),
                    "location_in_controller_root": list(
                        rec_info.get("location_in_controller_root", [0, 0, 0])),
                }
                grouped[(key_type, pos_type)][ctrl_name] = entry

        # Head_Control 记录器
        target_recorders = data.get("target_points_recorders", {})
        head_recorders = target_recorders.get(
            "head_position_recorders", target_recorders)
        for rec_name, rec_info in head_recorders.items():
            parsed = parse_recorder_name(rec_name)
            if parsed is None:
                continue
            pos_type, key_type, ctrl_name = parsed
            entry = {
                "location": rec_info.get("location", [0, 0, 0]),
                "rotation": rec_info.get("rotation_quaternion", [1, 0, 0, 0]),
            }
            grouped[(key_type, pos_type)][ctrl_name] = entry

        # ── 写入骨骼自定义属性 ────────────────────────────
        for (key_type_str, pos_type_str), ctrl_dict in grouped.items():
            state_entry = {
                "key_type": key_type_str,
                "position_type": pos_type_str,
                "controllers": ctrl_dict,
            }
            kt = KeyType.WHITE if key_type_str == "white" else KeyType.BLACK
            pt = PositionType.HIGH if pos_type_str == "high" else \
                PositionType.LOW if pos_type_str == "low" else PositionType.MIDDLE
            set_state_data(skeleton, kt, pt, state_entry)

        # ── 键盘基准点 ──────────────────────────────────────
        kb_data = data.get("key_board_positions", {})
        for position_key, position_info in kb_data.items():
            obj_name = position_info.get("name")
            # 旧文件基准点无后缀：若场景中找不到，尝试用当前演奏者后缀解析
            full = key_ripple.obj_name(obj_name) if obj_name else ""
            target = full if full in bpy.data.objects else (
                obj_name if obj_name in bpy.data.objects else None)
            if target:
                obj = bpy.data.objects[target]
                loc = position_info.get("location")
                if loc:
                    obj.location = loc
                    print(f"  ✓ 设置 {target} 位置: {loc}")

        # ── pole_controller：把局部位置应用到对应 pole 控件 ──
        pole_data = data.get("pole_controller", {})
        for pole_short, pole_info in pole_data.items():
            obj = _resolve_pole_obj(key_ripple, pole_short)
            if obj is None:
                print(f"  • pole 控件 {key_ripple.obj_name(pole_short)} 不存在，跳过")
                continue
            loc = pole_info.get("location")
            if loc:
                obj.location = loc
                print(f"  ✓ 设置 {obj.name} 位置: {loc}")

        # ── head_controller：手指大关节记录器（挂在 H_* 下，局部位置） ──
        head_data = data.get("head_controller", {})
        head_applied = ext_utils.apply_head_controller_entries(
            key_ripple, head_data)
        print(f"  • head 记录器：写入 {head_applied}/{len(head_data)} 个")

        # ── hand_pivots：HP_L / HP_R 当前快照（只用局部 location 还原） ──
        hand_pivots = data.get("hand_pivots", {})
        for pivot_short in _HAND_PIVOT_NAMES:
            pivot_obj = key_ripple.obj(pivot_short)
            if pivot_obj is None:
                print(f"  • 枢轴控件 {key_ripple.obj_name(pivot_short)} 不存在，跳过")
                continue
            pivot_location = hand_pivots[pivot_short].get("location")
            if isinstance(pivot_location, (list, tuple)) and len(pivot_location) == 3:
                pivot_obj.location = tuple(float(value) for value in pivot_location)
                print(f"  ✓ 设置 {pivot_obj.name} 当前快照位置: {list(pivot_location)}")

        # ── foot_controller：脚部控件（位置 + 旋转）与脚 pole（位置） ──
        foot_data = data.get("foot_controller", {})
        for controller_short, foot_info in foot_data.items():
            full = key_ripple.obj_name(controller_short)
            obj = bpy.data.objects.get(full)
            if obj is None:
                print(f"  • 脚部控件 {full} 不存在，跳过")
                continue
            loc = foot_info.get("location")
            if loc:
                obj.location = loc
            quat = foot_info.get("rotation_quaternion")
            if quat and len(quat) == 4:
                obj.rotation_mode = "QUATERNION"
                obj.rotation_quaternion = quat
            print(f"  ✓ 设置 {obj.name}: {loc}")

        print(f".avatar 已从 {file_path} 成功导入")
        return True

    except json.JSONDecodeError:
        print(f"错误: {file_path} 不是有效的JSON文件")
        return False
    except Exception as e:
        print(f"导入过程中发生错误: {str(e)}")
        return False
