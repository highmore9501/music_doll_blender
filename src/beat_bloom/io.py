# beat_bloom/io.py
"""BeatBloom 乐器模块 —— .drummer 文件导入导出

从骨骼自定义属性（beat_bloom_state_data）读写，
导出格式保持扁平键名以兼容 Rust 侧消费：
  RECORDER_INFO  → <component>_<state>_<ctrl_short>
                   鼓组给这颗组件声明了该打法时 →
                     <component>#<technique>_<state>_<ctrl_short>
  MAPPING_HELPERS → Middle_Hand_A/B/C/D、Head_Control_A/B/C/D、Left_Hand_A/B/C/D、Right_Hand_A/B/C/D

HP_L / HP_R 只在 other_controllers 里各输出一次当前位置，不进入状态记录器。
"""

import json

import bpy  # type: ignore

from ..common import io_utils
from ..common import ext_utils
from ..common import performer_utils
from .config import BeatBloomConfig
from .state import (
    DEFAULT_TECHNIQUE,
    POSES_KEY,
    STATE_NAMES,
    _get_state,
    _set_state,
    clean_legacy_pivots,
    component_techniques,
    ensure_component_techniques,
)
from .enums import HAND_LIMBS, HAND_PIVOT_SHORTS


# 双手全部手指（含拇指）的 IK 末端控件：Unreal 导入时只写 Current，
# 初始值由 BoneControlMapping 决定。
IK_CONTROLLER_SHORTS = (
    "T_L", "I_L", "M_L", "R_L", "P_L",
    "T_R", "I_R", "M_R", "R_R", "P_R",
)

# other_controllers 里只记位置的定位控件（其余如鼓槌控制器、pole、head 记录器另行处理）
OTHER_POSITION_SHORTS = ("Look_At",)


def _old_pole_short(pole_short: str) -> str | None:
    """新 pole 短名 → 旧命名短名（一次性迁移）：'T_pole_L' → 'TP_L'，'I_pole_L' → 'I_L_pole'"""
    parts = pole_short.split("_pole_")
    if len(parts) != 2:
        return None
    prefix, hand = parts
    if prefix == "T":
        return f"TP_{hand}"
    return f"{prefix}_{hand}_pole"


def _resolve_pole_obj(cfg, pole_short: str):
    """按新名查找 pole 物体；找不到时回退旧命名并把物体改名为新名（幂等迁移）"""
    full = cfg.obj_name(pole_short)
    obj = bpy.data.objects.get(full)
    if obj is not None:
        return obj
    old_short = _old_pole_short(pole_short)
    if old_short:
        old_full = cfg.obj_name(old_short)
        old_obj = bpy.data.objects.get(old_full)
        if old_obj is not None:
            old_obj.name = full
            print(f"  [迁移] pole 控件 {old_full} → {full}")
            return old_obj
    return None


# ── 导出 ──────────────────────────────────────────────────────

def _declared_technique_ids(component: dict) -> set:
    """这颗组件在鼓组配置里声明了哪些打法 id。

    普通鼓件按肢体分别声明（`drivable_limbs[].techniques`），特殊动作的打法
    直接挂在动作对象上（`techniques`），两处取并集。
    """
    declared_ids = set()
    for drivable_entry in component.get("drivable_limbs", []) or []:
        if not isinstance(drivable_entry, dict):
            continue
        for technique in drivable_entry.get("techniques", []) or []:
            if isinstance(technique, dict) and technique.get("id"):
                declared_ids.add(technique["id"])
    for technique in component.get("techniques", []) or []:
        if isinstance(technique, dict) and technique.get("id"):
            declared_ids.add(technique["id"])
    return declared_ids


def _techniques_to_export(component: dict, techniques: dict) -> list:
    """这次导出哪些打法，以及每条打法对应的键名前缀 [(打法数据, 前缀)]。

    键名规则与 Rust 端 `drum_kit_key_prefix` 一致：
    - 鼓组声明了的打法 → `<组件>#<打法>`；
    - 没声明过的打法（含空 id 的旧数据）只是那条隐式默认打法 → 前缀就是
      组件名，键名里不带 `#`，更不会出现 `#default` 或 `#_`；
    - 没带 `#` 的键名放不下第二条默认打法，所以这类打法只导出其中一条
      （优先 default），组件一条打法都没声明时也就是只导这一条。
    """
    if not techniques:
        return []

    declared_ids = _declared_technique_ids(component)
    exports = []
    for technique_id in sorted(techniques):
        if technique_id and technique_id in declared_ids:
            exports.append(
                (techniques[technique_id], f"{component['name']}#{technique_id}"))

    undeclared_ids = [technique_id for technique_id in techniques
                      if not (technique_id and technique_id in declared_ids)]
    if undeclared_ids:
        default_id = (DEFAULT_TECHNIQUE if DEFAULT_TECHNIQUE in undeclared_ids
                      else sorted(undeclared_ids)[0])
        exports.append((techniques[default_id], component["name"]))
    return exports


