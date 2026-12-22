import bpy
import json
import os
import sys
import numpy as np

HERE = os.path.dirname(__file__)
ORIGINAL = os.path.join(HERE, "backup", "Mavuika_guitar_before_bend_shapekeys.blend")
ADDON_PATH = r"C:\Users\BigHippo78\AppData\Roaming\Blender Foundation\Blender\5.0\scripts\addons"
if ADDON_PATH not in sys.path:
    sys.path.append(ADDON_PATH)
from music_doll_blender.fret_dance.tools import strings as fret_strings

REPORT = os.path.join(HERE, "checkbox_direction_report.json")
checks = []

def check(condition, label, detail=None):
    entry = {"label": label, "passed": bool(condition)}
    if detail is not None:
        entry["detail"] = detail
    checks.append(entry)
    if not condition:
        print("CHECK_FAILED", label, detail)

def coordinates(block, vertex_count):
    values = np.empty(vertex_count * 3, dtype=np.float32)
    block.data.foreach_get("co", values)
    return values.reshape(-1, 3).copy()

def direction_cosines(obj, basis, vertex_count, expected_suffix):
    cosines = {}
    for string_index in range(6):
        bend12 = coordinates(obj.data.shape_keys.key_blocks[f"s{string_index}fret12bend"], vertex_count) - basis
        expected12 = coordinates(obj.data.shape_keys.key_blocks[f"s{string_index}fret12{expected_suffix}"], vertex_count) - basis
        bend_magnitude = np.linalg.norm(bend12, axis=1)
        expected_magnitude = np.linalg.norm(expected12, axis=1)
        bend_direction = bend12[bend_magnitude > 1e-6].sum(axis=0)
        expected_direction = expected12[expected_magnitude > 1e-6].sum(axis=0)
        bend_direction /= np.linalg.norm(bend_direction)
        expected_direction /= np.linalg.norm(expected_direction)
        cosines[string_index] = float(np.dot(bend_direction, expected_direction))
    return cosines

bpy.ops.wm.open_mainfile(filepath=ORIGINAL)
target_object = bpy.data.objects["Hippo_Guitar_mavuika"]
vertex_count = len(target_object.data.vertices)
basis = coordinates(target_object.data.shape_keys.key_blocks[0], vertex_count)
check(hasattr(bpy.context.scene, "fret_dance_bend_is_push"), "scene has push/pull checkbox property")
check(bpy.context.scene.fret_dance_bend_is_push is True, "checkbox defaults to push")

push_summary = fret_strings.add_bend_shape_keys_for_object(
    target_object, suffix="mavuika", bend_is_push=True)
check(push_summary["strings"] == 6 and push_summary["added"] == 126 and push_summary["bend_keys"] == 126,
      "all six strings get 21 bend keys with push selected", push_summary)
push_cosines = direction_cosines(target_object, basis, vertex_count, "up")
check(all(value > 0.999 for value in push_cosines.values()),
      "push=True sends every string toward the low-pitched side (up direction)", push_cosines)

pull_summary = fret_strings.add_bend_shape_keys_for_object(
    target_object, suffix="mavuika", bend_is_push=False)
check(pull_summary["strings"] == 6 and pull_summary["added"] == 0 and pull_summary["updated"] == 126,
      "changing the checkbox to pull updates all existing bend keys in place", pull_summary)
pull_cosines = direction_cosines(target_object, basis, vertex_count, "down")
check(all(value > 0.999 for value in pull_cosines.values()),
      "push=False sends every string toward the high-pitched side (down direction)", pull_cosines)

