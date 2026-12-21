# key_ripple/state.py
"""KeyRipple 乐器模块 —— 状态管理（迁移自 key_ripple_blender/tools/state_manager.py）

负责控制器 ↔ 骨骼自定义属性(key_ripple_state_data) 之间的状态存取。
通用搬运用 common.state_io；控制器名按演奏者后缀解析。
"""

import json

import bpy  # type: ignore

from ..common import state_io as _sio
from .config import (
    KeyRipple,
    HandType,
    KeyType,
    PositionType,
    get_effective_world_matrix,
)


_ELBOW_SHORT_NAMES = ("left_elbow", "right_elbow")
_LEGACY_PIVOT_SHORT_NAMES = ("HP_L", "HP_R")


def get_true_transform_value(obj, transform_type):
    """获取对象的真实变换值，处理约束器影响（复用 common.state_io）"""
    return _sio.get_true_transform_value(obj, transform_type)


# ── 骨骼自定义属性读写 ─────────────────────────────────────────────


def get_state_data(skeleton, key_type: KeyType, position_type: PositionType) -> dict | None:
    """从骨骼读取指定 (key_type, position_type) 的状态条目"""
    raw = skeleton.get("key_ripple_state_data")
    arr = json.loads(raw) if raw else []
    for item in arr:
        if item.get("key_type") == key_type.value and item.get("position_type") == position_type.value:
            return item
    return None


def get_controller_location_in_root(key_ripple: KeyRipple, controller) -> list:
    """求控件位置在 controller_root 坐标系下的坐标（先刷新依赖图）。"""
    controller_root = key_ripple.obj("controller_root")
    if controller_root is None:
        raise ValueError(f"找不到控制器根 {key_ripple.obj_name('controller_root')}")
    if controller is None:
        raise ValueError("目标控制器不存在")
    bpy.context.view_layer.update()
    root_world = get_effective_world_matrix(controller_root)
    controller_world = get_effective_world_matrix(controller)
    root_position = root_world.inverted() @ controller_world.translation
    return [root_position.x, root_position.y, root_position.z]


def _local_rotation_quaternion(controller) -> list:
    """读取肘部控件的本地旋转四元数（w, x, y, z）。"""
    if controller.rotation_mode == "QUATERNION":
        quaternion = controller.rotation_quaternion.copy()
    else:
        quaternion = controller.matrix_basis.to_quaternion()
    return [quaternion.w, quaternion.x, quaternion.y, quaternion.z]


def _elbow_state_entry(key_ripple: KeyRipple, controller) -> dict:
    """记录一个肘部控件：局部位置/旋转与相对 controller_root 的位置。"""
    return {
        "location": [controller.location.x, controller.location.y, controller.location.z],
        "rotation": _local_rotation_quaternion(controller),
        "location_in_controller_root": get_controller_location_in_root(
            key_ripple, controller),
    }


def clean_legacy_pivots(skeleton) -> int:
    """从所有已保存状态中移除旧式 HP_L / HP_R 记录；返回清掉的条数。"""
    raw = skeleton.get("key_ripple_state_data")
    if not raw:
        return 0
    try:
        entries = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return 0
    if not isinstance(entries, list):
        return 0
    removed_count = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        controllers = entry.get("controllers", {})
        if not isinstance(controllers, dict):
            continue
        for pivot_name in _LEGACY_PIVOT_SHORT_NAMES:
            if pivot_name in controllers:
                del controllers[pivot_name]
                removed_count += 1
    if removed_count:
        skeleton["key_ripple_state_data"] = json.dumps(
            entries, ensure_ascii=False)
    return removed_count


def set_state_data(skeleton, key_type: KeyType, position_type: PositionType, data: dict) -> None:
    """写入指定 (key_type, position_type) 的状态条目到骨骼（合并 controllers 而非替换）"""
    raw = skeleton.get("key_ripple_state_data")
    arr = json.loads(raw) if raw else []
    if not isinstance(arr, list):
        arr = []
    # 旧状态里的 HP 记录一律清掉；HP 只由 ext_elbow 链在运行时算出。
    for existing_item in arr:
        if not isinstance(existing_item, dict):
            continue
        existing_controllers = existing_item.get("controllers", {})
        if not isinstance(existing_controllers, dict):
            continue
        for pivot_name in _LEGACY_PIVOT_SHORT_NAMES:
            existing_controllers.pop(pivot_name, None)
        existing_item["controllers"] = existing_controllers
    incoming_controllers = data.get("controllers", {})
    for pivot_name in _LEGACY_PIVOT_SHORT_NAMES:
        incoming_controllers.pop(pivot_name, None)
    data["controllers"] = incoming_controllers
    for i, item in enumerate(arr):
        if item.get("key_type") == key_type.value and item.get("position_type") == position_type.value:
            existing_ctrl = item.get("controllers", {})
            new_ctrl = data.get("controllers", {})
            existing_ctrl.update(new_ctrl)
            item["controllers"] = existing_ctrl
            arr[i] = item
            break
    else:
        arr.append(data)
    skeleton["key_ripple_state_data"] = json.dumps(arr, ensure_ascii=False)


# ── 控制器 ↔ 字典数据搬运 ──────────────────────────────────────────


def copy_transfer_between_object_and_dict(obj, data_dict: dict, direction: str = "set",
                                          key: str | None = None):
    """obj ↔ JSON dict 之间的数据搬运（复用 common.state_io）

    key 指定数据键（默认 obj.name）；key_ripple 场景控件带演奏者后缀，
    但骨骼/avatar 数据键用短名（key=短名），保证不同演奏者数据结构一致。
    """
    return _sio.copy_transfer_between_object_and_dict(
        obj, data_dict, direction, key=key)


