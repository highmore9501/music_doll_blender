"""验收：一次读全一个演奏者的装配状态，并把「Blender 里的约束」和「Unreal 图里的节点」逐条对账。

只读，不改任何东西。对账的判据全部来自导出包里的 rig.json：

* 每条 IK：图的链清单 = Blender 链 + 末端骨的下一根（尖端骨），臂 IK 的 EndBone/ChainLength；
* 每条分轴复制旋转：图里有节点、目标骨一致、权重一致（±0.0001）。

任何一条对不上都写进 report["mismatches"]。
"""

import json
import os
import re

import unreal


def rig_models(rig):
    getter = getattr(rig, "get_all_models", None)
    if getter is not None:
        return getter()
    return rig.get_editor_asset().get_all_models()



# ============================== CONFIG ==============================
# 标签前缀 = 乐器缩写（BB_ 只用于架子鼓；手风琴 BP_、钢琴 KR_、弦乐 SF_、吉他 FD_、古筝 ZD_、竖琴 HG_、吹管 WR_、歌手 S_）
PERFORMER_LABEL = "BB_米娅"
SEQUENCE_PATH = "/Game/我开始摇滚了"
PERFORMER_RIG = "/Game/MyCharacters/米娅鼓手/米娅_Drummer_CtrlRig"
KIT_RIG = "/Game/MusicInstructment/米娅_drumkit/米娅_DrumKit_CtrlRig"
PACKAGE_DIR = r"D:\kr_import\mia_fbx_20261129"
# ====================================================================

library = unreal.EditorAssetLibrary
assembly = unreal.MusicDollAssemblyTools
BONE_RE = re.compile(r'\(Type=(Bone|Control),Name="([^"]*)"\)')

report = {"mismatches": []}
actor_subsystem = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

with open(os.path.join(PACKAGE_DIR, "manifest.json"), "r", encoding="utf-8") as handle:
    manifest = json.load(handle)
with open(os.path.join(PACKAGE_DIR, "rig.json"), "r", encoding="utf-8") as handle:
    spec = json.load(handle)

performer_name = (spec.get("performer") or {}).get("name") or ""
suffix = "_" + performer_name if performer_name else ""


def control_name(blender_object_name):
    if suffix and blender_object_name.endswith(suffix):
        return blender_object_name[:-len(suffix)]
    return blender_object_name


performer = None
for actor in actor_subsystem.get_all_level_actors():
    if actor.get_actor_label() == PERFORMER_LABEL:
        performer = actor
        break
report["performer_found"] = performer is not None

if performer is not None:
    state = assembly.inspect_assembly(performer)
    report["state"] = {
        "label": getattr(state, "label", None),
        "performer_mesh": getattr(state, "performer_mesh", None),
        "instrument_mesh": getattr(state, "instrument_mesh", None),
        "config_components": getattr(state, "config_component_count", 0),
        "recorders": getattr(state, "recorder_count", 0),
        "sequence": getattr(state, "sequence_path", None),
        "performer_rig": getattr(state, "performer_rig_name", None),
        "performer_controls": getattr(state, "performer_control_count", 0),
        "performer_bones": getattr(state, "performer_bone_count", 0),
        "instrument_rig": getattr(state, "instrument_rig_name", None),
        "instrument_controls": getattr(state, "instrument_control_count", 0),
        "mapping_count": getattr(state, "mapping_count", 0),
        "has_bone_control_mapping": getattr(state, "has_bone_control_mapping", False),
        "messages": [str(message) for message in (getattr(state, "messages", []) or [])],
    }

# 鼓槌：挂在骨骼上（相对变换 0）
sticks = {}
body_prefix = PERFORMER_LABEL.replace("BB_", "") + "_"
for actor in actor_subsystem.get_all_level_actors():
    label = actor.get_actor_label()
    if label.startswith(body_prefix) and "stick" in label.lower():
        parent = actor.get_attach_parent_actor()
        component = actor.get_editor_property("root_component")
        relative = component.get_editor_property("relative_location") if component else None
        sticks[label] = {
            "parent": parent.get_actor_label() if parent else None,
            "attach_point": str(actor.get_attach_parent_socket_name()) if parent else None,
            "relative": [round(relative.x, 4), round(relative.y, 4), round(relative.z, 4)]
            if relative else None,
        }
report["sticks"] = sticks


