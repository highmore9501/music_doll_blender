"""Diff two pose dumps (Blender vs Unreal) and report where the reconstruction differs (step 3).

Usage:
  python compare_pose.py blender_pose.json unreal_pose.json [report.txt]

The report answers four questions in one pass: how far off is the typical bone, which bone families
are off as a whole, which controls were placed differently (inputs, not results), and whether the
whole thing is a "few helper bones" problem or a real assembly problem.

Comparing joints and joint-to-child directions rather than bone orientations is deliberate: Blender
bones run along Y, Unreal re-axes them on import, so orientation diffs are noise that drowns the signal.
"""

import json
import math
import sys

MAX_LISTED = 25
FAMILY_GROUPS = (
    ("风箱链", ("bellow",)),
    ("绑带", ("belt",)),
    ("袖子", ("袖",)),
    ("扭转骨", ("捩",)),
    ("手指", ("指",)),
)


def load(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return data.get("result", data)


def family_of(name):
    for family, tokens in FAMILY_GROUPS:
        if any(token in name for token in tokens):
            return family
    if name.startswith(("MCH_", "_shadow_", "_dummy_")) or "ひじ補助" in name:
        return "MMD 辅助骨"
    if any(token in name for token in ("手首", "ひじ", "腕", "肩", "足首", "ひざ")):
        return "四肢"
    return "其他"


def main():
    blender = load(sys.argv[1])
    unreal = load(sys.argv[2])
    out_path = sys.argv[3] if len(sys.argv) > 3 else None

    lines = []

    def emit(text=""):
        lines.append(text)

    blender_bones = blender.get("bones") or {}
    unreal_bones = unreal.get("bones") or {}
    shared = sorted(set(blender_bones) & set(unreal_bones))
    only_blender = sorted(set(blender_bones) - set(unreal_bones))
    only_unreal = sorted(set(unreal_bones) - set(blender_bones))

    emit("bones: blender %d / unreal %d / shared %d" % (len(blender_bones), len(unreal_bones), len(shared)))
    if only_blender:
        emit("only in blender: " + ", ".join(only_blender[:12]))
    if only_unreal:
        emit("only in unreal: " + ", ".join(only_unreal[:12]))

    rows = []
    for name in shared:
        first = blender_bones[name]["head"]
        second = unreal_bones[name]
        rows.append((math.sqrt(sum((first[index] - second[index]) ** 2 for index in range(3))), name, first, second))
    rows.sort(reverse=True)
    if not rows:
        emit("no shared bones, nothing to compare")
    else:
        emit("")
        emit("position error: max %.3f cm  mean %.3f cm  median %.3f cm" % (
            rows[0][0], sum(row[0] for row in rows) / len(rows), rows[len(rows) // 2][0]))
        emit("")
        emit("worst %d bones:" % MAX_LISTED)
        for delta, name, first, second in rows[:MAX_LISTED]:
            emit("  %-20s %7.2f  blender=(%s) unreal=(%s)" % (
                name, delta, ", ".join("%.1f" % value for value in first),
                ", ".join("%.1f" % value for value in second)))

        families = {}
        for delta, name, _, _ in rows:
            if delta <= 0.5:
                continue
            families.setdefault(family_of(name), []).append((delta, name))
        emit("")
        emit("by family (only bones over 0.5 cm):")
        for family, items in sorted(families.items(), key=lambda pair: -max(item[0] for item in pair[1])):
            emit("  %-10s %3d bones  worst %6.2f  %s" % (
                family, len(items), items[0][0],
                ", ".join("%s %.2f" % (name, delta) for delta, name in items[:6])))

    directions = []
    for name in shared:
        for child_name, first in (blender_bones[name].get("children") or {}).items():
            second = (unreal.get("directions") or {}).get(name, {}).get(child_name)
            if second is None:
                continue
            dot = max(-1.0, min(1.0, sum(first[index] * second[index] for index in range(3))))
            directions.append((math.degrees(math.acos(dot)), name, child_name))
    if directions:
        directions.sort(reverse=True)
        emit("")
        emit("direction error: max %.1f deg  mean %.2f deg" % (
            directions[0][0], sum(row[0] for row in directions) / len(directions)))
        for angle, name, child_name in directions[:10]:
            emit("  %-20s -> %-20s %6.1f deg" % (name, child_name, angle))

    # inputs: a big control offset means the rig was fed different numbers, not solved differently
    blender_controls = blender.get("controls") or {}
    unreal_controls = unreal.get("controls_global") or {}
    control_rows = []
    for name, info in blender_controls.items():
        position = unreal_controls.get(name)
        if position is None:
            continue
        delta = math.sqrt(sum((info["location"][index] - position[index]) ** 2 for index in range(3)))
        control_rows.append((delta, name))
    if control_rows:
        control_rows.sort(reverse=True)
        within = sum(1 for row in control_rows if row[0] <= 0.5)
        emit("")
        emit("controls within 0.5 cm: %d / %d" % (within, len(control_rows)))
        for delta, name in control_rows[:8]:
            if delta <= 0.5:
                break
            emit("  control %-18s %7.2f cm" % (name, delta))

    text = "\n".join(lines)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("WROTE " + out_path)
    else:
        print(text)


main()
