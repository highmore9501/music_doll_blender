"""Apply a saved baseline pose in Blender and dump the resulting bone geometry (pose reconciliation, step 1).

This is the Blender half of "same control data in both programs, compare the bones": it writes the
local transforms stored in the performer data onto the controls, then exports every bone joint and
every control transform in Unreal coordinates, so the Unreal half can apply the very same numbers.

Poses are read from a property on the armature object (default ``bellows_pulse_state_data`` for the
accordion; the layout is ``{"pivots": {"closed"|"open": {control: {location, rotation}}},
"reference_hand": {"left"|"right": {"low"|"high": {control: {...}}}}}``).
Performers without such data still work: just dump the file's current state.

Run:
  blender -b <file.blend> --factory-startup -P dump_pose_blender.py -- \
      --pose closed --hands low --side both --out blender_pose.json
"""

import bpy
import json
import sys

# ---------------------------------------------------------------- CONFIG
CONTROL_SUFFIX = "_mitiya"          # controls are named "<short name><suffix>"
EXCLUDE = ("BP_mitiya", "left_bone_root_mitiya", "right_bone_root_mitiya")
STATE_PROPERTY = "bellows_pulse_state_data"
# ---------------------------------------------------------------- CONFIG

argv = sys.argv
argv = argv[argv.index("--") + 1:] if "--" in argv else []


def argument(name, default=None):
    if name in argv:
        return argv[argv.index(name) + 1]
    return default


out_path = argument("--out", "blender_pose.json")
pivot_pose = argument("--pose", "none")     # closed / open / none
hand_pose = argument("--hands", "none")     # low / high / none
hand_side = argument("--side", "both")      # left / right / both
extra_json = argument("--extra")            # optional {control: {location, rotation}}

armature = next(obj for obj in bpy.data.objects if obj.type == "ARMATURE")


def to_unreal_position(position):
    return [float(position[0]), -float(position[1]), float(position[2])]


def to_unreal_quaternion(quaternion):
    """Blender (w, x, y, z) -> Unreal component order (x, y, z, w), with the Y mirror applied."""
    return [-float(quaternion[1]), float(quaternion[2]), -float(quaternion[3]), float(quaternion[0])]


def strip_suffix(name):
    if name and name.endswith(CONTROL_SUFFIX):
        return name[: -len(CONTROL_SUFFIX)]
    return name


def find_control(short_name):
    for suffix in (CONTROL_SUFFIX, ""):
        obj = bpy.data.objects.get(short_name + suffix)
        if obj is not None and obj.type == "EMPTY":
            return obj
    return None


def apply_entry(short_name, entry):
    obj = find_control(short_name)
    if obj is None:
        return None
    if "location" in entry:
        obj.location = entry["location"]
    if "rotation" in entry:
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = entry["rotation"]
    return obj


state = {}
raw_state = armature.get(STATE_PROPERTY)
if raw_state:
    state = json.loads(raw_state)

applied = []
if pivot_pose not in (None, "none"):
    for control_name, entry in (state.get("pivots", {}).get(pivot_pose) or {}).items():
        if apply_entry(control_name, entry):
            applied.append(control_name)

if hand_pose not in (None, "none"):
    sides = ["left", "right"] if hand_side in (None, "both") else [hand_side]
    for side in sides:
        hand_data = (state.get("reference_hand", {}).get(side, {}) or {}).get(hand_pose) or {}
        for control_name, entry in hand_data.items():
            if apply_entry(control_name, entry):
                applied.append(control_name)

if extra_json:
    with open(extra_json, encoding="utf-8") as handle:
        for control_name, entry in json.load(handle).items():
            if apply_entry(control_name, entry):
                applied.append(control_name)

bpy.context.view_layer.update()

# bone joints plus the direction from each joint to each of its children
bones = {}
for pose_bone in armature.pose.bones:
    head = armature.matrix_world @ pose_bone.head
    children = {}
    for child in pose_bone.bone.children:
        child_head = armature.matrix_world @ armature.pose.bones[child.name].head
        delta = child_head - head
        if delta.length > 1e-6:
            children[child.name] = to_unreal_position(delta.normalized())
    bones[pose_bone.name] = {"head": to_unreal_position(head), "children": children}

# every control, in both local and world form; the Unreal side applies the local ones
controls = {}
for obj in bpy.data.objects:
    if obj.type != "EMPTY" or not obj.name.endswith(CONTROL_SUFFIX) or obj.name in EXCLUDE:
        continue
    controls[strip_suffix(obj.name)] = {
        "location": to_unreal_position(obj.matrix_world.translation),
        "rotation": to_unreal_quaternion(obj.matrix_world.to_quaternion()),
        "local_location": to_unreal_position(obj.matrix_local.translation),
        "local_rotation": to_unreal_quaternion(obj.matrix_local.to_quaternion()),
        "parent": strip_suffix(obj.parent.name) if obj.parent else None,
    }

report = {
    "file": bpy.data.filepath,
    "pose": {"pivots": pivot_pose, "hands": hand_pose, "side": hand_side,
             "applied": sorted(set(applied))},
    "bones": bones,
    "controls": controls,
}

# The Unreal half gets every control, not just the ones this pose touched: applying the full set
# makes the comparison independent of whatever control defaults happen to sit in the rig asset.
report["ue_pose"] = {
    name: {"local_location": info["local_location"], "local_rotation": info["local_rotation"]}
    for name, info in controls.items()
}

with open(out_path, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False)
print("WROTE %s bones=%d controls=%d applied=%d" % (out_path, len(bones), len(controls), len(applied)))