def rig_profile(path, label):
    rig = library.load_asset(path)
    if rig is None:
        report["mismatches"].append({"where": label, "problem": "资产不存在"})
        return {"error": "missing"}
    keys = rig.get_hierarchy().get_all_keys()
    counts = {}
    for key in keys:
        name = str(key.type)
        counts[name] = counts.get(name, 0) + 1
    bones = {str(key.name) for key in keys if key.type == unreal.RigElementType.BONE}
    leftover = {}
    for model in rig_models(rig):
        for node in model.get_nodes():
            for pin in node.get_pins():
                try:
                    default_value = str(pin.get_default_value())
                except Exception:
                    continue
                for kind, bone_name in BONE_RE.findall(default_value):
                    if kind == "Bone" and bone_name not in bones and bone_name != "None":
                        leftover[bone_name] = leftover.get(bone_name, 0) + 1
    return {
        "class": rig.get_class().get_name(),
        "elements": len(keys),
        "counts": counts,
        "nodes": len(rig.get_default_model().get_nodes()),
        "variables": [str(item.get_editor_property("name")) for item in rig.get_member_variables()],
        "leftover_bone_refs": leftover,
        "rig": rig,
    }


performer_profile = rig_profile(PERFORMER_RIG, "performer_rig")
kit_profile = rig_profile(KIT_RIG, "kit_rig")
report["performer_rig"] = {key: value for key, value in performer_profile.items() if key != "rig"}
report["kit_rig"] = {key: value for key, value in kit_profile.items() if key != "rig"}
if performer_profile.get("leftover_bone_refs"):
    report["mismatches"].append({"where": "performer_rig",
                                 "problem": "图里还有目标骨架没有的骨名",
                                 "detail": performer_profile["leftover_bone_refs"]})