# The checkbox must be read by the registered operator and flip all generated bend keys.
for push_value, expected_suffix in [(False, "down"), (True, "up")]:
    bpy.ops.wm.open_mainfile(filepath=ORIGINAL)
    target_object = bpy.data.objects["Hippo_Guitar_mavuika"]
    vertex_count = len(target_object.data.vertices)
    basis = coordinates(target_object.data.shape_keys.key_blocks[0], vertex_count)
    bpy.context.scene.fret_dance_bend_is_push = push_value
    bpy.ops.object.select_all(action='DESELECT')
    target_object.select_set(True)
    bpy.context.view_layer.objects.active = target_object
    result = bpy.ops.music_doll.tool_fret_dance_add_bend_shape_keys()
    check(result == {'FINISHED'} and len(target_object.data.shape_keys.key_blocks) == 381,
          f"UI operator finishes with checkbox={push_value}", list(result) if isinstance(result, set) else result)
    operator_cosines = direction_cosines(target_object, basis, vertex_count, expected_suffix)
    check(all(value > 0.999 for value in operator_cosines.values()),
          f"UI operator reads checkbox={push_value} and orients bend keys accordingly", operator_cosines)

# Processing a subset still measures the reference distance against the unselected neighbor in the chosen direction.
bpy.ops.wm.open_mainfile(filepath=ORIGINAL)
target_object = bpy.data.objects["Hippo_Guitar_mavuika"]
vertex_count = len(target_object.data.vertices)
basis = coordinates(target_object.data.shape_keys.key_blocks[0], vertex_count)
first_subset = fret_strings.add_bend_shape_keys_for_object(
    target_object, suffix="mavuika", string_indices=[0], bend_is_push=True)
check(first_subset["strings"] == 1 and first_subset["bend_keys"] == 21,
      "string_indices=[0] generates only string 0 bend keys", first_subset)
check(abs(first_subset["reference_distances"]["0"] - 0.6940172463655472) < 1e-5,
      "subset push of string 0 still uses selected-direction neighbor spacing", first_subset["reference_distances"])
second_subset = fret_strings.add_bend_shape_keys_for_object(
    target_object, suffix="mavuika", string_indices=[5], bend_is_push=False)
check(second_subset["strings"] == 1 and second_subset["bend_keys"] == 21,
      "string_indices=[5] generates only string 5 bend keys", second_subset)
check(abs(second_subset["reference_distances"]["5"] - 0.7016722224652767) < 1e-5,
      "subset pull of string 5 still uses selected-direction neighbor spacing", second_subset["reference_distances"])
check(len(target_object.data.shape_keys.key_blocks) == 255 + 42,
      "per-string calls can build mixed push/pull directions on one mesh",
      len(target_object.data.shape_keys.key_blocks))
subset_basis = coordinates(target_object.data.shape_keys.key_blocks[0], vertex_count)
subset_cosines = {}
for string_index, expected_suffix in [(0, "up"), (5, "down")]:
    bend12 = coordinates(target_object.data.shape_keys.key_blocks[f"s{string_index}fret12bend"], vertex_count) - subset_basis
    expected12 = coordinates(target_object.data.shape_keys.key_blocks[f"s{string_index}fret12{expected_suffix}"], vertex_count) - subset_basis
    bend_direction = bend12.sum(axis=0) / np.linalg.norm(bend12.sum(axis=0))
    expected_direction = expected12.sum(axis=0) / np.linalg.norm(expected12.sum(axis=0))
    subset_cosines[string_index] = float(np.dot(bend_direction, expected_direction))
check(all(value > 0.999 for value in subset_cosines.values()),
      "subset directions remain individually correct (string 0 push, string 5 pull)", subset_cosines)

report = {"all_passed": all(entry["passed"] for entry in checks),
          "checks_passed": sum(1 for entry in checks if entry["passed"]),
          "checks_total": len(checks), "checks": checks,
          "push_summary": push_summary, "pull_summary": pull_summary,
          "subset_push_summary": first_subset, "subset_pull_summary": second_subset}
with open(REPORT, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=2)
print("CHECKBOX_TEST_RESULT", json.dumps({
    "all_passed": report["all_passed"], "checks_passed": report["checks_passed"],
    "checks_total": report["checks_total"],
    "push_directions": push_cosines, "pull_directions": pull_cosines,
    "push_reference_distances": push_summary["reference_distances"],
    "pull_reference_distances": pull_summary["reference_distances"],
    "subset_push_reference": first_subset["reference_distances"],
    "subset_pull_reference": second_subset["reference_distances"],
}, ensure_ascii=False))
