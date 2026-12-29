# zheng_drift/io.py
"""ZhengDrift 乐器模块 —— .zheng_master 标准姿势导入导出
（迁移自 zheng_blender_addon/zheng_recorders.py）

格式保持兼容（Rust 端继续消费）：JSON 键一律用**短名**（如 s0head / H_L_Normal_far），
仅 Blender 内对象查找用带演奏者后缀的完整名。

- STRING_RECORDERS：弦位置标记（对象，物理参考点）；
- LEFT/RIGHT_HAND_RECORDERS：左右手状态（存演奏者骨骼自定义属性，见 state.py）；
  TP_L/TP_R 只属于静态 pole_controller，不写入手状态记录器；
- FOOT_CONTROLLERS：脚部控制器（对象）；HEAD_SAMPLES：头部采样（存骨骼）。
"""

import json
import os
import re
from collections import defaultdict

import bpy  # type: ignore

from ..common import state_io as _sio
from ..common import io_utils
from ..common import ext_utils

from .state import STATE_KEY, HEAD_SAMPLE_KEY, missing_head_sample_states


def _print_missing_head_samples(skeleton) -> None:
    """导出/导入后提示还缺哪些头部样本（只提示，不影响文件写出与读入）"""
    missing = missing_head_sample_states(skeleton)
    if not missing:
        print(" • 头部采样齐全（头部原点 + 12 条）")
        return
    print(f" ⚠ 头部采样不完整，缺 {len(missing)} 项：{'、'.join(missing)}")
    print("   （不影响导出/导入；补上对应手部状态的头部位置后重新导出即可）")


def _nested_dict():
    return defaultdict(_nested_dict)


def _old_pole_short(pole_short: str) -> str | None:
    """新 pole 短名 → 旧命名短名（一次性迁移）：'TP_L' → 'T_L_pole'（其余新旧一致）"""
    if pole_short.startswith("TP_"):
        return f"T_{pole_short[3:]}_pole"
    return None


def _resolve_pole_obj(config, pole_short: str):
    """按新名查找 pole 物体；找不到时回退旧命名并把物体改名为新名（幂等迁移）"""
    full = config.obj_name(pole_short)
    obj = bpy.data.objects.get(full)
    if obj is not None:
        return obj
    old_short = _old_pole_short(pole_short)
    if old_short:
        old_full = config.obj_name(old_short)
        old_obj = bpy.data.objects.get(old_full)
        if old_obj is not None:
            old_obj.name = full
            print(f"  [迁移] pole 控件 {old_full} → {full}")
            return old_obj
    return None


def _short_of(config, full: str) -> str:
    """完整对象名 → 短名（去掉演奏者后缀）"""
    if config.suffix:
        marker = "_" + config.suffix
        if full.endswith(marker):
            return full[: -len(marker)]
    return full


# 只属于静态 pole_controller 的手指极向量：不参与左右手状态记录器
_POLE_ONLY_SHORTS = {"TP_L", "TP_R"}


def _valid_controller_shorts(config, hand: str) -> set[str]:
    """返回指定手的有效控制器短名集合（排除手指极向量 TP_L/TP_R 与 *_pole）"""
    controllers = (config.left_hand_controllers if hand == "left"
                   else config.right_hand_controllers)
    shorts = set()
    for key, short in controllers.items():
        if key.endswith("_pole") and "_ik_pivot" not in key:
            continue
        if short in _POLE_ONLY_SHORTS:
            continue
        shorts.add(short)
    return shorts