def export_drummer(file_path: str, skeleton, drumkit_dict: dict,
                   for_unreal: bool = False) -> None:
    """从骨骼 JSON 导出 .drummer 文件（兼容原扁平格式）

    for_unreal=True 时坐标转换为 Unreal 空间，is_unreal 字段随之置 True。
    """
    _pos = io_utils.to_unreal_position if for_unreal else (lambda p: p)
    _rot = io_utils.to_unreal_rotation if for_unreal else (lambda r: r)

    clean_legacy_pivots(skeleton)
    state_data = _get_state(skeleton)
    suffix = performer_utils.suffix_from_object(skeleton) or ""
    cfg = BeatBloomConfig(performer_suffix=suffix)

    recorder_info = {}
    mapping_helpers_out = {}

    all_components = (drumkit_dict.get("components", [])
                      + drumkit_dict.get("special_actions", []))

    for comp in all_components:
        comp_name = comp["name"]
        techniques = component_techniques(state_data, comp_name)

        for technique_data, prefix in _techniques_to_export(comp, techniques):
            poses = (technique_data.get(POSES_KEY, {})
                     if isinstance(technique_data, dict) else {})

            for state_name, ctrl_map in poses.items():
                if not isinstance(ctrl_map, dict):
                    continue
                for short, ctrl_data in ctrl_map.items():
                    if short in HAND_PIVOT_SHORTS:
                        continue
                    if short == "Head_Control":
                        key = f"{prefix}_{state_name}_Head_Control"
                        recorder_info[key] = {
                            "location": _pos(ctrl_data.get("location", [0, 0, 0]))}
                    else:
                        key = f"{prefix}_{state_name}_{short}"
                        recorder_info[key] = {
                            "location": _pos(ctrl_data.get("location", [0, 0, 0])),
                            "rotation_quaternion": _rot(ctrl_data.get("rotation", [1, 0, 0, 0])),
                            "rotation_mode": "QUATERNION",
                        }

    # rest 状态（原 H_Rest_L / H_Rest_R 等扁平键）
    rest_map = state_data.get("rest", {})
    _REST_KEY_MAP = {
        "H_L":          "H_Rest_L",
        "H_R":          "H_Rest_R",
    }
    for short, flat_key in _REST_KEY_MAP.items():
        if short in rest_map:
            recorder_info[flat_key] = {
                "location": _pos(rest_map[short].get("location", [0, 0, 0])),
                "rotation_quaternion": _rot(rest_map[short].get("rotation", [1, 0, 0, 0])),
                "rotation_mode": "QUATERNION",
            }
    if "Head_Control" in rest_map:
        recorder_info["Head_Control_Rest"] = {
            "location": _pos(rest_map["Head_Control"].get("location", [0, 0, 0]))
        }

    # mapping_helpers
    helpers = state_data.get("mapping_helpers", {})
    for key in ("A", "B", "C", "D"):
        entry = helpers.get(key, {})
        if "Middle_Hand" in entry:
            mapping_helpers_out[f"Middle_Hand_{key}"] = {
                "location": _pos(entry["Middle_Hand"])}
        if "Head_Control" in entry:
            mapping_helpers_out[f"Head_Control_{key}"] = {
                "location": _pos(entry["Head_Control"])}
        if "H_L" in entry:
            mapping_helpers_out[f"Left_Hand_{key}"] = {
                "location": _pos(entry["H_L"].get("location", [0, 0, 0])),
                "rotation_quaternion": _rot(entry["H_L"].get("rotation", [1, 0, 0, 0])),
            }
        if "H_R" in entry:
            mapping_helpers_out[f"Right_Hand_{key}"] = {
                "location": _pos(entry["H_R"].get("location", [0, 0, 0])),
                "rotation_quaternion": _rot(entry["H_R"].get("rotation", [1, 0, 0, 0])),
            }

    export_data = {
        "is_unreal": for_unreal,
        "RECORDER_INFO": recorder_info,
        "MAPPING_HELPERS": mapping_helpers_out,
    }

    # ik_controllers：双手全部手指（含拇指）的 IK 末端控件局部位置
    ik_controllers = {}
    for short in IK_CONTROLLER_SHORTS:
        obj = cfg.obj(short)
        if obj is None:
            print(f"  • IK 末端控件 {cfg.obj_name(short)} 不存在，跳过")
            continue
        ik_controllers[short] = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
        }
    export_data["ik_controllers"] = ik_controllers
    print(f"  • IK 末端控件：{len(ik_controllers)}/{len(IK_CONTROLLER_SHORTS)} 个")

    # other_controllers：只需设定一次的定位 / pole target 控件
    # （Look_At、鼓槌控制器、手指 pole、脚 pole、head 记录器）
    other_controllers = {}
    for short in OTHER_POSITION_SHORTS:
        obj = cfg.obj(short)
        if obj is None:
            print(f"  • 定位控件 {cfg.obj_name(short)} 不存在，跳过")
            continue
        other_controllers[short] = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
        }

    hand_pivot_found = 0
    for short in HAND_PIVOT_SHORTS:
        obj = cfg.obj(short)
        if obj is None:
            print(f"  • 手部轴点控件 {cfg.obj_name(short)} 不存在，跳过")
            continue
        other_controllers[short] = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
        }
        hand_pivot_found += 1
    print(f"  • 手部轴点控件：{hand_pivot_found}/{len(HAND_PIVOT_SHORTS)} 个")

    for short in cfg.stick_controllers.values():
        obj = cfg.obj(short)
        if obj is None:
            print(f"  • 鼓槌控制器 {cfg.obj_name(short)} 不存在，跳过")
            continue
        quat = obj.rotation_quaternion
        other_controllers[short] = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
            "rotation_quaternion": _rot([quat.w, quat.x, quat.y, quat.z]),
        }

    # 挂在 ext 下的手指 pole 控件局部位置（短名键）
    pole_shorts = cfg.get_pole_controller_shorts()
    pole_found = 0
    for pole_short in pole_shorts:
        obj = _resolve_pole_obj(cfg, pole_short)
        if obj is not None:
            other_controllers[pole_short] = {
                "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
            }
            pole_found += 1
        else:
            print(
                f"  • pole 控件 {cfg.obj_name(pole_short)} 不存在，跳过（请先 Setup 创建）")
    print(f"  • pole 控件：{pole_found}/{len(pole_shorts)} 个")

    # 脚 pole 只记位置；左右脚 IK 控件 F_L / F_R 全程都在运动，
    # 击打位置已由 RECORDER_INFO 的状态记录保存，不在这里记录。
    foot_pole_shorts = list(cfg.foot_pole_controllers.values())
    foot_pole_found = 0
    for foot_pole_short in foot_pole_shorts:
        obj = cfg.obj(foot_pole_short)
        if obj is None:
            print(f"  • 脚部 pole 控件 {cfg.obj_name(foot_pole_short)} 不存在，跳过")
            continue
        other_controllers[foot_pole_short] = {
            "location": _pos([obj.location.x, obj.location.y, obj.location.z]),
        }
        foot_pole_found += 1
    print(f"  • 脚部 pole 控件：{foot_pole_found}/{len(foot_pole_shorts)} 个")

    # head_controller：手指大关节记录器（挂在手掌 H_* 下，局部位置）
    finger_shorts = [finger_short for hand in ("L", "R")
                     for finger_short in cfg.finger_shorts_for_hand(hand)]
    head_controllers = ext_utils.head_controller_entries(
        cfg, finger_shorts, _pos)
    other_controllers.update(head_controllers)
    print(f"  • head 记录器：{len(head_controllers)}/{len(finger_shorts)} 个")

    export_data["other_controllers"] = other_controllers
    print(f"  • 其它控件：{len(other_controllers)} 个")

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(export_data, f, indent=2, ensure_ascii=False)

    print(f"✓ 导出 {len(recorder_info)} 条记录器信息 → {file_path}")


