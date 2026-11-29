"""从 MusicDoll 演奏者 .blend 里读出「控制体系」的结构，给 Unreal 的 Control Rig 复现用。

导出 fbx 的时候一起跑，写一份 rig.json。它记录的不是网格，而是人物身上那套约束——

* 每根 IK 链：从哪根骨到哪根骨、几节、目标控件是谁、极向量控件是谁、极角多少；
* 每条「复制旋转」：放在哪根骨上、抄谁的、哪个轴、权重多少、什么空间；
* 骨与控件的对应（B/C mapping 的唯一依据）；
* 头部链（上半身 IK + 头骨复制旋转）。

Unreal 那边不许「照抄别的乐手、只换骨骼名」：链长、极向量、权重都要按这份文件来。

    blender -b --factory-startup -P fbx_rigspec.py -- <模型.blend> [--out rig.json] [--armature 名字]
"""

import json
import os
import sys

import bpy

SCHEMA = 1

# Blender 世界坐标 → Unreal：绕 Z 轴把 Y 取反（两个引擎都是 Z 向上）
def to_unreal_location(value):
    return [round(float(value[0]), 6), round(-float(value[1]), 6), round(float(value[2]), 6)]


def to_unreal_quaternion(quaternion):
    # 反射共轭：轴 (x, y, z) → (x, -y, z)
    return [round(float(quaternion.w), 6), round(float(quaternion.x), 6),
            round(-float(quaternion.y), 6), round(float(quaternion.z), 6)]


def constraint_payload(constraint):
    payload = {
        "name": constraint.name,
        "type": constraint.type,
        "influence": round(float(constraint.influence), 5),
        "mute": bool(constraint.mute),
        "owner_space": getattr(constraint, "owner_space", None),
        "target_space": getattr(constraint, "target_space", None),
        "mix_mode": getattr(constraint, "mix_mode", None),
        "target_object": constraint.target.name if getattr(constraint, "target", None) else None,
        "target_bone": getattr(constraint, "subtarget", "") or None,
    }
    if constraint.type == "IK":
        payload.update({
            "chain_count": int(constraint.chain_count),
            "use_tail": bool(constraint.use_tail),
            "use_stretch": bool(constraint.use_stretch),
            "pole_object": constraint.pole_target.name if constraint.pole_target else None,
            "pole_angle_deg": round(float(constraint.pole_angle) * 180.0 / 3.141592653589793, 4),
        })
    if constraint.type == "COPY_ROTATION":
        axes = "".join(axis for axis, enabled in
                       (("X", constraint.use_x), ("Y", constraint.use_y), ("Z", constraint.use_z))
                       if enabled)
        payload.update({
            "axes": axes,
            "invert": [bool(constraint.invert_x), bool(constraint.invert_y), bool(constraint.invert_z)],
            "use_offset": bool(constraint.use_offset),
        })
    if constraint.type == "COPY_TRANSFORMS":
        payload["mix_mode"] = getattr(constraint, "mix_mode", None)
    return payload


def find_armature(options):
    if options.get("armature"):
        return bpy.data.objects[options["armature"]]
    armatures = [obj for obj in bpy.data.objects if obj.type == "ARMATURE"]
    if len(armatures) != 1:
        raise SystemExit(f"场景里有 {len(armatures)} 套骨架，用 --armature 指定是哪一套")
    return armatures[0]


def collection_parents():
    parents = {}
    for collection in bpy.data.collections:
        for child in collection.children:
            parents[child.name] = collection.name
    return parents


def find_performer(armature):
    """沿集合往上找到 Performers 下面的那个演奏者集合，读它登记的信息。"""
    parents = collection_parents()
    performer_collection = None
    for collection in armature.users_collection:
        current_name = collection.name
        while current_name:
            if parents.get(current_name) == "Performers":
                performer_collection = bpy.data.collections.get(current_name)
                break
            current_name = parents.get(current_name)
        if performer_collection is not None:
            break

    performer = {"collection": performer_collection.name if performer_collection else None,
                 "name": None, "instrument": None, "root_object": None,
                 "info_path": None, "animation_path": None, "skeleton": None}
    if performer_collection is not None:
        for key, target in (("md_name", "name"), ("md_instrument", "instrument"),
                            ("md_info_path", "info_path"), ("md_animation_path", "animation_path"),
                            ("md_skeleton", "skeleton")):
            if key in performer_collection:
                performer[target] = str(performer_collection[key])
        for obj in performer_collection.objects:
            performer["root_object"] = obj.name
            for key, target in (("md_name", "name"), ("md_instrument", "instrument")):
                if performer[target] is None and key in obj:
                    performer[target] = str(obj[key])
    return performer


