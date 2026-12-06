"""第 7 步：按 rig.json 写 B/C mapping（骨骼 → 控件），再同步控件初始变换。

B/C mapping 不是「照抄同乐器另一位乐手」：每个控件对应哪根骨，由 Blender 里的约束算出来——
IK 的目标控件落在末端骨的**尾端**（尾端若有子骨就落到子骨的骨头，因为插件只能填骨名），
整世界旋转的控件落在被驱动的那根骨上。目标里没有对应骨的控件（例如只有原点、不受任何约束的
controller_root）**不写进表里**，不要为了「凑满」把它绑到 全ての親 这类骨上。
"""

import json
import os

import unreal

# ============================== CONFIG ==============================
PACKAGE_DIR = r"D:\kr_import\mia_fbx_20261129"
RIG_SPEC_PATH = os.path.join(PACKAGE_DIR, "rig.json")
# 标签前缀 = 乐器缩写（BB_ 只用于架子鼓；手风琴 BP_、钢琴 KR_、弦乐 SF_、吉他 FD_、古筝 ZD_、竖琴 HG_、吹管 WR_、歌手 S_）
PERFORMER_LABEL = "BB_米娅"
SEQUENCE_PATH = "/Game/我开始摇滚了"
# ====================================================================

library = unreal.EditorAssetLibrary
assembly = unreal.MusicDollAssemblyTools
actor_subsystem = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

report = {}


def struct_field(struct_value, *names, default=None):
    for name in names:
        try:
            return getattr(struct_value, name)
        except Exception:
            pass
    return default


def messages_of(result_struct):
    return [str(message) for message in (struct_field(result_struct, "messages", default=[]) or [])]


with open(RIG_SPEC_PATH, "r", encoding="utf-8") as handle:
    spec = json.load(handle)

performer = spec.get("performer") or {}
performer_name = performer.get("name")
suffix = "_" + performer_name if performer_name else ""


def control_name(blender_object_name):
    if suffix and blender_object_name.endswith(suffix):
        return blender_object_name[:-len(suffix)]
    return blender_object_name


unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(library.load_asset(SEQUENCE_PATH))

beat_bloom = None
for actor in actor_subsystem.get_all_level_actors():
    if actor.get_actor_label() == PERFORMER_LABEL:
        beat_bloom = actor
        break
report["performer"] = beat_bloom.get_actor_label() if beat_bloom else None

pairs = []
for entry in spec["bone_control_mapping"]:
    pairs.append((entry["bone"], control_name(entry["control"])))

report["pairs"] = [{"bone": bone, "control": control} for bone, control in pairs]
report["excluded"] = [item["name"] for item in spec.get("controls", [])
                      if control_name(item["name"]) not in {control for _, control in pairs}]

if beat_bloom is not None:
    pair_infos = []
    for bone, control in pairs:
        info = unreal.MusicDollBoneControlPairInfo()
        info.set_editor_property("bone_name", bone)
        info.set_editor_property("control_name", control)
        pair_infos.append(info)

    set_result = assembly.set_bone_control_mapping(beat_bloom, pair_infos)
    report["set"] = {
        "success": bool(struct_field(set_result, "success", "b_success", default=False)),
        "count": int(struct_field(set_result, "affected_count", default=0)),
        "messages": messages_of(set_result),
    }

    sync_result = assembly.sync_bone_control_mapping(beat_bloom)
    report["sync"] = {
        "success": bool(struct_field(sync_result, "success", "b_success", default=False)),
        "count": int(struct_field(sync_result, "affected_count", default=0)),
        "failed": int(struct_field(sync_result, "failed_count", default=0)),
        "messages": messages_of(sync_result),
    }

    readback = assembly.get_bone_control_mapping(beat_bloom)
    entries = struct_field(readback, "pairs", "Pairs", default=[]) or []
    report["readback"] = [
        {"bone": str(struct_field(item, "bone_name", default="")),
         "control": str(struct_field(item, "control_name", default=""))}
        for item in entries
    ]

report["ok"] = bool(report.get("sync", {}).get("success"))
result = report
