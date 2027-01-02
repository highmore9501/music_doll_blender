# beat_bloom/animation.py
"""BeatBloom 乐器模块 —— 动画生成（迁移自 beat_bloom_addon/make_animation.py）

通用动画工具（fcurve / shape key / 清帧）改调 common.animation_utils。
清帧时默认保留 driver：手指 ext 控件的动画来自 driver，被 animation_data_clear()
扫到就再也回不来。双手中点（Middle_Hand）的位置来自动画关键帧，不在此列。
"""

import json

import bpy  # type: ignore

from ..common import performer_utils
from ..common import animation_utils
from .enums import HAND_PIVOT_SHORTS


def clear_all_keyframe(collection_names=None, exclude_names=None, suffix=""):
    """清除关键帧（按演奏者后缀隔离）"""
    animation_utils.clear_all_keyframe(collection_names, exclude_names, suffix)


def clear_all_keyframe_preserve_drivers(collection_names=None, exclude_names=None,
                                        suffix=""):
    """清除关键帧但保留 driver（只摘 action / NLA，不碰 driver）"""
    animation_utils.clear_all_keyframe_preserve_drivers(
        collection_names, exclude_names, suffix)


def driver_protected_object_names(suffix=""):
    """列出清关键帧时必须跳过的物体名 —— 它们的动画是 driver，不是关键帧。

    - 各手指 ext 辅助控件 `ext_<手指>_<手>`（位置 = 2 × 手指，+X 轴指向手掌）；
    - 兜底：清理范围内的任何当前挂着 driver 的物体（以后新增的 driver 控件也不会被误伤）。

    这些物体被 `animation_data_clear()` 扫到就会丢掉 driver（ext 不再跟随手指），
    而且只有重新 Setup 才会重建，所以清理前先把名字收集好、交给 exclude_names 挡掉。
    """
    collected_names = []
    for collection_short in ("drum", "addons"):
        collection = bpy.data.collections.get(
            performer_utils.resolve(collection_short, suffix))
        if collection is None:
            continue
        animation_utils.collect_collection_objects(
            collection, [], collected_names)

    suffix_marker = "_" + suffix if suffix else ""
    protected_names = []
    for object_name in collected_names:
        obj = bpy.data.objects.get(object_name)
        if obj is None or object_name in protected_names:
            continue
        short_name = object_name
        if suffix_marker and object_name.endswith(suffix_marker):
            short_name = object_name[:-len(suffix_marker)]
        if (short_name.startswith("ext_")
                or (obj.animation_data and obj.animation_data.drivers)):
            protected_names.append(object_name)
    return protected_names


def _clear_hand_pivot_keyframe_animation(suffix: str = "") -> None:
    """清掉 HP_L / HP_R 的旧关键帧动作，只保留驱动器。"""
    for pivot_short in HAND_PIVOT_SHORTS:
        pivot_obj = bpy.data.objects.get(
            performer_utils.resolve(pivot_short, suffix))
        if pivot_obj is None or not pivot_obj.animation_data:
            continue
        animation_utils.clear_animation_preserve_drivers(pivot_obj)
        print(f"  • 已清理 {pivot_obj.name} 的旧关键帧（保留驱动器）")


