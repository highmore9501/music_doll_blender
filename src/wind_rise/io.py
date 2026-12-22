# wind_rise/io.py
"""WindRise 乐器模块 —— .wind 文件导入/导出"""

import json
import os

import bpy  # type: ignore

from ..common import io_utils
from ..common import ext_utils
from ..common import performer_utils
from ..common import state_io
from .enums import (
    midi_to_name, iter_finger_controllers, iter_foot_controllers,
    iter_pole_controllers,
)
from .state import (
    _get_wind_data,
    _set_wind_data,
    get_force_shape_keys,
    get_instrument_shape_keys,
    set_force_shape_keys,
    set_instrument_shape_keys,
)

_STATE_KEY = "wind_rise_state_data"


def _normalize_wind_path(path: str) -> str:
    if not path:
        raise ValueError("请先设置人物信息路径")
    if not path.endswith(".wind"):
        path = os.path.splitext(path)[0] + ".wind"
    return path


def export_wind(file_path: str, skeleton, min_note: int, max_note: int,
                for_unreal: bool = False,
                instrument_type: str | None = None) -> str:
    """从骨骼 JSON 全量读出，写入 .wind 文件。

    for_unreal=True 时坐标转换为 Unreal 空间，is_unreal 字段随之置 True。
    instrument_type 用于写入导出文件的 config.instrument_type。
    """
    _pos = io_utils.to_unreal_position if for_unreal else (lambda p: p)
    _rot = io_utils.to_unreal_rotation if for_unreal else (lambda r: r)

    if skeleton is None:
        raise ValueError("请先选择目标骨骼")

    file_path = _normalize_wind_path(file_path)

    data = _get_wind_data(skeleton)
    config = dict(data.get("config", {}))
    if instrument_type is not None:
        config["instrument_type"] = instrument_type
    elif "instrument_type" not in config:
        config["instrument_type"] = ""
    config["min_note"] = min_note
    config["max_note"] = max_note
    config["description"] = config.get("description", "")
    config["is_unreal"] = for_unreal
    config["force_shape_keys"] = get_force_shape_keys(skeleton)
    config["instrument_shape_keys"] = get_instrument_shape_keys(skeleton)
    config["instrument_mesh_name"] = config.get("instrument_mesh_name", "")

    # 保证 note_info 覆盖完整音域（无记录的填空条目）
    saved = {item["note"]: item for item in data.get("note_info", []) if item}
    note_info = []
    for note_num in range(min_note, max_note + 1):
        if note_num in saved:
            entry = dict(saved[note_num])
            entry["character_shape_keys"] = entry.get(
                "character_shape_keys") or []
            entry["instrument_shape_keys"] = entry.get(
                "instrument_shape_keys") or []
            if for_unreal:
                raw_ctrls = entry.get("controllers", {})
                entry["controllers"] = {
                    k: {
                        "location": _pos(v.get("location", [0, 0, 0])),
                        "rotation": _rot(v.get("rotation", [1, 0, 0, 0])),
                    }
                    for k, v in raw_ctrls.items()
                }
            note_info.append(entry)
        else:
            note_info.append({
                "note": note_num,
                "name": midi_to_name(note_num),
                "controllers": {},
                "character_shape_keys": [],
                "instrument_shape_keys": [],
            })

    export_data = {"config": config, "note_info": note_info}

    # controller_root_offset 的静止补偿值（只保留标准字段 rest_offset，
    # 兼容旧文件读取 reset_offset）。
    rest_offset = (
        data.get("rest_offset")
        or data.get("reset_offset")
        or config.get("rest_offset")
        or config.get("reset_offset")
    )
    if rest_offset is not None:
        export_data["rest_offset"] = rest_offset

    # pole_controller：挂在 ext 下的手指 pole 控件局部位置（短名键）
    suffix = performer_utils.suffix_from_object(skeleton) or ""
    pole_controllers = {}
    pole_shorts = list(iter_pole_controllers())
    pole_found = 0
    for pole_short in pole_shorts:
        full = performer_utils.resolve(pole_short, suffix)
        obj = bpy.data.objects.get(full)
        if obj is None:
            print(f"  • pole 控件 {full} 不存在，跳过（请先 Setup 创建）")
            continue
        pole_controllers[pole_short] = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
        }
        pole_found += 1
    export_data["pole_controller"] = pole_controllers
    print(f"  • pole 控件：{pole_found}/{len(pole_shorts)} 个")

    # head_controller：手指大关节记录器（挂在手掌 H_* 下，局部位置）
    finger_shorts = []
    for hand in ("L", "R"):
        finger_shorts.extend(iter_finger_controllers(hand))
    head_controllers = {}
    for finger_short in finger_shorts:
        head_short = ext_utils.head_recorder_short(finger_short)
        full = performer_utils.resolve(head_short, suffix)
        obj = bpy.data.objects.get(full)
        if obj is None:
            print(f"  • head 记录器 {full} 不存在，跳过（请先 Setup 创建）")
            continue
        head_controllers[head_short] = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
        }
    export_data["head_controller"] = head_controllers
    print(f"  • head 记录器：{len(head_controllers)}/{len(finger_shorts)} 个")

    # foot_controller：脚部控件（位置 + 旋转）与脚 pole（位置），只用于摆姿势。
    # 脚部极向量以 FP 开头（F_L / FP_L 成对出现）
    foot_controllers = {}
    foot_shorts = list(iter_foot_controllers())
    foot_found = 0
    for foot_short in foot_shorts:
        full = performer_utils.resolve(foot_short, suffix)
        obj = bpy.data.objects.get(full)
        if obj is None:
            print(f"  • 脚部控件 {full} 不存在，跳过（请先 Setup 创建）")
            continue
        entry = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
        }
        if not foot_short.startswith("FP"):
            entry["rotation_quaternion"] = _rot([
                obj.rotation_quaternion.w,
                obj.rotation_quaternion.x,
                obj.rotation_quaternion.y,
                obj.rotation_quaternion.z,
            ])
        foot_controllers[foot_short] = entry
        foot_found += 1
    export_data["foot_controller"] = foot_controllers
    print(f"  • 脚部控件：{foot_found}/{len(foot_shorts)} 个")

    # controller_root_offset 的当前变换值（不写入 note_info，仅作为顶层 offset）
    root_offset_name = performer_utils.resolve(
        "controller_root_offset", suffix)
    root_offset_obj = bpy.data.objects.get(root_offset_name)
    if root_offset_obj is not None:
        root_offset = {
            "location": _pos([
                root_offset_obj.location.x,
                root_offset_obj.location.y,
                root_offset_obj.location.z,
            ]),
            "rotation": _rot([
                root_offset_obj.rotation_quaternion.w,
                root_offset_obj.rotation_quaternion.x,
                root_offset_obj.rotation_quaternion.y,
                root_offset_obj.rotation_quaternion.z,
            ]),
        }
        export_data["rest_offset"] = root_offset

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(export_data, f, ensure_ascii=False, indent=2)

    return file_path


