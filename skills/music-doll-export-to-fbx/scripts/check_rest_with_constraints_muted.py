# -*- coding: utf-8 -*-
"""检查：先禁用全部约束、更新视图层，再切 REST 后，原始骨架的姿势缓存是否真的等于 rest。

用法（不保存文件）：

    blender -b "<模型.blend>" -P check_rest_with_constraints_muted.py -- [--armature 骨架名]

场景里只有一套骨架时可以不写 --armature。输出里的
deviations_after_mute_then_rest 应为 0；不为 0 就说明这个流程还不能让导出器读到干净的 rest。
"""
import sys

import bpy


def parse_armature_name():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    armature_name = None
    index = 0
    while index < len(argv):
        if argv[index] == "--armature" and index + 1 < len(argv):
            armature_name = argv[index + 1]
            index += 2
        else:
            index += 1
    return armature_name


def find_armature(scene, armature_name):
    armatures = [obj for obj in scene.objects if obj.type == "ARMATURE"]
    if armature_name:
        for armature in armatures:
            if armature.name == armature_name:
                return armature
        raise SystemExit("找不到骨架 %s；场景里有：%s" % (
            armature_name, "、".join(obj.name for obj in armatures) or "无"))
    if len(armatures) == 1:
        return armatures[0]
    raise SystemExit("场景里有 %d 套骨架，请用 --armature 指定：%s" % (
        len(armatures), "、".join(obj.name for obj in armatures) or "无"))


def collect_constraints(scene):
    constraints = []
    for scene_obj in scene.objects:
        constraints.extend(scene_obj.constraints)
        if scene_obj.type == "ARMATURE":
            for pose_bone in scene_obj.pose.bones:
                constraints.extend(pose_bone.constraints)
    return constraints


def mute_all_constraints(scene):
    records = []
    for scene_obj in scene.objects:
        for constraint in scene_obj.constraints:
            records.append((constraint, bool(constraint.mute)))
            constraint.mute = True
        if scene_obj.type == "ARMATURE":
            for pose_bone in scene_obj.pose.bones:
                for constraint in pose_bone.constraints:
                    records.append((constraint, bool(constraint.mute)))
                    constraint.mute = True
    return records


def restore_constraint_mutes(records):
    for constraint, original_mute in reversed(records):
        constraint.mute = original_mute


def pose_deviations(armature):
    """原始骨架对象的姿势骨矩阵与 rest 矩阵的最大绝对差（超过阈值才列出）。"""
    deviations = {}
    for pose_bone in armature.pose.bones:
        matrix = pose_bone.matrix.copy()
        rest = armature.data.bones[pose_bone.name].matrix_local
        deviation = max(abs(matrix[row][col] - rest[row][col]) for row in range(4) for col in range(4))
        if deviation > 1e-4:
            deviations[pose_bone.name] = round(float(deviation), 6)
    return deviations


scene = bpy.context.scene
armature = find_armature(scene, parse_armature_name())
bpy.context.view_layer.update()
constraints_before = collect_constraints(scene)
muted_before = sum(1 for constraint in constraints_before if constraint.mute)
original_pose_position = armature.data.pose_position

records = mute_all_constraints(scene)
deviations_after = {}
try:
    # 关键顺序：在 POSE 下先更新一次，再切 REST。直接 mute 完就切 REST 可能仍留着旧缓存。
    bpy.context.view_layer.update()
    armature.data.pose_position = "REST"
    bpy.context.view_layer.update()
    deviations_after = pose_deviations(armature)
finally:
    armature.data.pose_position = original_pose_position
    restore_constraint_mutes(records)
    bpy.context.view_layer.update()

muted_after = sum(1 for constraint in collect_constraints(scene) if constraint.mute)
restored_ok = muted_after == muted_before and armature.data.pose_position == original_pose_position
print("RESTCHECK " + (
    "armature=%s constraints=%d originally_muted=%d deviations_after_mute_then_rest=%d restored=%s pose_position=%s"
    % (armature.name, len(constraints_before), muted_before, len(deviations_after),
       "yes" if restored_ok else "NO", armature.data.pose_position)))
for bone_name, deviation in sorted(deviations_after.items(), key=lambda item: -item[1])[:20]:
    print("  ! %s: %.6f" % (bone_name, deviation))
raise SystemExit(0 if not deviations_after and restored_ok else 1)
