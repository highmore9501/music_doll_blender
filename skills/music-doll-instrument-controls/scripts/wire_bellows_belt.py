# wire_bellows_belt.py
"""把 BellowsPulse 手风琴的左手背带曲线 Hook 到手背控件。

背带跟手靠的是曲线上的 Hook：曲线的 Spline IK 牵着背带骨链，Hook 再把曲线靠近
手背的那一段绑到 `hand_back_<后缀>`（挂左掌 `H_L_<后缀>` 下的空物体）。这个脚本在
无头 Blender 里完成绑定，不依赖插件是否启用。

两条来自 Blender 的事实决定了做法：

- `HookModifier.vertex_indices` 是只读的，只能由 Hook 算子写入；
- Hook 算子在**编辑模式**下才通过 poll，物体模式一律 `context is incorrect`。

所以脚本进编辑模式、全选曲线控制点再调用 `hook_add_selob`。逐点选择在脚本里不生效
（RNA 的选中标志不算数），因此算子会绑定整条曲线；脚本用 `SMOOTH` 衰减 + 限定
`falloff_radius` 把跟随限制在手背附近那一段，曲线远端（背带根部）基本不动。

用法（PowerShell，Windows）：

    & $blender -b --factory-startup `
      -P "<skill>\\scripts\\wire_bellows_belt.py" -- `
      --file "<工作目录>\\<角色名>_控件.blend" --performer mitiya `
      --hand-back-offset "0,0,-4.35" `
      --out "<工作目录>\\<角色名>_控件_背带.blend" `
      --report belt_report.json --verify

`--hand-back-offset` 是 `hand_back` 在手掌本地空间的位置（米制文件用 0,0,-0.0435）。
不给就保持它在文件里原有的位置。
"""

import argparse
import json
import os
import sys

import bpy


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    parser = argparse.ArgumentParser(description="手风琴左手背带 Hook")
    parser.add_argument("--file", required=True, help="输入的 .blend")
    parser.add_argument("--out", default="", help="输出 .blend（默认 <原名>_背带.blend）")
    parser.add_argument("--performer", required=True, help="演奏者后缀，如 mitiya")
    parser.add_argument("--curve", default="", help="显式指定背带曲线对象名")
    parser.add_argument("--hand-back", default="", help="显式指定 hand_back 对象名")
    parser.add_argument("--hand-back-offset", default="",
                        help="hand_back 在手掌本地空间的偏移，如 0,0,-4.35；不给则不动")
    parser.add_argument("--radius-ratio", type=float, default=0.5,
                        help="衰减半径 = 到相邻控制点距离 × 该系数（默认 0.5）")
    parser.add_argument("--report", default="", help="结果写成的 JSON 路径")
    parser.add_argument("--verify", action="store_true",
                        help="绑好后拖一下手掌，量化背带位移")
    return parser.parse_args(argv)


def object_name(short, suffix):
    return f"{short}_{suffix}" if suffix else short


def find_curve(suffix, explicit):
    if explicit:
        curve_obj = bpy.data.objects.get(explicit)
        if curve_obj is None or curve_obj.type != 'CURVE':
            raise ValueError(f"指定的曲线不存在或不是曲线：{explicit}")
        return curve_obj

    for short in ("left_curve", "left_belt_curve"):
        curve_obj = bpy.data.objects.get(object_name(short, suffix))
        if curve_obj is not None and curve_obj.type == 'CURVE':
            return curve_obj

    for armature in bpy.data.objects:
        if armature.type != 'ARMATURE':
            continue
        for pose_bone in armature.pose.bones:
            name = pose_bone.name.lower()
            if "belt" not in name or "left" not in name:
                continue
            for constraint in pose_bone.constraints:
                if constraint.type == 'SPLINE_IK' and constraint.target is not None \
                        and constraint.target.type == 'CURVE':
                    return constraint.target
    return None


def nearest_point(curve_obj, world_point):
    """曲线控制点里离给定世界坐标最近的那个（返回该点与它的本地坐标）。"""
    best_point = None
    best_distance = None
    all_points = []
    for spline in curve_obj.data.splines:
        if spline.type != 'BEZIER':
            continue
        for point in spline.bezier_points:
            point_world = curve_obj.matrix_world @ point.co
            distance = (point_world - world_point).length
            all_points.append(point)
            if best_distance is None or distance < best_distance:
                best_distance = distance
                best_point = point
    return best_point, all_points, best_distance


def falloff_radius(best_point, all_points, ratio):
    distances = [(point.co - best_point.co).length
                 for point in all_points if point is not best_point]
    if not distances:
        return 0.0
    return min(distances) * ratio


def remove_existing_hooks(curve_obj):
    removed = 0
    for modifier in [m for m in curve_obj.modifiers if m.type == 'HOOK']:
        curve_obj.modifiers.remove(modifier)
        removed += 1
    return removed