# ── 控制器名称收集 ──────────────────────────────────────────────────


def _get_controllers_for_hand(key_ripple: KeyRipple, hand_type: HandType) -> list:
    """返回指定手部的全部控制器【短名】（数据键，无演奏者后缀）

    场景控件用完整名（key_ripple.obj_name(短名)）查找；
    骨骼/avatar 数据键用短名，保证不同演奏者同一乐器的数据结构完全一致。
    """
    names = []
    for fn, ctrl_name in key_ripple.finger_controllers.items():
        if (hand_type == HandType.LEFT and ctrl_name.endswith("_L")) or \
           (hand_type == HandType.RIGHT and ctrl_name.endswith("_R")):
            names.append(ctrl_name)
    for role, ctrl_name in key_ripple.hand_controllers.items():
        if (hand_type == HandType.LEFT and ctrl_name.endswith("_L")) or \
           (hand_type == HandType.RIGHT and ctrl_name.endswith("_R")):
            names.append(ctrl_name)
    if hand_type == HandType.LEFT:
        names.append(key_ripple.elbow_controllers["left_elbow_controller"])
        names.append("Head_Control")
    else:
        names.append(key_ripple.elbow_controllers["right_elbow_controller"])
    return names


# ── 保存 / 加载 ─────────────────────────────────────────────────────


def save_state(
    key_ripple: KeyRipple,
    skeleton,
    hand_type: HandType,
    key_type: KeyType,
    position_type: PositionType,
) -> None:
    """一次性保存指定手部 + Head_Control 的控制器状态到骨骼"""
    clean_legacy_pivots(skeleton)
    bpy.context.view_layer.update()
    controller_names = _get_controllers_for_hand(key_ripple, hand_type)
    data = {
        "key_type": key_type.value,
        "position_type": position_type.value,
        "controllers": {},
    }
    for short_name in controller_names:
        ctrl = bpy.data.objects.get(key_ripple.obj_name(short_name))
        if ctrl is None:
            continue
        if short_name in _ELBOW_SHORT_NAMES:
            data["controllers"][short_name] = _elbow_state_entry(key_ripple, ctrl)
        else:
            copy_transfer_between_object_and_dict(
                ctrl, data["controllers"], "set", key=short_name)

    set_state_data(skeleton, key_type, position_type, data)
    print(f"已保存 {hand_type.value} 手 {key_type.value}/{position_type.value} "
          f"({len(data['controllers'])} 个控制器)")


def load_state(
    key_ripple: KeyRipple,
    skeleton,
    hand_type: HandType,
    key_type: KeyType,
    position_type: PositionType,
) -> None:
    """从骨骼加载控制器状态并应用到指定手部 + Head_Control"""
    clean_legacy_pivots(skeleton)
    data = get_state_data(skeleton, key_type, position_type)
    if data is None:
        raise ValueError(
            f"未找到 {key_type.value}/{position_type.value} 的已保存数据，请先保存")

    controller_names = _get_controllers_for_hand(key_ripple, hand_type)
    loaded = 0
    for short_name in controller_names:
        ctrl = bpy.data.objects.get(key_ripple.obj_name(short_name))
        if ctrl is None:
            continue
        if short_name not in data.get("controllers", {}):
            continue
        copy_transfer_between_object_and_dict(
            ctrl, data["controllers"], "load", key=short_name)
        loaded += 1

    bpy.context.view_layer.update()
    print(f"已加载 {hand_type.value} 手 {key_type.value}/{position_type.value} "
          f"({loaded} 个控制器)")


def migrate_elbow_state_placeholders(key_ripple: KeyRipple, skeleton) -> dict:
    """把旧六状态结构迁移为 15 项：删除 HP，并为缺失的肘部字段填入当前初始位姿。

    这些当前位姿只用于结构迁移，不是作者摆样采集的数据。已有肘部样本不覆盖，
    只补齐缺失字段。返回结构化统计供迁移日志使用。
    """
    clean_legacy_pivots(skeleton)
    raw = skeleton.get("key_ripple_state_data")
    entries = json.loads(raw) if raw else []
    if not isinstance(entries, list):
        raise ValueError("key_ripple_state_data 不是列表，无法迁移")
    bpy.context.view_layer.update()

    elbow_objects = {}
    for elbow_short in _ELBOW_SHORT_NAMES:
        elbow_obj = key_ripple.obj(elbow_short)
        if elbow_obj is None:
            raise ValueError(
                f"找不到肘部控制器 {key_ripple.obj_name(elbow_short)}，无法生成占位记录")
        elbow_objects[elbow_short] = elbow_obj
    current_entries = {
        elbow_short: _elbow_state_entry(key_ripple, elbow_obj)
        for elbow_short, elbow_obj in elbow_objects.items()
    }

    added_count = 0
    patched_count = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        controllers = entry.setdefault("controllers", {})
        for elbow_short in _ELBOW_SHORT_NAMES:
            current_entry = current_entries[elbow_short]
            existing_entry = controllers.get(elbow_short)
            if not isinstance(existing_entry, dict):
                controllers[elbow_short] = dict(current_entry)
                added_count += 1
                continue
            patched = False
            for field_name in (
                    "location", "rotation", "location_in_controller_root"):
                if field_name not in existing_entry:
                    existing_entry[field_name] = current_entry[field_name]
                    patched = True
            if patched:
                patched_count += 1

    skeleton["key_ripple_state_data"] = json.dumps(entries, ensure_ascii=False)
    return {
        "state_count": len(entries),
        "added_elbow_entries": added_count,
        "patched_elbow_entries": patched_count,
    }