def control_objects(armature):
    """控制器：控制器集合里的空物体 / 小方块，且名字带这个演奏者的后缀。"""
    suffix = "_" + armature.name.rsplit("_", 1)[-1] if "_" in armature.name else ""
    controls = []
    for collection in bpy.data.collections:
        if "controller" not in collection.name.lower():
            continue
        for obj in collection.objects:
            if obj.type not in {"EMPTY", "MESH"}:
                continue
            if suffix and not obj.name.endswith(suffix):
                continue
            controls.append(obj)
    seen = set()
    unique = []
    for obj in controls:
        if obj.name in seen:
            continue
        seen.add(obj.name)
        unique.append(obj)
    return unique


def bone_chain(armature, end_bone_name, chain_count):
    """从末端骨骼往上取 chain_count 根（返回值按根 → 末端排）。"""
    names = []
    current = armature.data.bones.get(end_bone_name)
    for _ in range(max(1, int(chain_count))):
        if current is None:
            break
        names.append(current.name)
        current = current.parent
    names.reverse()
    return names


def bone_point(armature, bone_name, use_tail):
    bone = armature.data.bones.get(bone_name)
    if bone is None:
        return None
    return bone.tail_local if use_tail else bone.head_local


def child_at_tail(armature, bone_name):
    """末端骨骼的尾端如果有子骨（子骨头 = 父骨尾），返回子骨名——插件映射只能落到骨头。"""
    bone = armature.data.bones.get(bone_name)
    if bone is None:
        return None
    for child in bone.children:
        if (child.head_local - bone.tail_local).length <= 1e-5:
            return child.name
    return None


def collect(armature, options):
    pose = armature.pose
    controls = control_objects(armature)
    control_names = {obj.name for obj in controls}

    ik_chains = []
    copy_rotations = []
    copy_transforms = []
    drives = []
    limits = []
    mapping = {}
    control_driver_notes = {}

    for pose_bone in pose.bones:
        for constraint in pose_bone.constraints:
            payload = constraint_payload(constraint)

            if constraint.type == "IK" and payload["target_object"] in control_names:
                chain = bone_chain(armature, pose_bone.name, payload["chain_count"])
                effector = payload["target_object"]
                end_bone = pose_bone.name
                if payload["use_tail"]:
                    child = child_at_tail(armature, end_bone)
                    anchor_bone = child or end_bone
                    anchor = "head" if child else "tail"
                else:
                    anchor_bone = end_bone
                    anchor = "head"
                ik_chains.append({
                    "constraint": payload["name"],
                    "end_bone": end_bone,
                    "chain": chain,
                    "chain_length": len(chain),
                    "effector_control": effector,
                    "pole_control": payload["pole_object"],
                    "pole_angle_deg": payload["pole_angle_deg"],
                    "use_tail": payload["use_tail"],
                    "use_stretch": payload["use_stretch"],
                    "owner_space": payload["owner_space"],
                    "mapping_bone": anchor_bone,
                    "mapping_anchor": anchor,
                })
                mapping.setdefault(effector, {"control": effector, "bone": anchor_bone,
                                              "anchor": anchor, "source": payload["name"]})

            elif constraint.type == "COPY_ROTATION":
                payload["owner_bone"] = pose_bone.name
                copy_rotations.append(payload)
                if payload["target_object"] in control_names and payload["axes"] == "XYZ" \
                        and payload["owner_space"] == "WORLD" and payload["target_space"] == "WORLD":
                    mapping.setdefault(payload["target_object"], {
                        "control": payload["target_object"], "bone": pose_bone.name,
                        "anchor": "head", "source": payload["name"]})

            elif constraint.type == "COPY_TRANSFORMS":
                payload["owner_bone"] = pose_bone.name
                copy_transforms.append(payload)

            elif constraint.type == "TRANSFORM" and payload["name"].startswith("MD_Drive"):
                payload["owner_bone"] = pose_bone.name
                drives.append(payload)

            elif constraint.type == "LIMIT_ROTATION":
                limits.append({"owner_bone": pose_bone.name, **payload})

    # 控件自己的位置（Blender 世界 + Unreal 世界），给对照用
    control_payload = []
    for obj in controls:
        world = obj.matrix_world
        control_payload.append({
            "name": obj.name,
            "object": obj.name,
            "parent": obj.parent.name if obj.parent else None,
            "location": [round(float(value), 6) for value in world.translation],
            "location_unreal": to_unreal_location(world.translation),
            "quaternion": [round(float(value), 6) for value in world.to_quaternion()],
            "quaternion_unreal": to_unreal_quaternion(world.to_quaternion()),
            "drives_bone": mapping.get(obj.name, {}).get("bone"),
        })

    # 头部链（上半身 IK + 头骨复制旋转）
    head_chain = None
    upper_ik = next((item for item in ik_chains if item["end_bone"] == "首"
                     or item["constraint"].startswith("MD_IK_upper")), None)
    head_rotate = next((item for item in copy_rotations
                        if item["owner_bone"] == "頭"
                        and item["target_object"] in control_names), None)
    if upper_ik or head_rotate:
        head_chain = {
            "neck_bone": "首",
            "head_bone": "頭",
            "ik_constraint": upper_ik["constraint"] if upper_ik else None,
            "ik_chain": upper_ik["chain"] if upper_ik else None,
            "head_control": upper_ik["effector_control"] if upper_ik else (
                head_rotate["target_object"] if head_rotate else None),
            "look_at_control": upper_ik["pole_control"] if upper_ik else None,
            "head_rotate_constraint": head_rotate["name"] if head_rotate else None,
        }

    # 统计
    counts = {}
    for pose_bone in pose.bones:
        for constraint in pose_bone.constraints:
            counts[constraint.type] = counts.get(constraint.type, 0) + 1

    performer = find_performer(armature)
    return {
        "schema": SCHEMA,
        "source_blend": bpy.data.filepath,
        "armature": {
            "object": armature.name,
            "data": armature.data.name,
            "bone_count": len(armature.data.bones),
            "unit_scale_length": float(bpy.context.scene.unit_settings.scale_length),
            "pose_position": armature.data.pose_position,
            "frame": int(bpy.context.scene.frame_current),
        },
        "performer": performer,
        "coordinate_system": {
            "blender": "Z 向上，右手系，1 单位 = unit_scale_length 米",
            "unreal": "Z 向上，左手系；位置 (x, -y, z)，旋转 (w, x, -y, z)",
        },
        "constraint_counts": counts,
        "ik_chains": ik_chains,
        "copy_rotations": copy_rotations,
        "copy_transforms": copy_transforms,
        "drives": drives,
        "limits": limits,
        "head_chain": head_chain,
        "bone_control_mapping": sorted(mapping.values(), key=lambda item: item["control"]),
        "controls": sorted(control_payload, key=lambda item: item["name"]),
        "notes": build_notes(ik_chains, copy_rotations, mapping, controls),
    }