def bind_hook(curve_obj, hand_back_obj):
    """编辑模式全选控制点 → Hook 到 hand_back（算子只在编辑模式通过 poll）。"""
    for view_object in bpy.context.view_layer.objects:
        view_object.select_set(False)
    curve_obj.select_set(True)
    hand_back_obj.select_set(True)
    bpy.context.view_layer.objects.active = curve_obj

    bpy.ops.object.mode_set(mode='EDIT')
    try:
        bpy.ops.curve.select_all(action='SELECT')
        if not bpy.ops.object.hook_add_selob.poll():
            raise RuntimeError("Hook 算子 poll 未通过（曲线不可编辑？）")
        bpy.ops.object.hook_add_selob(use_bone=False)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')

    new_hook = next((m for m in curve_obj.modifiers if m.type == 'HOOK'), None)
    if new_hook is None:
        raise RuntimeError("Hook 修改器没有建出来")
    return new_hook


def belt_vertices(belt_obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = belt_obj.evaluated_get(depsgraph)
    mesh = eval_obj.to_mesh()
    coords = [eval_obj.matrix_world @ vertex.co for vertex in mesh.vertices]
    eval_obj.to_mesh_clear()
    return coords


def measure_follow(hand_obj, belt_obj, delta=5.0):
    """拖手掌（hand_back 是它的子级），量背带顶点的最大位移与根部残余位移。"""
    if hand_obj is None or belt_obj is None:
        return None
    base = belt_vertices(belt_obj)
    bottom_ids = sorted(range(len(base)), key=lambda index: base[index].z)[:10]

    hand_obj.location.z += delta
    bpy.context.view_layer.update()
    moved = belt_vertices(belt_obj)
    hand_obj.location.z -= delta
    bpy.context.view_layer.update()

    deltas = [(moved[i] - base[i]).length for i in range(len(base))]
    bottom = [deltas[i] for i in bottom_ids]
    return {
        "max_m": round(max(deltas), 4),
        "moved_vertices": sum(1 for value in deltas if value > 0.3),
        "root_max_m": round(max(bottom), 4),
        "vertices": len(base),
    }


def main():
    args = parse_args()
    suffix = args.performer.strip()
    bpy.ops.wm.open_mainfile(filepath=args.file)

    curve_obj = find_curve(suffix, args.curve)
    if curve_obj is None:
        raise SystemExit("找不到左手背带曲线：用 --curve 指定")

    hand_back_obj = bpy.data.objects.get(args.hand_back or object_name("hand_back", suffix))
    if hand_back_obj is None:
        raise SystemExit("找不到 hand_back 控件：先跑一次「设置所有对象」")
    hand_obj = bpy.data.objects.get(object_name("H_L", suffix))
    if hand_obj is not None and hand_back_obj.parent != hand_obj:
        raise SystemExit(
            f"{hand_back_obj.name} 的父级不是 {hand_obj.name}，先修正层级再绑 Hook")

    if args.hand_back_offset:
        offset = [float(value) for value in args.hand_back_offset.split(",")]
        if len(offset) != 3:
            raise SystemExit("--hand-back-offset 要三个数：x,y,z")
        hand_back_obj.location = offset
        bpy.context.view_layer.update()

    removed = remove_existing_hooks(curve_obj)
    hook_modifier = bind_hook(curve_obj, hand_back_obj)

    hook_modifier.name = "Hook-Empty"
    hook_modifier.falloff_type = 'SMOOTH'
    hook_modifier.strength = 1.0
    hook_modifier.vertex_group = ""

    best_point, all_points, distance = nearest_point(
        curve_obj, hand_back_obj.matrix_world.translation)
    radius = falloff_radius(best_point, all_points, args.radius_ratio)
    hook_modifier.center = tuple(best_point.co)
    hook_modifier.falloff_radius = radius

    report = {
        "file": os.path.abspath(args.file),
        "performer": suffix,
        "curve": curve_obj.name,
        "hand_back": hand_back_obj.name,
        "hand_back_parent": hand_back_obj.parent.name if hand_back_obj.parent else None,
        "hand_back_world": [round(value, 4) for value in
                            hand_back_obj.matrix_world.translation],
        "removed_hooks": removed,
        "bind_indices": [hook_modifier.vertex_indices[i]
                         for i in range(len(hook_modifier.vertex_indices))],
        "center": [round(value, 4) for value in hook_modifier.center],
        "falloff_radius": round(radius, 4),
        "falloff": hook_modifier.falloff_type,
        "strength": hook_modifier.strength,
        "nearest_point_distance_m": round(distance, 4),
    }

    if args.verify:
        belt_obj = bpy.data.objects.get(object_name("left_belt", suffix))
        report["follow"] = measure_follow(hand_obj, belt_obj)

    out_path = args.out or os.path.join(
        os.path.dirname(os.path.abspath(args.file)),
        os.path.splitext(os.path.basename(args.file))[0] + "_背带.blend")
    if os.path.abspath(out_path) == os.path.abspath(args.file):
        raise SystemExit("--out 不能等于输入文件（先另存一份）")
    bpy.ops.wm.save_as_mainfile(filepath=out_path)
    report["out"] = out_path

    if args.report:
        with open(args.report, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)

    print("BELT_HOOK " + json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