def export_recorder_info(file_path: str, config, skeleton,
                         for_unreal: bool = False) -> None:
    """导出所有记录器的位置和旋转信息到 .zheng_master JSON 文件。

    for_unreal=True 时坐标转换为 Unreal 空间，is_unreal 字段随之置 True。
    """
    _pos = io_utils.to_unreal_position if for_unreal else (lambda p: p)
    _rot = io_utils.to_unreal_rotation if for_unreal else (lambda r: r)

    # 落盘文件名固定为 .zheng_master：面板上只写了文件名、或从别的乐器换了路径时，
    # 都在这里补成标准后缀，免得写出一份没有扩展名、Rust/Unreal 端认不出的文件。
    file_path = io_utils.ensure_extension(file_path, ".zheng_master")

    print("\n开始导出记录器信息...")
    print(f"目标文件：{file_path}")

    result = _nested_dict()

    # 弦位置记录器（对象，物理参考点）
    string_count = 0
    for recorder_key, recorder_name in config.string_recorders.items():
        full = config.obj_name(recorder_name)
        if full in bpy.data.objects:
            obj = bpy.data.objects[full]
            result['STRING_RECORDERS'][recorder_name] = {
                'location': _pos(list(obj.location)),
                'rotation': _rot(list(obj.rotation_quaternion)),
            }
            string_count += 1

    # 左手/右手状态记录器（从骨骼读取；键 = 短名_动作_位置）
    state = _sio.get_state_data(skeleton, STATE_KEY, {}) or {}
    left_hand_count = 0
    right_hand_count = 0
    for hand_key, section, valid_shorts in (
            ("left_hand", "LEFT_HAND_RECORDERS",
             _valid_controller_shorts(config, "left")),
            ("right_hand", "RIGHT_HAND_RECORDERS",
             _valid_controller_shorts(config, "right"))):
        side = state.get(hand_key, {})
        for action_str, positions in side.items():
            for pos_str, controllers in positions.items():
                for full, ctrl_data in controllers.items():
                    short = _short_of(config, full)
                    if not short or short not in valid_shorts:
                        # TP_L/TP_R 等极向量只属于静态 pole_controller：
                        # 旧状态数据里即使残留，也不导出到手状态记录器
                        continue
                    recorder_name = f"{short}_{action_str}_{pos_str}"
                    result[section][recorder_name] = {
                        "location": _pos(ctrl_data.get("location", [0, 0, 0])),
                        "rotation": _rot(ctrl_data.get("rotation", [1, 0, 0, 0])),
                    }
                    if hand_key == "left_hand":
                        left_hand_count += 1
                    else:
                        right_hand_count += 1

    # 脚部控制器
    foot_count = 0
    for controller_key, controller_name in config.foot_controllers.items():
        full = config.obj_name(controller_name)
        if full in bpy.data.objects:
            obj = bpy.data.objects[full]
            result['FOOT_CONTROLLERS'][controller_name]['location'] = _pos(
                list(obj.location))
            result['FOOT_CONTROLLERS'][controller_name]['rotation'] = _rot(
                list(obj.rotation_quaternion))
            foot_count += 1

    # 头部采样数据（存骨骼自定义属性）
    # 头部原点 + 左右手各 6 个手部状态一条：该状态下手在哪、头在哪。
    head_sample_count = 0
    head_data = _sio.get_state_data(skeleton, HEAD_SAMPLE_KEY, {}) or {}
    head_samples_out = {}
    origin_entry = head_data.get("origin")
    if origin_entry is not None:
        head_samples_out['origin'] = {
            'location': _pos(list(origin_entry["location"]))
        }
        head_sample_count += 1
    for hand_key in ("left", "right"):
        side_samples = {}
        for state_key, sample in (head_data.get(hand_key, {}) or {}).items():
            side_samples[state_key] = {
                'hand_location': _pos(list(sample["hand_location"])),
                'head_location': _pos(list(sample["head_location"])),
            }
            head_sample_count += 1
        if side_samples:
            head_samples_out[hand_key] = side_samples
    if head_samples_out:
        result['HEAD_SAMPLES'] = head_samples_out

    # pole 控件（挂在 ext 下的手指极向量，导出局部位置）
    pole_count = 0
    pole_controllers = {}
    pole_shorts = config.get_pole_controller_shorts()
    for pole_short in pole_shorts:
        obj = _resolve_pole_obj(config, pole_short)
        if obj is not None:
            pole_controllers[pole_short] = {
                'location': _pos(list(obj.location)),
            }
            pole_count += 1
        else:
            print(f"  • pole 控件 {config.obj_name(pole_short)} 不存在，跳过（请先 Setup 创建）")
    result['pole_controller'] = pole_controllers

    # head 记录器（手指大关节，挂在手掌 H_* 下，局部位置）
    finger_shorts = [f"{base}_{hand}" for hand in ("L", "R")
                     for base in ("T", "I", "M", "R", "P")]
    head_controllers = ext_utils.head_controller_entries(
        config, finger_shorts, _pos)
    result['head_controller'] = head_controllers
    print(f"  • head 记录器：{len(head_controllers)}/{len(finger_shorts)} 个")

    # 标记数据来源（Rust 端按 is_blender 判断坐标系：true=Blender，false=Unreal）
    result['is_blender'] = not for_unreal

    # 写入文件
    data = json.dumps(result, indent=4)
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(data)

    total_count = string_count + left_hand_count + \
        right_hand_count + foot_count + head_sample_count + pole_count
    print("\n" + "=" * 60)
    print("✓ 记录器信息导出成功!")
    print("=" * 60)
    print(f" • 弦位置记录器：{string_count} 个")
    print(f" • 左手状态记录器：{left_hand_count} 个")
    print(f" • 右手状态记录器：{right_hand_count} 个")
    print(f" • 脚部控制器：{foot_count} 个")
    print(f" • 头部采样：{head_sample_count - (1 if 'origin' in head_samples_out else 0)}/12 条，"
          f"头部原点：{'已采集' if 'origin' in head_samples_out else '未采集'}")
    print(f" • pole 控件：{pole_count}/{len(pole_shorts)} 个")
    print(f" • 总计：{total_count} 个对象")
    print(f"  • 文件路径：{file_path}")
    _print_missing_head_samples(skeleton)
    print("=" * 60)


