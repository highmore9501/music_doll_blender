# harp_glide/animation.py
"""HarpGlide 乐器模块 —— 动画生成（迁移自 harp_blender_addon/tools/animation_generator.py）

fcurve 工具改调 common.animation_utils，不在模块内重复定义。
所有控件查找通过 performer_utils.resolve 加演奏者后缀。
"""

import json
import os

import bpy  # type: ignore

from ..common import performer_utils
from ..common import animation_utils
from ..common import activity_visibility


# Rust 端控制器键 → Blender 短名前缀（加 _L / _R 后缀）
_HAND_CTRL_MAP = {
    "h":      "H",
    "thumb":  "T",
    "index":  "I",
    "middle": "M",
    "ring":   "R",
    "pinky":  "P",
    "hp":     "HP",
}


# ── 内部辅助 ─────────────────────────────────────────────────

def _resolve(short: str, suffix: str) -> str:
    return performer_utils.resolve(short, suffix)


def _get_obj(short: str, suffix: str):
    return bpy.data.objects.get(_resolve(short, suffix))


def _clear(obj) -> None:
    """清除物体的关键帧动画，并把它原来的动作从文件里删掉。

    driver 一并保留（ext / Mid_Hand 等辅助控件的动画来自 driver）。
    """
    animation_utils.clear_animation_preserve_drivers(obj)


def _ensure_action(obj) -> None:
    if not obj.animation_data:
        obj.animation_data_create()
    animation_utils.get_or_create_action(obj, f"{obj.name}_anim")


def _write_loc_rot(obj, loc_frames, locations, quat_frames, quats) -> None:
    """批量写入 location + rotation_quaternion"""
    _ensure_action(obj)
    if locations:
        for i in range(3):
            fc = animation_utils.get_or_create_fcurve(obj, "location", i)
            animation_utils.write_fcurve_points(
                fc, zip(loc_frames, [l[i] for l in locations]))
    if quats:
        obj.rotation_mode = "QUATERNION"
        for i in range(4):
            fc = animation_utils.get_or_create_fcurve(
                obj, "rotation_quaternion", i)
            animation_utils.write_fcurve_points(
                fc, zip(quat_frames, [q[i] for q in quats]))


def _collect_loc_rot(keyframes, pos_getter, rot_getter):
    """从关键帧列表提取 loc/rot 数组（含四元数符号一致性处理）"""
    loc_frames, locations = [], []
    quat_frames, quats = [], []
    prev_quat = None
    for kf in keyframes:
        frame = int(kf["frame"])
        pos = pos_getter(kf)
        rot = rot_getter(kf)
        if pos and len(pos) == 3:
            loc_frames.append(frame)
            locations.append(list(pos))
        if rot and len(rot) == 4:
            quat = list(rot)
            if prev_quat is not None and sum(a*b for a, b in zip(prev_quat, quat)) < 0:
                quat = [-x for x in quat]
            prev_quat = quat
            quat_frames.append(frame)
            quats.append(quat)
    return loc_frames, locations, quat_frames, quats


# ── 竖琴支点动画 ─────────────────────────────────────────────

def generate_harp_animation(harp_path: str, suffix: str = "") -> None:
    print("\n=== 生成竖琴动画 ===")
    obj = _get_obj("harp_pivot", suffix)
    if not obj:
        print("  ⚠ 场景中未找到 harp_pivot，跳过")
        return
    _clear(obj)
    with open(harp_path, "r", encoding="utf-8") as f:
        kfs = json.load(f)
    lf, locs, qf, quats = _collect_loc_rot(
        kfs,
        pos_getter=lambda k: k.get("location"),
        rot_getter=lambda k: k.get("rotation"))
    _write_loc_rot(obj, lf, locs, qf, quats)
    print(f"  ✓ 竖琴动画：{len(kfs)} 帧")


# ── 演奏者动画（head + 双脚 + 双手 + Mid_Hand） ────────────────

