"""盘点当前 .blend 里可处理推拉弦 shape key 的网格。

用法（只读，不保存文件）：
    blender -b "吉他.blend" --python audit_guitar_shapekeys.py -- [--json 输出.json]

输出字段：
- objects: 带 s{弦号}fret{品号}up/down 弦振动键的网格。
- strings: 每根弦具备的品数、上下振动键是否齐全、已有 bend 键。
- ready_for_bend: 0~20 品 up/down 振动键是否齐全；这是生成推拉弦键的前提。
"""
import json
import re
import sys

import bpy

VIBRATION_PATTERN = re.compile(r"^s(\d+)fret(\d+)(up|down)$")
BEND_PATTERN = re.compile(r"^s(\d+)fret(\d+)bend$")
EXPECTED_FRETS = set(range(21))


def action_information(shape_keys):
    animation_data = shape_keys.animation_data
    if animation_data is None or animation_data.action is None:
        return {"name": None, "fcurve_count": 0}
    action = animation_data.action
    curves = []
    try:
        curves = list(action.fcurves)
    except Exception:
        for layer in action.layers:
            for strip in layer.strips:
                for channelbag in strip.channelbags:
                    curves.extend(channelbag.fcurves)
    return {"name": action.name, "fcurve_count": len(curves)}


def inspect_object(obj):
    shape_keys = obj.data.shape_keys
    strings = {}
    for block in shape_keys.key_blocks:
        vibration_match = VIBRATION_PATTERN.match(block.name)
        if vibration_match is not None:
            string_index = int(vibration_match.group(1))
            fret = int(vibration_match.group(2))
            suffix = vibration_match.group(3)
            entry = strings.setdefault(string_index, {
                "up": set(), "down": set(), "bend": set(), "nonzero_bend": []})
            entry[suffix].add(fret)
            continue
        bend_match = BEND_PATTERN.match(block.name)
        if bend_match is not None:
            string_index = int(bend_match.group(1))
            fret = int(bend_match.group(2))
            entry = strings.setdefault(string_index, {
                "up": set(), "down": set(), "bend": set(), "nonzero_bend": []})
            entry["bend"].add(fret)
            if abs(block.value) > 1e-8:
                entry["nonzero_bend"].append({"name": block.name, "value": block.value})

    string_reports = []
    ready_for_bend = True
    for string_index in sorted(strings):
        entry = strings[string_index]
        missing = sorted((EXPECTED_FRETS - entry["up"]) | (EXPECTED_FRETS - entry["down"]))
        if missing:
            ready_for_bend = False
        string_reports.append({
            "string_index": string_index,
            "vibration_fret_count": len(entry["up"] | entry["down"]),
            "missing_vibration_frets": missing,
            "missing_up_frets": sorted(EXPECTED_FRETS - entry["up"]),
            "missing_down_frets": sorted(EXPECTED_FRETS - entry["down"]),
            "existing_bend_count": len(entry["bend"]),
            "missing_bend_frets": sorted(EXPECTED_FRETS - entry["bend"]),
            "nonzero_bend_values": entry["nonzero_bend"],
        })

    return {
        "object_name": obj.name,
        "mesh_name": obj.data.name,
        "vertex_count": len(obj.data.vertices),
        "shape_key_count": len(shape_keys.key_blocks),
        "shape_key_action": action_information(shape_keys),
        "shape_keys_relative": shape_keys.use_relative,
        "has_full_bend_set": all(
            len(entry["bend"]) == len(EXPECTED_FRETS) for entry in strings.values()
        ) if strings else False,
        "ready_for_bend": ready_for_bend,
        "strings": string_reports,
    }


def main():
    scene = bpy.context.scene
    report = {
        "file": bpy.data.filepath,
        "scene_frame": scene.frame_current,
        "fret_dance_animation_file": scene.get("fret_dance_animation_file"),
        "objects": [],
    }
    for obj in sorted(bpy.data.objects, key=lambda entry: entry.name):
        if obj.type != "MESH" or obj.data.shape_keys is None:
            continue
        info = inspect_object(obj)
        if info["strings"]:
            report["objects"].append(info)

    arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--json" in arguments:
        output_path = arguments[arguments.index("--json") + 1]
        with open(output_path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
        print("AUDIT_JSON", output_path)
    print("AUDIT_RESULT", json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