def import_recorder_info(file_path: str, config, skeleton) -> None:
    """从 .zheng_master JSON 文件导入记录器信息。

    - 弦位置标记写回对象；
    - 左右手状态写入骨骼自定义属性（之后用 Load 应用到控制器）；
    - 脚部/双线性辅助控制器写回对象。
    """
    print("\n开始导入记录器信息...")
    print(f"源文件：{file_path}")

    try:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"找不到文件：{file_path}")

        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        loaded_count = 0

        # 弦位置记录器（对象，物理参考点）
        string_loaded = 0
        if 'STRING_RECORDERS' in data:
            for recorder_name, location_data in data['STRING_RECORDERS'].items():
                if recorder_name in config.string_recorders.values():
                    full = config.obj_name(recorder_name)
                    if full in bpy.data.objects:
                        obj = bpy.data.objects[full]
                        obj.location = location_data['location']
                        if 'rotation' in location_data:
                            obj.rotation_quaternion = location_data['rotation']
                        string_loaded += 1
        loaded_count += string_loaded

        # 左手/右手状态记录器（写入骨骼自定义属性；键 = 短名_动作_位置）
        pattern = re.compile(
            r"^(.*)_(Normal|Press|Tremolo)_(far|middle|near)$")
        state = _sio.get_state_data(skeleton, STATE_KEY, {}) or {}
        left_hand_loaded = 0
        right_hand_loaded = 0
        for hand_key, section, valid_shorts in (
                ("left_hand", "LEFT_HAND_RECORDERS",
                 _valid_controller_shorts(config, "left")),
                ("right_hand", "RIGHT_HAND_RECORDERS",
                 _valid_controller_shorts(config, "right"))):
            if section not in data:
                continue
            for recorder_name, pose_data in data[section].items():
                m = pattern.match(recorder_name)
                if not m:
                    continue
                short, action_str, pos_str = m.group(1), m.group(2), m.group(3)
                if short not in valid_shorts:
                    continue
                entry = {
                    "location": pose_data.get("location", [0, 0, 0]),
                    "rotation": pose_data.get("rotation", [1, 0, 0, 0]),
                }
                (state.setdefault(hand_key, {})
                 .setdefault(action_str, {})
                 .setdefault(pos_str, {})[short]) = entry
                if hand_key == "left_hand":
                    left_hand_loaded += 1
                else:
                    right_hand_loaded += 1
        _sio.set_state_data(skeleton, STATE_KEY, state)
        loaded_count += left_hand_loaded + right_hand_loaded

        # 脚部控制器
        foot_loaded = 0
        if 'FOOT_CONTROLLERS' in data:
            for controller_name, controller_data in data['FOOT_CONTROLLERS'].items():
                if controller_name in config.foot_controllers.values():
                    full = config.obj_name(controller_name)
                    if full in bpy.data.objects:
                        obj = bpy.data.objects[full]
                        obj.location = controller_data['location']
                        if 'rotation' in controller_data:
                            obj.rotation_quaternion = controller_data['rotation']
                        foot_loaded += 1
        loaded_count += foot_loaded

        # 头部采样数据（写入骨骼自定义属性：头部原点 + 左右手各状态的样本）
        head_sample_loaded = 0
        if 'HEAD_SAMPLES' in data:
            head_samples_in = data['HEAD_SAMPLES']
            head_data = _sio.get_state_data(
                skeleton, HEAD_SAMPLE_KEY, {}) or {}
            origin_entry = head_samples_in.get('origin')
            if origin_entry and origin_entry.get('location'):
                head_data["origin"] = {"location": list(origin_entry["location"])}
                head_sample_loaded += 1
            for hand_key in ("left", "right"):
                side_samples = head_samples_in.get(hand_key) or {}
                for state_key, sample in side_samples.items():
                    hand_location = sample.get('hand_location')
                    head_location = sample.get('head_location')
                    if hand_location is None or head_location is None:
                        continue
                    head_data.setdefault(hand_key, {})[state_key] = {
                        "hand_location": list(hand_location),
                        "head_location": list(head_location),
                    }
                    head_sample_loaded += 1
            if head_sample_loaded:
                _sio.set_state_data(skeleton, HEAD_SAMPLE_KEY, head_data)
        loaded_count += head_sample_loaded

        # pole 控件（应用局部位置到对应对象）
        pole_loaded = 0
        if 'pole_controller' in data:
            for pole_short, pole_info in data['pole_controller'].items():
                obj = _resolve_pole_obj(config, pole_short)
                if obj is None:
                    print(f"  • pole 控件 {config.obj_name(pole_short)} 不存在，跳过")
                    continue
                loc = pole_info.get('location')
                if loc:
                    obj.location = loc
                    pole_loaded += 1
        loaded_count += pole_loaded

        # head 记录器（应用局部位置到对应 head_* 对象）
        head_data = data.get('head_controller', {})
        head_loaded = ext_utils.apply_head_controller_entries(config, head_data)
        loaded_count += head_loaded

        print("\n" + "=" * 60)
        print("✓ 记录器信息导入成功!")
        print("=" * 60)
        print(f" • 弦位置记录器：{string_loaded} 个")
        print(f" • 左手状态记录器：{left_hand_loaded} 个")
        print(f" • 右手状态记录器：{right_hand_loaded} 个")
        print(f" • 脚部控制器：{foot_loaded} 个")
        print(f" • 头部采样：{head_sample_loaded} 条")
        print(f" • pole 控件：{pole_loaded} 个")
        print(f" • head 记录器：{head_loaded} 个")
        print(f" • 总计：{loaded_count} 个对象")
        print(f"  • 文件路径：{file_path}")
        _print_missing_head_samples(skeleton)
        print("=" * 60)

    except FileNotFoundError as e:
        print(f"\n✗ 错误：{e}")
    except json.JSONDecodeError as e:
        print(f"\n✗ JSON 格式错误：{e}")
    except Exception as e:
        print(f"\n✗ 导入过程中发生错误：{e}")
        import traceback
        traceback.print_exc()
