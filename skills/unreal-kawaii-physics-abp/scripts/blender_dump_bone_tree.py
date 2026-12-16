"""Dump a Blender armature's bone tree to JSON for hair/cloth chain-root analysis.

Run headless:
    blender -b "H:\\...\\<name>_rig.blend" --python blender_dump_bone_tree.py -- "H:\\...\\bone_tree.json"

Optional third argument selects a specific armature object.  If no armature name is given
the first ARMATURE object is used.  The output is UTF-8 JSON:
    {armature, bone_count, bones:[{name, parent, children, head, tail, depth, descendant_count}]}
Blender bone names must later be converted for Unreal: every "." becomes "_".
"""
import json
import sys

import bpy

arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
output_path = arguments[0] if arguments else r"H:\music_doll_blender\temp\bone_tree.json"
requested_armature = arguments[1] if len(arguments) > 1 else None

armature = None
for candidate in bpy.data.objects:
    if candidate.type == "ARMATURE" and (requested_armature is None or candidate.name == requested_armature):
        armature = candidate
        break

info = {
    "armature": armature.name if armature else None,
    "bone_count": len(armature.data.bones) if armature else 0,
    "bones": [],
}

if armature:
    by_name = {bone.name: bone for bone in armature.data.bones}
    descendants_cache = {}

    def count_descendants(bone_item):
        if bone_item.name not in descendants_cache:
            descendants_cache[bone_item.name] = sum(
                1 + count_descendants(child) for child in bone_item.children
            )
        return descendants_cache[bone_item.name]

    def bone_depth(bone_item):
        depth_value = 0
        current = bone_item.parent
        while current is not None:
            depth_value += 1
            current = current.parent
        return depth_value

    for bone in armature.data.bones:
        info["bones"].append({
            "name": bone.name,
            "parent": bone.parent.name if bone.parent else None,
            "children": [child.name for child in bone.children],
            "head": [round(value, 4) for value in bone.head_local],
            "tail": [round(value, 4) for value in bone.tail_local],
            "depth": bone_depth(bone),
            "descendant_count": count_descendants(bone),
            "use_deform": bool(getattr(bone, "use_deform", True)),
        })
    print("BONE_TREE %d %s -> %s" % (info["bone_count"], armature.name, output_path))
else:
    print("BONE_TREE no armature found; wrote empty tree to " + output_path)

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump(info, handle, ensure_ascii=False, indent=1)