def import_wind(file_path: str, skeleton) -> dict:
    """从 .wind 文件读入，全量写入骨骼 JSON，返回 config 供 UI 回填。"""
    if skeleton is None:
        raise ValueError("请先选择目标骨骼")
    if not file_path:
        raise ValueError("请先设置人物信息路径")
    if not file_path.endswith(".wind"):
        raise ValueError("请选择 .wind 文件")
    if not os.path.exists(file_path):
        raise ValueError(f"文件不存在：{file_path}")

    with open(file_path, "r", encoding="utf-8") as f:
        file_data = json.load(f)

    config = file_data.get("config", {})
    note_info = file_data.get("note_info", [])
    if not isinstance(note_info, list):
        raise ValueError(".wind 文件缺少有效的 note_info")

    # 保留骨骼上已有的 config 字段，仅覆盖文件中存在的键
    existing = _get_wind_data(skeleton)
    existing_config = existing.get("config", {})
    existing_config.update(config)

    if isinstance(config.get("force_shape_keys"), list):
        set_force_shape_keys(skeleton, list(config["force_shape_keys"]))
    if isinstance(config.get("instrument_shape_keys"), list):
        set_instrument_shape_keys(skeleton, list(
            config["instrument_shape_keys"]))

    rest_offset = file_data.get("rest_offset") or file_data.get("reset_offset")
    if rest_offset is not None:
        existing_config["rest_offset"] = rest_offset

    write_data = {
        "config": existing_config,
        "note_info": [item for item in note_info if isinstance(item, dict)],
    }
    if rest_offset is not None:
        write_data["rest_offset"] = rest_offset
    _set_wind_data(skeleton, write_data)

    # pole_controller：把局部位置应用到对应 pole 控件
    suffix = performer_utils.suffix_from_object(skeleton) or ""
    pole_data = file_data.get("pole_controller", {})
    for pole_short, pole_info in pole_data.items():
        full = performer_utils.resolve(pole_short, suffix)
        obj = bpy.data.objects.get(full)
        if obj is None:
            print(f"  • pole 控件 {full} 不存在，跳过")
            continue
        loc = pole_info.get("location")
        if loc:
            obj.location = loc
            print(f"  ✓ 设置 {full} 位置: {loc}")

    # head_controller：把局部位置应用到对应 head_* 记录器
    head_data = file_data.get("head_controller", {})
    head_applied = 0
    for short, head_info in head_data.items():
        full = performer_utils.resolve(short, suffix)
        obj = bpy.data.objects.get(full)
        if obj is None:
            print(f"  • head 记录器 {full} 不存在，跳过")
            continue
        loc = head_info.get("location")
        if loc:
            obj.location = loc
            head_applied += 1
    print(f"  • head 记录器：写入 {head_applied}/{len(head_data)} 个")

    # foot_controller：脚部控件（位置 + 旋转）与脚 pole（位置）
    for foot_short, foot_info in file_data.get("foot_controller", {}).items():
        full = performer_utils.resolve(foot_short, suffix)
        obj = bpy.data.objects.get(full)
        if obj is None:
            print(f"  • 脚部控件 {full} 不存在，跳过")
            continue
        loc = foot_info.get("location")
        if loc:
            obj.location = loc
        quat = foot_info.get("rotation_quaternion")
        if isinstance(quat, (list, tuple)) and len(quat) == 4:
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = quat
        print(f"  ✓ 设置 {full}: {loc}")

    # controller_root_offset：恢复静止补偿值
    if rest_offset is not None:
        root_name = performer_utils.resolve("controller_root_offset", suffix)
        obj = bpy.data.objects.get(root_name)
        if obj is not None:
            loc = rest_offset.get("location")
            rot = rest_offset.get("rotation")
            if loc is not None:
                obj.location = loc
            if isinstance(rot, (list, tuple)) and len(rot) == 4:
                obj.rotation_mode = "QUATERNION"
                obj.rotation_quaternion = rot
                print(f"  ✓ 设置 {root_name} offset: {loc} / {rot}")

    return existing_config