# ---------------- 按 rig.json 对账 ----------------
performer_rig = performer_profile.get("rig")
if performer_rig is not None:
    model = performer_rig.get_default_model()
    copy_nodes = {}
    blend_ik = []
    for node in model.get_nodes():
        try:
            struct_name = str(node.get_script_struct().get_name())
        except Exception:
            struct_name = ""
        if "CopyRotation" in struct_name:
            target_bone = None
            weight = None
            source_bone = None
            for pin in node.get_pins():
                pin_name = str(pin.get_name())
                if pin_name == "TargetBone":
                    target_bone = BONE_RE.search(str(pin.get_default_value()))
                    target_bone = target_bone.group(2) if target_bone else None
                elif pin_name == "Weight":
                    weight = str(pin.get_default_value())
                elif pin_name == "SourceBone":
                    source_bone = BONE_RE.search(str(pin.get_default_value()))
                    source_bone = source_bone.group(2) if source_bone else None
            copy_nodes[target_bone] = {"node": str(node.get_name()),
                                       "weight": float(weight) if weight else None,
                                       "source": source_bone}
        if "ArcDistributedIK" in struct_name or "BlenderStyleIK" in struct_name:
            items = []
            end_bone = None
            chain_length = None
            for pin in node.get_pins():
                pin_name = str(pin.get_name())
                if pin_name == "Items":
                    items = [name for _, name in BONE_RE.findall(str(pin.get_default_value()))]
                elif pin_name == "EndBone":
                    match = BONE_RE.search(str(pin.get_default_value()))
                    end_bone = match.group(2) if match else None
                elif pin_name == "ChainLength":
                    chain_length = str(pin.get_default_value())
            blend_ik.append({"node": str(node.get_name()), "items": items,
                             "end_bone": end_bone, "chain_length": chain_length})

    ik_rows = []
    arm_nodes = []
    leg_nodes = []
    for node in model.get_nodes():
        try:
            struct_name = str(node.get_script_struct().get_name())
        except Exception:
            struct_name = ""
        pin_values = {}
        for pin in node.get_pins():
            try:
                pin_values[str(pin.get_name())] = str(pin.get_default_value())
            except Exception:
                continue
        if "BlenderStyleIK" in struct_name:
            arm_nodes.append({"node": str(node.get_name()), "pins": pin_values})
        if str(node.get_name()).startswith("IKTwoBone"):
            leg_nodes.append({"node": str(node.get_name()), "pins": pin_values})

    for chain in spec["ik_chains"]:
        effector = control_name(chain["effector_control"])
        expected = chain["chain"] + ([chain["mapping_bone"]]
                                     if chain["mapping_bone"] not in chain["chain"] else [])
        node_entry = next((item for item in blend_ik if item["items"] == expected), None)
        if node_entry is not None:
            row = {"control": effector, "kind": "arc", "node": node_entry["node"],
                   "chain": expected, "blender_chain_length": chain["chain_length"],
                   "end_bone": node_entry.get("end_bone"),
                   "chain_length": node_entry.get("chain_length")}
            if node_entry.get("end_bone") is not None:
                if node_entry["end_bone"] != chain["mapping_bone"]:
                    report["mismatches"].append({"where": "ik", "control": effector,
                                                 "problem": "EndBone 不一致",
                                                 "expected": chain["mapping_bone"],
                                                 "unreal": node_entry["end_bone"]})
            ik_rows.append(row)
            continue

        arm = None
        for candidate in arm_nodes:
            if candidate["pins"].get("EndBone") and chain["mapping_bone"] in candidate["pins"]["EndBone"]:
                arm = candidate
                break
        if arm is not None:
            expected_length = str(len(chain["chain"]) + 1)
            actual_length = arm["pins"].get("ChainLength")
            if actual_length != expected_length and actual_length != expected_length + ".000000":
                report["mismatches"].append({"where": "ik", "control": effector,
                                             "problem": "ChainLength 不一致",
                                             "expected": expected_length, "unreal": actual_length})
            ik_rows.append({"control": effector, "kind": "blender_style", "node": arm["node"],
                            "end_bone": chain["mapping_bone"],
                            "chain_length": actual_length,
                            "blender_chain": chain["chain"]})
            continue

        leg = None
        for candidate in leg_nodes:
            end_ctrl = candidate["pins"].get("End Ctrl", "")
            if ('Name="%s"' % effector) in end_ctrl:
                leg = candidate
                break
        if leg is not None:
            bones = [leg["pins"].get(name, "") for name in ("Bone A", "Bone B", "Bone C")]
            names = [BONE_RE.search(value).group(2) if BONE_RE.search(value) else None
                     for value in bones]
            ik_rows.append({"control": effector, "kind": "two_bone", "node": leg["node"],
                            "bones": names, "blender_chain": chain["chain"]})
            continue

        report["mismatches"].append({"where": "ik", "control": effector,
                                     "problem": "图里没有这条链", "expected": expected})
    report["ik"] = ik_rows

    twist_rows = []
    for entry in spec["copy_rotations"]:
        if not entry["name"].startswith("MD_Twist"):
            continue
        owner = entry["owner_bone"]
        node_entry = copy_nodes.get(owner)
        if node_entry is None:
            report["mismatches"].append({"where": "copy_rotation", "bone": owner,
                                         "problem": "图里没有这条复制旋转"})
            continue
        weight = float(entry.get("influence", 1.0))
        if node_entry["weight"] is None or abs(node_entry["weight"] - weight) > 1e-4:
            report["mismatches"].append({"where": "copy_rotation", "bone": owner,
                                         "problem": "权重不一致", "blender": weight,
                                         "unreal": node_entry["weight"]})
        twist_rows.append({"bone": owner, "node": node_entry["node"], "weight": weight,
                           "source": node_entry["source"]})
    report["copy_rotations"] = twist_rows

    # 每个 CopyRotation 都要在执行链上
    links = {}
    for link in model.get_links():
        try:
            links[str(link.get_target_pin().get_pin_path())] = str(link.get_source_pin().get_pin_path())
        except Exception:
            continue
    unwired = [name for name in copy_nodes
               if name and (copy_nodes[name]["node"] + ".ExecutePin") not in links]
    report["copy_unwired"] = unwired
    if unwired:
        report["mismatches"].append({"where": "copy_rotation", "problem": "节点不在执行链上",
                                     "bones": unwired})

# ---------------- 序列绑定 ----------------
sequence = library.load_asset(SEQUENCE_PATH)
if sequence:
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    bindings = {}
    for binding in sequence.get_bindings():
        tracks = [str(track.get_display_name()) for track in binding.get_tracks()
                  if track.get_class().get_name() == "MovieSceneControlRigParameterTrack"]
        if tracks and binding.get_name().startswith(body_prefix):
            bindings[binding.get_name()] = tracks
    report["sequence_rig_bindings"] = bindings
    if len(bindings) < 2:
        report["mismatches"].append({"where": "sequence", "problem": "Control Rig 轨道不全",
                                     "bindings": bindings})

report["ok"] = not report["mismatches"]
result = report