# ── 导入 ──────────────────────────────────────────────────────

# ── 导入 ──────────────────────────────────────────────────────

def _split_recorder_key(flat_key: str, component_names: set):
    """把 RECORDER_INFO 的扁平键拆成 (组件, 打法, 状态, 控件)。

    带 `#` 的新格式：`<组件>#<打法>_<状态>_<控件>`，打法 id 夹在组件名与状态之间。
    不带的是老格式，等价于一条 `default`。
    `#` 后面是空的（`<组件>#_<状态>_<控件>`，旧文件里有这种畸形键）也等价于
    没打法，同样归到 `default`。
    组件名按最长优先匹配，避免短名抢走长名的键（"Tom" vs "Tom_Low"）。
    """
    rest_str = ""
    if "#" in flat_key:
        component_part, rest = flat_key.split("#", 1)
        if component_part not in component_names:
            return None
        technique_id = DEFAULT_TECHNIQUE
        if "_" in rest:
            technique_id, rest_str = rest.split("_", 1)
            if not technique_id:
                technique_id = DEFAULT_TECHNIQUE
        else:
            return None
    else:
        component_part = None
        for candidate in sorted(component_names, key=len, reverse=True):
            prefix = candidate + "_"
            if flat_key.startswith(prefix):
                component_part = candidate
                rest_str = flat_key[len(prefix):]
                break
        if component_part is None:
            return None
        technique_id = DEFAULT_TECHNIQUE

    parts = rest_str.split("_", 1)
    if len(parts) != 2:
        return None
    state_name, short = parts[0], parts[1]
    if state_name not in STATE_NAMES:
        return None
    return component_part, technique_id, state_name, short


