import bpy
import json
import math
import os
import sys
from mathutils import Quaternion, Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
CANDIDATE_PATH = argv[0]
BASELINE_PATH = argv[1]
LOG_PATH = argv[2]
BLEND_PATH = bpy.data.filepath

CONTROLLERS = ["H_L", "HP_L", "T_L", "I_L", "M_L", "R_L", "P_L"]
TARGET_KEYS = [
    ("P1", "NORMAL"), ("P1", "INNER"), ("P1", "BARRE"),
    ("P2", "NORMAL"), ("P2", "OUTER"), ("P2", "BARRE"),
    ("P3", "NORMAL"), ("P3", "INNER"), ("P3", "BARRE"),
    ("P4", "NORMAL"),
]
STATE_VALUES = {
    "NORMAL": "Normal",
    "OUTER": "Outer",
    "INNER": "Inner",
    "BARRE": "Barre",
}

scene = bpy.context.scene
armature = bpy.data.objects["Jeht_Jeht"]
raw_before = armature["fret_dance_controller_data"]
data_before = json.loads(raw_before)
candidate_data = json.load(open(CANDIDATE_PATH, encoding="utf-8"))


def controller_snapshot():
    snapshot = {}
    for short_name in CONTROLLERS + [
        "H_R", "HP_R", "T_R", "I_R", "M_R", "R_R", "P_R"
    ]:
        obj = bpy.data.objects.get(short_name + "_Jeht")
        if obj is None:
            continue
        snapshot[obj.name] = {
            "location": list(obj.location),
            "rotation": list(obj.rotation_quaternion),
            "rotation_mode": obj.rotation_mode,
            "matrix_world": [list(row) for row in obj.matrix_world],
        }
    return snapshot


baseline = {
    "blend_path": BLEND_PATH,
    "app_version": bpy.app.version_string,
    "scene_state": {
        "base": scene.fret_dance_base_positions,
        "left": scene.fret_dance_left_hand_states,
        "right": scene.fret_dance_right_hand_states,
        "active_performer": scene.md_active_performer,
        "target_skeleton": scene.md_target_skeleton.name,
    },
    "controller_data": data_before,
    "controllers": controller_snapshot(),
}
with open(BASELINE_PATH, "w", encoding="utf-8") as handle:
    json.dump(baseline, handle, ensure_ascii=False, indent=1)

original_base = baseline["scene_state"]["base"]
original_left = baseline["scene_state"]["left"]
original_right = baseline["scene_state"]["right"]
print("BASELINE_SCENE", original_base, original_left, original_right)
print("BASELINE_LEFT_COUNTS", {
    position: len(states)
    for position, states in data_before["left_hand"].items()
})

# Do not create or overwrite .blend1 during the ten intermediate saves.
# A separate safety copy of the original file is kept in the work folder.
bpy.context.preferences.filepaths.save_version = 0


def apply_controllers(entry):
    for short_name in CONTROLLERS:
        controller = entry[short_name]
        location = controller.get("location", controller.get("position"))
        obj = bpy.data.objects[short_name + "_Jeht"]
        obj.rotation_mode = "QUATERNION"
        obj.location = Vector(location)
        obj.rotation_quaternion = Quaternion(controller["rotation"])
    bpy.context.view_layer.update()


def entry_matches(entry, candidate):
    for short_name in CONTROLLERS:
        expected = candidate[short_name]
        location = expected.get("location", expected.get("position"))
        expected_rotation = expected["rotation"]
        actual_location = entry[short_name]["location"]
        actual_rotation = entry[short_name]["rotation"]
        for index in range(3):
            if not math.isclose(actual_location[index], location[index], abs_tol=1e-6):
                return False, f"{short_name}.location[{index}]"
        for index in range(4):
            if not math.isclose(actual_rotation[index], expected_rotation[index], abs_tol=1e-6):
                return False, f"{short_name}.rotation[{index}]"
    return True, ""