def build_notes(ik_chains, copy_rotations, mapping, controls):
    notes = []
    mapped_controls = {item["control"] for item in mapping.values()}
    unmapped = sorted(obj.name for obj in controls if obj.name not in mapped_controls)
    notes.append("未参与 B/C mapping 的控件（由插件自己摆位或由别的控件驱动）：" + ", ".join(unmapped))
    world_rotations = [item for item in copy_rotations
                       if item.get("owner_space") == "WORLD" and item.get("target_space") == "WORLD"]
    notes.append("整世界旋转的控件（不是分轴权重）：" +
                 ", ".join(f"{item['owner_bone']}←{item['target_object']}" for item in world_rotations))
    twist = [item for item in copy_rotations if item["name"].startswith("MD_Twist")]
    notes.append(f"分轴复制旋转 {len(twist)} 条，每条都要在 Unreal 里对应一个 Copy Rotation Offset 节点")
    return notes


def main():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    options = {}
    positional = []
    index = 0
    while index < len(args):
        token = args[index]
        if token == "--out":
            options["out"] = args[index + 1]
            index += 2
            continue
        if token == "--armature":
            options["armature"] = args[index + 1]
            index += 2
            continue
        positional.append(token)
        index += 1

    blend_path = positional[0] if positional else bpy.data.filepath
    if blend_path and not bpy.data.filepath:
        bpy.ops.wm.open_mainfile(filepath=blend_path, load_ui=False, use_scripts=False)

    armature = find_armature(options)
    spec = collect(armature, options)

    out_path = options.get("out")
    if out_path:
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(spec, handle, ensure_ascii=False, indent=2)
        print(f"写好了 rig.json：{out_path}")
    print("RIGSPEC " + json.dumps({key: len(spec[key]) for key in
                                   ("ik_chains", "copy_rotations", "copy_transforms",
                                    "drives", "bone_control_mapping", "controls")},
                                  ensure_ascii=False))


if __name__ == "__main__":
    main()