def import_drummer(file_path: str, skeleton, drumkit_dict: dict) -> None:
    """从 .drummer 文件导入，填回骨骼自定义属性 beat_bloom_state_data"""
    with open(file_path, "r", encoding="utf-8") as f:
        import_data = json.load(f)

    if "RECORDER_INFO" not in import_data or "MAPPING_HELPERS" not in import_data:
        raise ValueError("文件格式不正确，缺少 RECORDER_INFO 或 MAPPING_HELPERS 字段")
    if "ik_controllers" not in import_data or "other_controllers" not in import_data:
        raise ValueError(
            "文件格式不正确：缺少 ik_controllers 或 other_controllers 字段"
            "（旧版 .drummer 请用新版插件重新导出）")

    recorder_info = import_data["RECORDER_INFO"]
    mapping_helpers_in = import_data["MAPPING_HELPERS"]

    clean_legacy_pivots(skeleton)
    state_data = _get_state(skeleton)

    all_components = (drumkit_dict.get("components", [])
                      + drumkit_dict.get("special_actions", []))
    component_names = {c["name"] for c in all_components}

    # 解析 RECORDER_INFO
    ignored_legacy_pivots = 0
    for flat_key, ctrl_data in recorder_info.items():
        # rest 状态（固定键）
        rest_reverse = {
            "H_Rest_L":          ("rest", "H_L"),
            "H_Rest_R":          ("rest", "H_R"),
            "Head_Control_Rest": ("rest", "Head_Control"),
        }
        if flat_key in ("HP_Rest_L", "HP_Rest_R"):
            ignored_legacy_pivots += 1
            continue
        if flat_key in rest_reverse:
            section, short = rest_reverse[flat_key]
            rest_entry = state_data.setdefault(section, {})
            if short == "Head_Control":
                rest_entry[short] = {
                    "location": ctrl_data.get("location", [0, 0, 0])}
            else:
                rest_entry[short] = {
                    "location": ctrl_data.get("location", [0, 0, 0]),
                    "rotation": ctrl_data.get("rotation_quaternion", [1, 0, 0, 0]),
                }
            continue

        # 普通 {component}#{technique}_{state}_{ctrl} 或老格式 {component}_{state}_{ctrl}
        parsed = _split_recorder_key(flat_key, component_names)
        if parsed is None:
            continue

        comp_name, technique_id, state_name, short = parsed
        if short in HAND_PIVOT_SHORTS:
            ignored_legacy_pivots += 1
            continue
        techniques = ensure_component_techniques(state_data, comp_name)
        technique_entry = techniques.setdefault(technique_id, {POSES_KEY: {}})
        poses = technique_entry.setdefault(POSES_KEY, {})
        state_entry = poses.setdefault(state_name, {})

        if short == "Head_Control":
            state_entry[short] = {
                "location": ctrl_data.get("location", [0, 0, 0])}
        else:
            state_entry[short] = {
                "location": ctrl_data.get("location", [0, 0, 0]),
                "rotation": ctrl_data.get("rotation_quaternion", [1, 0, 0, 0]),
            }
    if ignored_legacy_pivots:
        print(f"  • 已忽略旧文件里的 {ignored_legacy_pivots} 条逐状态 HP 记录")

    # 解析 MAPPING_HELPERS
    helpers = state_data.setdefault("mapping_helpers", {})
    for key in ("A", "B", "C", "D"):
        entry = helpers.setdefault(key, {})
        mh_key = f"Middle_Hand_{key}"
        hc_key = f"Head_Control_{key}"
        lh_key = f"Left_Hand_{key}"
        rh_key = f"Right_Hand_{key}"

        if mh_key in mapping_helpers_in:
            entry["Middle_Hand"] = mapping_helpers_in[mh_key].get("location", [
                                                                  0, 0, 0])
        if hc_key in mapping_helpers_in:
            entry["Head_Control"] = mapping_helpers_in[hc_key].get("location", [
                                                                   0, 0, 0])
        if lh_key in mapping_helpers_in:
            d = mapping_helpers_in[lh_key]
            entry["H_L"] = {
                "location": d.get("location", [0, 0, 0]),
                "rotation": d.get("rotation_quaternion", [1, 0, 0, 0]),
            }
        if rh_key in mapping_helpers_in:
            d = mapping_helpers_in[rh_key]
            entry["H_R"] = {
                "location": d.get("location", [0, 0, 0]),
                "rotation": d.get("rotation_quaternion", [1, 0, 0, 0]),
            }

    _set_state(skeleton, state_data)

    # ik_controllers / other_controllers → 把对应 Blender 对象移到文件给的位置。
    # Blender 侧两类没有区别；初始值 / 当前值是 Unreal 端的概念。
    suffix = performer_utils.suffix_from_object(skeleton) or ""
    cfg = BeatBloomConfig(performer_suffix=suffix)

    ik_data = import_data["ik_controllers"]
    ik_applied = 0
    for short, info in ik_data.items():
        if short not in IK_CONTROLLER_SHORTS:
            print(f"  • 未知 IK 末端控件键名 {short}，跳过")
            continue
        obj = cfg.obj(short)
        if obj is None:
            print(f"  • IK 末端控件 {cfg.obj_name(short)} 不存在，跳过")
            continue
        loc = info.get("location") if isinstance(info, dict) else None
        if loc and len(loc) == 3:
            obj.location = loc
            ik_applied += 1
            print(f"  ✓ 设置 {obj.name} 位置: {loc}")
    print(f"  • IK 末端控件：写入 {ik_applied}/{len(ik_data)} 个")

    other_data = import_data["other_controllers"]
    stick_shorts = set(cfg.stick_controllers.values())
    pole_shorts = set(cfg.get_pole_controller_shorts())
    foot_pole_shorts = set(cfg.foot_pole_controllers.values())
    finger_shorts = [finger_short for hand in ("L", "R")
                     for finger_short in cfg.finger_shorts_for_hand(hand)]
    head_shorts = {ext_utils.head_recorder_short(finger_short)
                   for finger_short in finger_shorts}
    position_only_shorts = (
        set(OTHER_POSITION_SHORTS) | set(HAND_PIVOT_SHORTS)
        | foot_pole_shorts | head_shorts
    )
    other_applied = 0
    for short, info in other_data.items():
        if short in stick_shorts:
            obj = cfg.obj(short)
        elif short in pole_shorts:
            obj = _resolve_pole_obj(cfg, short)
        elif short in position_only_shorts:
            obj = cfg.obj(short)
        else:
            print(f"  • 未知其它控件键名 {short}，跳过")
            continue
        if obj is None:
            print(f"  • 其它控件 {cfg.obj_name(short)} 不存在，跳过")
            continue
        if not isinstance(info, dict):
            continue
        applied = False
        loc = info.get("location")
        if loc and len(loc) == 3:
            obj.location = loc
            applied = True
            print(f"  ✓ 设置 {obj.name} 位置: {loc}")
        rot = info.get("rotation_quaternion")
        if rot and len(rot) == 4:
            obj.rotation_mode = 'QUATERNION'
            obj.rotation_quaternion = rot
            applied = True
            print(f"  ✓ 设置 {obj.name} 旋转: {rot}")
        if applied:
            other_applied += 1
    print(f"  • 其它控件：写入 {other_applied}/{len(other_data)} 个")

    print(f"✓ 导入完成：{len(recorder_info)} 条记录器信息 ← {file_path}")