def generate_performance_animation(perf_path: str, suffix: str = "") -> None:
    print("\n=== 生成表演者动画 ===")
    with open(perf_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # head
    head_obj = _get_obj("Head", suffix)
    if head_obj and "head" in data:
        _clear(head_obj)
        lf, locs, qf, quats = _collect_loc_rot(
            data["head"],
            lambda k: k.get("location"),
            lambda k: k.get("rotation"))
        _write_loc_rot(head_obj, lf, locs, qf, quats)
        print(f"  ✓ 头部：{len(data['head'])} 帧")

    # 双脚
    for foot_key, short, label in (
            ("left_foot",  "F_L", "左脚"),
            ("right_foot", "F_R", "右脚")):
        foot_obj = _get_obj(short, suffix)
        if foot_obj and foot_key in data:
            _clear(foot_obj)
            lf, locs, qf, quats = _collect_loc_rot(
                data[foot_key],
                lambda k: k.get("foot_position"),
                lambda k: k.get("foot_rotation"))
            _write_loc_rot(foot_obj, lf, locs, qf, quats)
            print(f"  ✓ {label}：{len(data[foot_key])} 帧")

    # 双手
    for hand_key, side, label in (
            ("left_hand",  "L", "左手"),
            ("right_hand", "R", "右手")):
        if hand_key in data:
            _generate_hand_animation(data[hand_key], side, label, suffix)

    # Mid_Hand
    mid_obj = _get_obj("Mid_Hand", suffix)
    if mid_obj and "mid_hand" in data:
        _clear(mid_obj)
        lf, locs, qf, quats = _collect_loc_rot(
            data["mid_hand"],
            lambda k: k.get("transform", {}).get("position"),
            lambda k: k.get("transform", {}).get("rotation"))
        _write_loc_rot(mid_obj, lf, locs, qf, quats)
        print(f"  ✓ Mid_Hand：{len(data['mid_hand'])} 帧")


def _generate_hand_animation(hand_kfs: list, side: str, label: str,
                             suffix: str) -> None:
    """单手控制器批量写关键帧"""
    # 先清动画
    for blender_base in _HAND_CTRL_MAP.values():
        obj = _get_obj(f"{blender_base}_{side}", suffix)
        if obj:
            _clear(obj)

    obj_data: dict = {}
    prev_quats: dict = {}

    for kf in hand_kfs:
        ctrl_key = kf.get("controller_name", "")
        blender_base = _HAND_CTRL_MAP.get(ctrl_key)
        if not blender_base:
            continue
        full = _resolve(f"{blender_base}_{side}", suffix)
        obj = bpy.data.objects.get(full)
        if not obj:
            continue

        frame = int(kf["frame"])
        tf = kf.get("transform", {})
        entry = obj_data.setdefault(full, {
            "obj": obj,
            "loc_frames": [], "locations": [],
            "quat_frames": [], "quats": []})

        pos = tf.get("position")
        if pos:
            entry["loc_frames"].append(frame)
            entry["locations"].append(list(pos))

        rot = tf.get("rotation")
        if rot:
            quat = list(rot)
            if full in prev_quats and sum(a*b for a, b in zip(prev_quats[full], quat)) < 0:
                quat = [-x for x in quat]
            prev_quats[full] = quat
            entry["quat_frames"].append(frame)
            entry["quats"].append(quat)

    for entry in obj_data.values():
        _write_loc_rot(entry["obj"],
                       entry["loc_frames"], entry["locations"],
                       entry["quat_frames"], entry["quats"])
    print(f"  ✓ {label}：处理 {len(hand_kfs)} 条关键帧记录")


# ── Shape Key 动画（shape key 名不带演奏者后缀，按演奏者归属挑 mesh）──

# 弦振动事件的「拨弦手 → shape key 方向后缀」
# 双排弦时左右两排弦各有自己的 shape key（左手弹左排 _L、右手弹右排 _R）；
# 单排弦的数据不带 hand，shape key 名也就没有方向后缀。
_HAND_KEY_SUFFIXES = {"left": "_L", "right": "_R"}

# 承载弦振动 shape key 的 mesh 的探测名：双排弦只保留一排、或两排合并后
# 全部带方向后缀时，`string0_inner` 可能不存在，故带后缀的名字也要试。
_STRING_MESH_PROBE_NAMES = ("string0_inner", "string0_inner_L", "string0_inner_R")


def _string_shape_key_name(event: dict) -> str:
    """弦振动事件 → shape key 名：弦索引 + 振动方向 +（双排弦的）方向后缀

    - 索引：`string_index`（0-46），缺了就返回空串（调用方跳过该事件）；
    - 方向：拇指拨弦 = `outer`，其余手指 = `inner`；
    - 后缀：数据带 `hand`（"left" / "right"）= 双排弦 → 拼 `_L` / `_R`；
      不带 = 单排弦 → 不拼后缀。

    例：string12_inner / string12_inner_L / string12_outer_R
    """
    string_index = event.get("string_index")
    if string_index is None:
        return ""
    direction = "outer" if event.get("is_thumb") else "inner"
    hand = str(event.get("hand") or "").strip().lower()
    return f'string{string_index}_{direction}{_HAND_KEY_SUFFIXES.get(hand, "")}'


def _find_obj_with_shape_key(name: str, suffix: str = ""):
    """按 shape key 名查找 mesh。

    shape key 名（string{n}_inner/outer、pedal_X_stateY）本身不带演奏者后缀，
    多个演奏者会重名，因此有后缀时优先挑归属本演奏者的 mesh
    （弦物体在 Strings_<后缀>、乐器网格在 Instruments_<后缀>）；
    找不到归属信息时退回「第一个命中」的旧行为。
    """
    fallback = None
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.data.shape_keys:
            continue
        if name not in obj.data.shape_keys.key_blocks:
            continue
        if not suffix:
            return obj
        if performer_utils.suffix_from_object(obj) == suffix:
            return obj
        if fallback is None:
            fallback = obj
    return fallback


def _find_string_mesh(suffix: str = ""):
    """查找承载弦振动 shape key 的 mesh（合并后的整把弦、或单根弦都算）"""
    for probe_name in _STRING_MESH_PROBE_NAMES:
        found = _find_obj_with_shape_key(probe_name, suffix)
        if found is not None:
            return found
    return None


def generate_shape_key_animations(pedal_path: str = "", string_path: str = "",
                                  suffix: str = "") -> None:
    """整合生成竖琴的踏板 + 弦振动 Shape Key 动画（Blender 4.x/5.x 兼容）。

    pedal 与 string 的 shape key 位于同一物体上，因此先合并两类数据、
    只清理一次 shape key 动画、再一次性写入（对齐 fret_dance / key_ripple 模式）。
    """
    print("\n=== 生成 Shape Key 动画（踏板 + 弦振动）===")

    # 第一步：收集所有要写入的数据，按 shape_keys 对象分组
    # id(shape_keys) -> {shape_keys, obj_name, data: {sk_name: (frames, values)}}
    sk_writes = {}

    def _collect(obj, shape_data) -> None:
        sk_data = obj.data.shape_keys
        entry = sk_writes.setdefault(id(sk_data), {
            "shape_keys": sk_data,
            "obj_name": obj.name,
            "data": {}})
        for sk_name, ed in shape_data.items():
            entry["data"][sk_name] = (ed["frames"], ed["values"])

    if pedal_path:
        pedal_obj = _find_obj_with_shape_key("pedal_A_state0", suffix)
        if pedal_obj:
            key_blocks = pedal_obj.data.shape_keys.key_blocks
            with open(pedal_path, "r", encoding="utf-8") as f:
                events = json.load(f)
            shape_data: dict = {}
            for ev in events:
                sk_name = ev.get("pedal_state", "")
                if not key_blocks.get(sk_name):
                    continue
                frame = int(ev["data"]["frame"])
                value = ev["data"]["value"]
                shape_data.setdefault(sk_name, {"frames": [], "values": []})
                shape_data[sk_name]["frames"].append(frame)
                shape_data[sk_name]["values"].append(value)
            _collect(pedal_obj, shape_data)
            print(f"  ✓ 踏板 Shape Key：{len(events)} 个事件")
        else:
            print("  ⚠ 未找到含 pedal_A_state0 的物体，跳过踏板动画")

    if string_path:
        string_obj = _find_string_mesh(suffix)
        if string_obj:
            key_blocks = string_obj.data.shape_keys.key_blocks
            with open(string_path, "r", encoding="utf-8") as f:
                events = json.load(f)
            shape_data = {}
            missing_count = 0
            for ev in events:
                sk_name = _string_shape_key_name(ev)
                if not sk_name:
                    continue
                if not key_blocks.get(sk_name):
                    missing_count += 1
                    continue
                shape_data.setdefault(sk_name, {"frames": [], "values": []})
                shape_data[sk_name]["frames"].append(int(ev["frame"]))
                shape_data[sk_name]["values"].append(ev["value"])
            _collect(string_obj, shape_data)
            print(f"  ✓ 弦振动 Shape Key：{len(events)} 个事件")
            if missing_count:
                print(f"  ⚠ 其中 {missing_count} 个事件在 {string_obj.name} 上"
                      f"找不到对应 Shape Key（检查弦 mesh 的 shape key 名"
                      f"是否带 _L / _R 后缀，与数据里的 hand 是否一致）")
        else:
            print("  ⚠ 未找到含 string0_inner 的物体，跳过弦动画")

    if not sk_writes:
        return

    # 第二步：对涉及的 shape_keys 各清理一次动画（同一物体即一次）
    for entry in sk_writes.values():
        animation_utils.clear_animation_and_discard(entry["shape_keys"])

    # 第三步：一次性批量写入所有 shape key 关键帧
    for entry in sk_writes.values():
        sk_data = entry["shape_keys"]
        if not sk_data.animation_data:
            sk_data.animation_data_create()
        animation_utils.get_or_create_action(
            sk_data, f"{entry['obj_name']}_shape_keys")
        for sk_name, (frames, values) in entry["data"].items():
            fc = animation_utils.get_or_create_fcurve(
                sk_data, f'key_blocks["{sk_name}"].value')
            animation_utils.write_fcurve_points(fc, zip(frames, values))


# ── 顶层入口 ─────────────────────────────────────────────────

def generate_all_animations(
    report_path: str,
    suffix: str = "",
    write_activity_curve: bool = True,
) -> None:
    """读 .harpglide report，调用四个子动画生成函数"""
    with open(report_path, "r", encoding="utf-8") as f:
        report = json.load(f)

    report_dir = os.path.dirname(report_path)

    def _abs(p: str) -> str:
        return p if os.path.isabs(p) else os.path.normpath(
            os.path.join(report_dir, p))

    harp_path = _abs(report.get("harp_animation", ""))
    perf_path = _abs(report.get("performance_animation", ""))
    pedal_path = _abs(report.get("pedal_shape_animation", ""))
    str_path = _abs(report.get("string_animation", ""))

    if harp_path and os.path.exists(harp_path):
        generate_harp_animation(harp_path, suffix)
    if perf_path and os.path.exists(perf_path):
        generate_performance_animation(perf_path, suffix)
    if (pedal_path and os.path.exists(pedal_path)) or (str_path and os.path.exists(str_path)):
        generate_shape_key_animations(
            pedal_path if pedal_path and os.path.exists(pedal_path) else "",
            str_path if str_path and os.path.exists(str_path) else "",
            suffix)

    activity_visibility.apply_from_manifest(
        report_path, suffix, write_activity_curve)

    print("\n✓ 全部动画生成完成")
