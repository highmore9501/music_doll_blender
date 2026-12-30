import bpy
import json
import math
import sys

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BASELINE_PATH = argv[0]
CANDIDATE_PATH = argv[1]
OUTPUT_PATH = argv[2]

CONTROLLERS = ["H_L", "HP_L", "T_L", "I_L", "M_L", "R_L", "P_L"]
TARGET_KEYS = [
    ("P1", "NORMAL"), ("P1", "INNER"), ("P1", "BARRE"),
    ("P2", "NORMAL"), ("P2", "OUTER"), ("P2", "BARRE"),
    ("P3", "NORMAL"), ("P3", "INNER"), ("P3", "BARRE"),
    ("P4", "NORMAL"),
]

baseline = json.load(open(BASELINE_PATH, encoding="utf-8"))
candidate = json.load(open(CANDIDATE_PATH, encoding="utf-8"))
scene = bpy.context.scene
armature = bpy.data.objects["Jeht_Jeht"]
saved = json.loads(armature["fret_dance_controller_data"])
original = baseline["controller_data"]


def entry_matches_entry(actual, expected):
    for short_name in CONTROLLERS:
        actual_controller = actual[short_name]
        expected_controller = expected[short_name]
        expected_location = expected_controller.get(
            "location", expected_controller.get("position")
        )
        for index in range(3):
            if not math.isclose(
                actual_controller["location"][index],
                expected_location[index],
                abs_tol=1e-6,
            ):
                return False
        for index in range(4):
            if not math.isclose(
                actual_controller["rotation"][index],
                expected_controller["rotation"][index],
                abs_tol=1e-6,
            ):
                return False
    return True


checks = []
for pose in ["P0"]:
    for state, entry in original["left_hand"][pose].items():
        checks.append((
            f"P0/{state} preserved",
            saved["left_hand"][pose][state] == entry,
        ))
for position, state in TARGET_KEYS:
    checks.append((
        f"{position}/{state} matches final candidate",
        entry_matches_entry(
            saved["left_hand"][position][state],
            candidate["left_hand"][position][state],
        ),
    ))
for position, states in original["left_hand"].items():
    for state, entry in states.items():
        if (position, state) in TARGET_KEYS:
            continue
        if position == "P0":
            continue
        checks.append((
            f"untouched old left entry {position}/{state}",
            saved["left_hand"].get(position, {}).get(state) == entry,
        ))
checks.append(("right_hand all states unchanged", saved.get("right_hand") == original.get("right_hand")))
checks.append(("instruments unchanged", saved.get("instruments") == original.get("instruments")))
checks.append(("use_vibrato_bar unchanged", saved.get("use_vibrato_bar") == original.get("use_vibrato_bar")))
checks.append(("scene base restored P0", scene.fret_dance_base_positions == baseline["scene_state"]["base"]))
checks.append(("scene left restored Barre", scene.fret_dance_left_hand_states == baseline["scene_state"]["left"]))
checks.append(("scene right restored low", scene.fret_dance_right_hand_states == baseline["scene_state"]["right"]))
checks.append(("active performer Jeht", scene.md_active_performer == "Jeht"))
checks.append(("target skeleton Jeht_Jeht", scene.md_target_skeleton.name == "Jeht_Jeht"))

# The controllers in the saved file should be sitting on the restored P0/Barre pose.
restored_pose_matches = True
for short_name in CONTROLLERS:
    obj = bpy.data.objects[short_name + "_Jeht"]
    expected = saved["left_hand"]["P0"]["BARRE"][short_name]
    for index in range(3):
        if not math.isclose(obj.location[index], expected["location"][index], abs_tol=1e-6):
            restored_pose_matches = False
    for index in range(4):
        if not math.isclose(obj.rotation_quaternion[index], expected["rotation"][index], abs_tol=1e-6):
            restored_pose_matches = False
checks.append(("controllers restored to P0/Barre", restored_pose_matches))

valid_combinations = [
    ("P0", "NORMAL"), ("P0", "OUTER"), ("P0", "BARRE"),
    ("P1", "NORMAL"), ("P1", "INNER"), ("P1", "BARRE"),
    ("P2", "NORMAL"), ("P2", "OUTER"), ("P2", "BARRE"),
    ("P3", "NORMAL"), ("P3", "INNER"), ("P3", "BARRE"),
    ("P4", "NORMAL"),
]
for position, state in valid_combinations:
    checks.append((
        f"valid pose present {position}/{state}",
        state in saved["left_hand"].get(position, {}),
    ))

report = {
    "file": bpy.data.filepath,
    "blender_version": bpy.app.version_string,
    "checks_total": len(checks),
    "checks_failed": [name for name, passed in checks if not passed],
    "checks_all_pass": all(passed for _, passed in checks),
    "left_hand_keys": {
        position: sorted(states.keys())
        for position, states in sorted(saved["left_hand"].items())
    },
    "right_hand_keys": {
        state: sorted(entry.keys())
        for state, entry in saved["right_hand"].items()
    },
    "valid_pose_count": len(valid_combinations),
    "total_left_pose_count": sum(
        len(states) for states in saved["left_hand"].values()
    ),
    "scene_state": {
        "base": scene.fret_dance_base_positions,
        "left": scene.fret_dance_left_hand_states,
        "right": scene.fret_dance_right_hand_states,
    },
}
with open(OUTPUT_PATH, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=1)
print("VERIFY_REOPEN", json.dumps({
    "checks_total": report["checks_total"],
    "checks_failed": report["checks_failed"],
    "checks_all_pass": report["checks_all_pass"],
    "valid_pose_count": report["valid_pose_count"],
    "total_left_pose_count": report["total_left_pose_count"],
    "left_hand_keys": report["left_hand_keys"],
    "scene_state": report["scene_state"],
}, ensure_ascii=False))