def make_animation_by_path(animation_path: str, suffix: str = "") -> None:
    """根据动画 JSON 批量写入控件 transform 关键帧（位置 + 四元数旋转）

    animation JSON 结构：
      {
        "left_hand_animation":  [{"frame": N, "position": [...], "rotation": [...]}, ...],
        "right_hand_animation": [...],
        "left_foot_animation":  [{"frame": N, "position": [...], "rotation": [...]},...],
        "right_foot_animation": [...],
        "head_control_animation": [{"frame": N, "head_control_position": [...]}, ...],  # optional
        "middle_hand_animation": [{"frame": N, "middle_hand_position": [...]}, ...]     # optional
      }
    """
    with open(animation_path, "r") as f:
        animation_data = json.load(f)

    _clear_hand_pivot_keyframe_animation(suffix)

    object_data = {}
    previous_quaternions = {}

    def _add(short, frame, position=None, rotation=None):
        obj_name = performer_utils.resolve(short, suffix)
        if obj_name not in bpy.data.objects:
            print(f"警告: 物体 {obj_name} 不存在于场景中")
            return
        entry = object_data.setdefault(obj_name, {"frames": []})
        if position is not None:
            entry.setdefault("locations", []).append(position[:3])
        if rotation is not None:
            quat = list(rotation)
            if obj_name in previous_quaternions:
                dot = sum(
                    a * b for a, b in zip(previous_quaternions[obj_name], quat))
                if dot < 0:
                    quat = [-x for x in quat]
            previous_quaternions[obj_name] = quat
            entry.setdefault("quats", []).append(quat)
        entry["frames"].append(frame)

    for d in animation_data.get("left_hand_animation", []):
        f = int(d["frame"])
        _add("H_L",  f, d.get("position"), d.get("rotation"))

    for d in animation_data.get("right_hand_animation", []):
        f = int(d["frame"])
        _add("H_R",  f, d.get("position"), d.get("rotation"))

    for d in animation_data.get("left_foot_animation", []):
        f = int(d["frame"])
        _add("F_L", f, d.get("position"), d.get("rotation"))

    for d in animation_data.get("right_foot_animation", []):
        f = int(d["frame"])
        _add("F_R", f, d.get("position"), d.get("rotation"))

    for d in animation_data.get("head_control_animation", []):
        f = int(d["frame"])
        _add("Head_Control", f, d.get("head_control_position"))

    middle_hand_animation = animation_data.get("middle_hand_animation")
    if middle_hand_animation is None:
        print("警告: 动画里没有 middle_hand_animation，Middle_Hand 不会运动"
              "（请用新版程序重新生成动画）")
    else:
        # 旧场景里中点还挂着驱动器时，驱动器会盖过关键帧，先摘掉
        middle_hand_object = bpy.data.objects.get(
            performer_utils.resolve("Middle_Hand", suffix))
        if middle_hand_object is not None:
            for axis_index in range(3):
                middle_hand_object.driver_remove("location", axis_index)
        for d in middle_hand_animation:
            f = int(d["frame"])
            _add("Middle_Hand", f, d.get("middle_hand_position"))

    # 准备 fcurve
    for obj_name, entry in object_data.items():
        obj = bpy.data.objects[obj_name]
        if not obj.animation_data:
            obj.animation_data_create()
        animation_utils.get_or_create_action(obj, f"{obj_name}_anim")

        if "locations" in entry:
            entry["loc_fcurves"] = [
                animation_utils.get_or_create_fcurve(obj, "location", i)
                for i in range(3)]
        if "quats" in entry:
            obj.rotation_mode = "QUATERNION"
            entry["quat_fcurves"] = [
                animation_utils.get_or_create_fcurve(
                    obj, "rotation_quaternion", i)
                for i in range(4)]

    # 批量写入关键帧
    for obj_name, entry in object_data.items():
        frames = entry["frames"]
        if "loc_fcurves" in entry:
            for i, fc in enumerate(entry["loc_fcurves"]):
                animation_utils.write_fcurve_points(
                    fc, zip(frames, [loc[i] for loc in entry["locations"]]))
        if "quat_fcurves" in entry:
            for i, fc in enumerate(entry["quat_fcurves"]):
                animation_utils.write_fcurve_points(
                    fc, zip(frames, [q[i] for q in entry["quats"]]))

    print(f"✓ 动画已生成 ← {animation_path}")


def make_shape_key_animation(shape_key_animation_path: str) -> None:
    """根据 shape key 动画 JSON 批量写入关键帧

    JSON 结构：[{"drum_kit": "<name>", "animation_data": [{"frame": N, "value": V}, ...]}, ...]
    Shape key 名称约定：<drum_kit>_beat
    """
    with open(shape_key_animation_path, "r") as f:
        sk_data = json.load(f)

    drum_kit_names = list({d["drum_kit"] for d in sk_data})

    # 在场景中搜索 shape key
    found = {}
    for obj in bpy.data.objects:
        if not hasattr(obj.data, "shape_keys") or obj.data.shape_keys is None:
            continue
        for name in drum_kit_names:
            sk_name = f"{name}_beat"
            if sk_name in obj.data.shape_keys.key_blocks:
                found[sk_name] = (obj, obj.data.shape_keys.key_blocks[sk_name])

    # 收集帧数据
    shape_entries = {}
    for item in sk_data:
        sk_name = f"{item['drum_kit']}_beat"
        if sk_name not in found:
            print(f"警告: 找不到 shape key {sk_name}")
            continue
        obj, key_block = found[sk_name]
        entry = shape_entries.setdefault(
            (obj.name, sk_name), {"shape_key": key_block, "frames": [], "values": []})
        for kf in item["animation_data"]:
            entry["frames"].append(int(kf["frame"]))
            entry["values"].append(kf["value"])

    # 批量写入
    for (obj_name, sk_name), entry in shape_entries.items():
        obj = bpy.data.objects[obj_name]
        shape_keys = obj.data.shape_keys
        if not shape_keys.animation_data:
            shape_keys.animation_data_create()
        animation_utils.get_or_create_action(shape_keys, f"{obj_name}_sk")

        fc = animation_utils.get_or_create_fcurve(
            shape_keys, f'key_blocks["{sk_name}"].value')
        animation_utils.write_fcurve_points(
            fc, zip(entry["frames"], entry["values"]))

    print(f"✓ Shape Key 动画已生成 ← {shape_key_animation_path}")