save_log = []
for position, state in TARGET_KEYS:
    scene.fret_dance_base_positions = position
    scene.fret_dance_left_hand_states = STATE_VALUES[state]
    scene.fret_dance_right_hand_states = original_right
    apply_controllers(candidate_data["left_hand"][position][state])

    operator_result = bpy.ops.music_doll.fret_dance_set_state()
    if operator_result != {"FINISHED"}:
        raise RuntimeError(
            f"FretDance Set failed for {position}/{state}: {operator_result}"
        )

    stored_data = json.loads(armature["fret_dance_controller_data"])
    stored_entry = stored_data["left_hand"][position][state]
    matched, mismatch_field = entry_matches(
        stored_entry, candidate_data["left_hand"][position][state]
    )
    if not matched:
        raise RuntimeError(
            f"Stored entry mismatch for {position}/{state}: {mismatch_field}"
        )

    save_result = bpy.ops.wm.save_mainfile()
    if "FINISHED" not in save_result:
        raise RuntimeError(
            f"Save failed after {position}/{state}: {save_result}"
        )
    record = {
        "pose": f"{position}_{state}",
        "set_result": sorted(operator_result),
        "save_result": sorted(save_result),
        "stored_entry_verified": True,
    }
    save_log.append(record)
    print("APPLIED_SET_SAVED", position, state)

# Restore the scene to the state it had when the task started.
scene.fret_dance_base_positions = original_base
scene.fret_dance_left_hand_states = original_left
scene.fret_dance_right_hand_states = original_right
final_data = json.loads(armature["fret_dance_controller_data"])
apply_controllers(final_data["left_hand"][original_base][original_left.upper()])
restore_result = bpy.ops.wm.save_mainfile()
if "FINISHED" not in restore_result:
    raise RuntimeError(f"Restore save failed: {restore_result}")
print("RESTORED_SCENE", original_base, original_left, original_right)

# Verify the final stored state.
data_after = json.loads(armature["fret_dance_controller_data"])
unchanged_checks = []
for position, states in data_before["left_hand"].items():
    for state, entry in states.items():
        if (position, state) in TARGET_KEYS:
            continue
        same = data_after["left_hand"].get(position, {}).get(state) == entry
        unchanged_checks.append((f"left_hand/{position}/{state}", same))
for state, entry in data_before.get("right_hand", {}).items():
    unchanged_checks.append((
        f"right_hand/{state}",
        data_after.get("right_hand", {}).get(state) == entry,
    ))
for key in ["instruments", "use_vibrato_bar"]:
    unchanged_checks.append((key, data_after.get(key) == data_before.get(key)))

bad_checks = [name for name, same in unchanged_checks if not same]
if bad_checks:
    raise RuntimeError("Unexpected changes outside target entries: " + ", ".join(bad_checks))

target_checks = []
for position, state in TARGET_KEYS:
    matched, mismatch_field = entry_matches(
        data_after["left_hand"][position][state],
        candidate_data["left_hand"][position][state],
    )
    target_checks.append((f"{position}_{state}", matched, mismatch_field))
bad_targets = [
    f"{name}:{field}" for name, matched, field in target_checks if not matched
]
if bad_targets:
    raise RuntimeError("Final target entry mismatch: " + ", ".join(bad_targets))

right_unchanged = data_after.get("right_hand") == data_before.get("right_hand")
extra_left_keys_after = {
    position: sorted(states.keys())
    for position, states in data_after["left_hand"].items()
}
report = {
    "blend_path": BLEND_PATH,
    "app_version": bpy.app.version_string,
    "target_poses": [f"{position}_{state}" for position, state in TARGET_KEYS],
    "save_log": save_log,
    "scene_after": {
        "base": scene.fret_dance_base_positions,
        "left": scene.fret_dance_left_hand_states,
        "right": scene.fret_dance_right_hand_states,
    },
    "unchanged_check_count": len(unchanged_checks),
    "unchanged_checks_all_pass": not bad_checks,
    "right_hand_unchanged": right_unchanged,
    "target_entries_verified": all(item[1] for item in target_checks),
    "left_keys_after": extra_left_keys_after,
    "left_counts_after": {
        position: len(states)
        for position, states in data_after["left_hand"].items()
    },
}
with open(LOG_PATH, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=1)
print("FINAL_VERIFY", json.dumps({
    "unchanged_all_pass": report["unchanged_checks_all_pass"],
    "right_hand_unchanged": report["right_hand_unchanged"],
    "target_entries_verified": report["target_entries_verified"],
    "left_counts_after": report["left_counts_after"],
}, ensure_ascii=False))
