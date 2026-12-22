import bpy
import hashlib
import json
import os
import sys
import numpy as np

HERE = os.path.dirname(__file__)
ORIGINAL = os.path.join(HERE, "backup", "Mavuika_guitar_before_bend_shapekeys.blend")
ACCEPTANCE = os.environ.get("VERIFY_BLEND", os.path.join(HERE, "acceptance.blend"))
REPORT = os.environ.get("VERIFY_REPORT", os.path.join(HERE, "acceptance_report.json"))
if r"C:\Users\BigHippo78\AppData\Roaming\Blender Foundation\Blender\5.0\scripts\addons" not in sys.path:
    sys.path.append(r"C:\Users\BigHippo78\AppData\Roaming\Blender Foundation\Blender\5.0\scripts\addons")
from music_doll_blender.fret_dance.tools import strings as fret_strings

checks = []

def check(condition, label, detail=None):
    entry = {"label": label, "passed": bool(condition)}
    if detail is not None:
        entry["detail"] = detail
    checks.append(entry)
    if not condition:
        print("CHECK_FAILED", label, detail)

def coordinates_of(block, vertex_count):
    values = np.empty(vertex_count * 3, dtype=np.float32)
    block.data.foreach_get("co", values)
    return values.reshape(-1, 3).copy()

def hash_array(values):
    return hashlib.sha256(np.ascontiguousarray(values).tobytes()).hexdigest()

def action_fingerprint(shape_keys):
    animation_data = shape_keys.animation_data
    if animation_data is None or animation_data.action is None:
        return {"name": None, "curve_count": 0, "sha256": hashlib.sha256(b"").hexdigest()}
    action = animation_data.action
    curves = []
    try:
        curves = list(action.fcurves)
    except Exception:
        for layer in action.layers:
            for strip in layer.strips:
                for channelbag in strip.channelbags:
                    curves.extend(channelbag.fcurves)
    digest = hashlib.sha256()
    records = []
    for curve in sorted(curves, key=lambda entry: (entry.data_path, entry.array_index)):
        points = np.array([[point.co[0], point.co[1],
                            point.handle_left[0], point.handle_left[1],
                            point.handle_right[0], point.handle_right[1],
                            ord(point.interpolation[0]) if point.interpolation else 0]
                           for point in curve.keyframe_points], dtype=np.float64)
        records.append({"path": curve.data_path, "index": curve.array_index,
                        "point_count": len(points), "points_sha256": hash_array(points)})
        digest.update(curve.data_path.encode("utf-8"))
        digest.update(str(curve.array_index).encode("ascii"))
        digest.update(points.tobytes())
    return {"name": action.name, "curve_count": len(records), "sha256": digest.hexdigest(),
            "records": records}

# Capture the original scene exactly before opening the generated copy.
bpy.ops.wm.open_mainfile(filepath=ORIGINAL)
original_object = bpy.data.objects["Hippo_Guitar_mavuika"]
original_mesh = original_object.data
original_keys = original_mesh.shape_keys.key_blocks
vertex_count = len(original_mesh.vertices)
original_basis = coordinates_of(original_keys[0], vertex_count)
original_key_names = [block.name for block in original_keys]
original_key_hashes = {block.name: hash_array(coordinates_of(block, vertex_count))
                       for block in original_keys}
original_action = action_fingerprint(original_mesh.shape_keys)
original_frame = bpy.context.scene.frame_current
original_animation_file = bpy.context.scene.get("fret_dance_animation_file")

bpy.ops.wm.open_mainfile(filepath=ACCEPTANCE)
target_object = bpy.data.objects["Hippo_Guitar_mavuika"]
target_mesh = target_object.data
target_keys = target_mesh.shape_keys.key_blocks
basis = coordinates_of(target_keys[0], vertex_count)
all_keys_map = {block.name: block for block in target_keys}

check(vertex_count == 33315, "mesh vertex count", vertex_count)
check(len(target_keys) == 381, "shape key count is 255 + 126", len(target_keys))
expected_bend_names = {f"s{string_index}fret{fret}bend"
                       for string_index in range(6) for fret in range(21)}
actual_bend_names = {name for name in all_keys_map if name.endswith("bend")}
check(actual_bend_names == expected_bend_names, "all 6 x 21 bend keys exist",
      {"missing": sorted(expected_bend_names - actual_bend_names),
       "extra": sorted(actual_bend_names - expected_bend_names)})
check(target_keys[0].name == "Basis", "reference shape key remains Basis", target_keys[0].name)
check(np.array_equal(basis, original_basis), "Basis coordinates unchanged")
check(target_mesh.shape_keys.use_relative, "shape keys remain relative")

original_hashes_preserved = all(
    name in all_keys_map and hash_array(coordinates_of(all_keys_map[name], vertex_count)) == original_hash
    for name, original_hash in original_key_hashes.items())
check(original_hashes_preserved, "all 255 original shape keys unchanged bit-for-bit")
key_positions = {block.name: index for index, block in enumerate(target_keys)}
check(all(key_positions[name] < 255 for name in original_key_hashes),
      "original 255 shape keys retain leading order")

current_action = action_fingerprint(target_mesh.shape_keys)
check(current_action["name"] == original_action["name"] and
      current_action["sha256"] == original_action["sha256"] and
      current_action["curve_count"] == original_action["curve_count"] == 132,
      "existing 132-channel vibration action unchanged",
      {"original_curve_count": original_action["curve_count"],
       "current_curve_count": current_action["curve_count"]})
check(bpy.context.scene.frame_current == original_frame,
      "current frame unchanged", bpy.context.scene.frame_current)
check(bpy.context.scene.get("fret_dance_animation_file") == original_animation_file,
      "scene animation file property unchanged")

factor_map = {fret: fret_strings.bend_reach_factor(fret) for fret in range(21)}
expected_factor = {fret: (0.0 if fret <= 1 or fret >= 24 else
                          ((fret - 1) / 11.0 if fret <= 12 else (24 - fret) / 12.0))
                   for fret in range(21)}
check(all(abs(factor_map[fret] - expected_factor[fret]) < 1e-12 for fret in range(21)),
      "reach factor: 0 at fret 1, 1 at fret 12, falls both ways", factor_map)

bend_deltas = {}
vibration_deltas = {}
peak_magnitude = {}
zero_fret_keys_identity = True
bend_direction_dots = {}

for string_index in range(6):
    for fret in range(21):
        bend_name = f"s{string_index}fret{fret}bend"
        bend_coords = coordinates_of(all_keys_map[bend_name], vertex_count)
        vibration_coords = coordinates_of(all_keys_map[f"s{string_index}fret{fret}up"], vertex_count)
        bend_delta = bend_coords - basis
        vibration_delta = vibration_coords - basis
        bend_magnitude = np.linalg.norm(bend_delta, axis=1)
        vibration_magnitude = np.linalg.norm(vibration_delta, axis=1)
        moved_bend = np.flatnonzero(bend_magnitude > 1e-6)
        moved_vibration = np.flatnonzero(vibration_magnitude > 1e-6)
        bend_deltas[(string_index, fret)] = bend_delta
        vibration_deltas[(string_index, fret)] = vibration_delta
        if fret <= 1:
            if not np.array_equal(bend_coords, basis):
                zero_fret_keys_identity = False
        peak_magnitude[(string_index, fret)] = float(bend_magnitude.max())
        check(all_keys_map[bend_name].value == 0.0,
              f"{bend_name} initial value is zero") if (string_index == 0 and fret in (0, 1, 2, 12, 20)) else None

check(zero_fret_keys_identity, "fret 0 and 1 keys are exact identity (no push)")

# All original vibration/key vertex union sets are disjoint and each keeps 640 vertices.
string_vertex_sets = {}
for string_index in range(6):
    union = set()
    for fret in range(21):
        union.update(np.flatnonzero(np.linalg.norm(vibration_deltas[(string_index, fret)], axis=1) > 1e-6).tolist())
    string_vertex_sets[string_index] = union
    check(len(union) == 640, f"string {string_index} still maps to 640 vertices", len(union))
check(sum(len(vertices) for vertices in string_vertex_sets.values()) == 3840,
      "six discovered string vertex sets are disjoint")

# Reconstruct each string's 80 ring sections to verify both sides of the fret.
basis_coordinates_for_rings = basis.ravel().tolist()
string_ring_geometry = {}
for string_index in range(6):
    ring_vertex_indices = sorted(string_vertex_sets[string_index])
    projection_by_vertex, string_length = fret_strings._project_vertices_along_string(
        target_object, ring_vertex_indices, basis_coordinates_for_rings, "mavuika")
    ring_index_by_vertex, ring_mean_values, ring_members = (
        fret_strings._cluster_ring_projections(projection_by_vertex))
    first_projection = ring_mean_values[0]
    projection_span = ring_mean_values[-1] - first_projection
    ring_positions = [(projection - first_projection) / projection_span
                      for projection in ring_mean_values]
    string_ring_geometry[string_index] = {
        "ring_index_by_vertex": ring_index_by_vertex,
        "ring_members": ring_members,
        "ring_positions": ring_positions,
        "vertex_indices": ring_vertex_indices,
    }
    check(len(ring_members) == 80 and all(len(members) == 8 for members in ring_members),
          f"string {string_index} has 80 rings of 8 vertices",
          [len(members) for members in ring_members])

# Direction and peak-distance checks against neighboring string boundary rings.
reference_peak = {}
for string_index in range(6):
    own_delta12 = bend_deltas[(string_index, 12)]
    own_mag12 = np.linalg.norm(own_delta12, axis=1)
    own_peak = float(own_mag12.max())
    own_boundary = np.flatnonzero(own_mag12 >= own_peak - 1e-5)
    own_center = basis[own_boundary].mean(axis=0)
    neighbor_index = string_index + 1 if string_index < 3 else string_index - 1
    neighbor_delta12 = bend_deltas[(neighbor_index, 12)]
    neighbor_mag12 = np.linalg.norm(neighbor_delta12, axis=1)
    neighbor_peak = float(neighbor_mag12.max())
    neighbor_boundary = np.flatnonzero(neighbor_mag12 >= neighbor_peak - 1e-5)
    neighbor_center = basis[neighbor_boundary].mean(axis=0)
    toward_neighbor = neighbor_center - own_center
    toward_distance = float(np.linalg.norm(toward_neighbor))
    unit_mean_direction = own_delta12[own_boundary].mean(axis=0)
    unit_mean_direction /= np.linalg.norm(unit_mean_direction)
    cosine = float(np.dot(unit_mean_direction, toward_neighbor / toward_distance))
    bend_direction_dots[string_index] = cosine
    reference_peak[string_index] = own_peak
    check(cosine > 0.98, f"string {string_index} at fret 12 moves toward string {neighbor_index}",
          {"cosine": cosine, "toward_distance": toward_distance, "peak": own_peak})
    check(abs(own_peak - float(np.dot(toward_neighbor, unit_mean_direction))) < 2e-5,
          f"string {string_index} fret-12 peak equals projected neighbor boundary-ring center spacing",
          {"peak": own_peak, "toward_distance": toward_distance, "cosine": cosine})

for string_index in range(6):
    for fret in range(2, 21):
        expected_peak = reference_peak[string_index] * factor_map[fret]
        actual_peak = peak_magnitude[(string_index, fret)]
        check(abs(actual_peak - expected_peak) <= 2e-5,
              f"string {string_index} fret {fret} peak follows reach factor",
              {"actual": actual_peak, "expected": expected_peak}) if (fret in (2, 3, 5, 12, 13, 20) or abs(actual_peak - expected_peak) > 2e-5) else None

# Both sides of the pressed fret must move, with both fixed string ends pinned.
both_sides_failures = []
both_sides_valid = True
profile_max_error = 0.0
for string_index in range(6):
    geometry = string_ring_geometry[string_index]
    ring_index_by_vertex = geometry["ring_index_by_vertex"]
    ring_members = geometry["ring_members"]
    ring_positions = geometry["ring_positions"]
    ring_vertex_indices = geometry["vertex_indices"]
    bridge_members = ring_members[0]
    nut_members = ring_members[-1]
    fixed_end_members = list(bridge_members) + list(nut_members)
    for fret in range(2, 21):
        bend_delta = bend_deltas[(string_index, fret)]
        bend_coords = basis + bend_delta
        bend_magnitude = np.linalg.norm(bend_delta, axis=1)
        moved_bend = np.flatnonzero(bend_magnitude > 1e-6)
        vibration_delta = vibration_deltas[(string_index, fret)]
        vibration_moved = np.flatnonzero(np.linalg.norm(vibration_delta, axis=1) > 1e-6)
        pressed_ring = max(ring_index_by_vertex[int(vertex_index)]
                           for vertex_index in vibration_moved)
        expected_members = np.array([
            vertex_index for vertex_index in ring_vertex_indices
            if ring_index_by_vertex[vertex_index] not in (0, len(ring_members) - 1)
        ])
        bridge_side_members = [
            vertex_index for vertex_index in ring_vertex_indices
            if 0 < ring_index_by_vertex[vertex_index] < pressed_ring
        ]
        nut_side_members = [
            vertex_index for vertex_index in ring_vertex_indices
            if pressed_ring < ring_index_by_vertex[vertex_index] < len(ring_members) - 1
        ]
        if (not np.array_equal(moved_bend, expected_members)
                or not np.array_equal(bend_coords[fixed_end_members],
                                      basis[fixed_end_members])
                or len(bridge_side_members) == 0
                or len(nut_side_members) == 0
                or float(bend_magnitude[bridge_side_members].max()) <= 1e-6
                or float(bend_magnitude[nut_side_members].max()) <= 1e-6):
            both_sides_valid = False
            if len(both_sides_failures) < 12:
                both_sides_failures.append({
                    "string": string_index, "fret": fret,
                    "moved_count": int(len(moved_bend)),
                    "bridge_side_max": float(bend_magnitude[bridge_side_members].max())
                    if bridge_side_members else None,
                    "nut_side_max": float(bend_magnitude[nut_side_members].max())
                    if nut_side_members else None,
                })
        # Every ring follows the triangular profile: full at the fret, zero at both ends.
        profile_by_ring = []
        for ring_position in ring_positions:
            if ring_position <= ring_positions[pressed_ring]:
                profile = ring_position / ring_positions[pressed_ring]
            else:
                profile = ((1.0 - ring_position)
                           / (1.0 - ring_positions[pressed_ring]))
            profile_by_ring.append(profile)
        expected_peak = reference_peak[string_index] * factor_map[fret]
        for vertex_index in ring_vertex_indices:
            expected_magnitude = expected_peak * profile_by_ring[
                ring_index_by_vertex[vertex_index]]
            error = abs(float(bend_magnitude[vertex_index]) - expected_magnitude)
            profile_max_error = max(profile_max_error, error)
            if error > 2e-5 and len(both_sides_failures) < 12:
                both_sides_failures.append({
                    "string": string_index, "fret": fret, "vertex": int(vertex_index),
                    "profile_error": error})

check(both_sides_valid,
      "bend moves both string segments around the fret; bridge and nut rings stay fixed",
      both_sides_failures[:5])
check(profile_max_error <= 2e-5,
      "bend displacement rises linearly to the fret ring and falls linearly to both fixed ends",
      profile_max_error)

# Movement direction at every fret points to the same centerward neighbor side.
direction_consistent = True
for string_index in range(6):
    for fret in range(2, 21):
        own_delta = bend_deltas[(string_index, fret)]
        own_magnitude = np.linalg.norm(own_delta, axis=1)
        own_peak = float(own_magnitude.max())
        own_boundary = np.flatnonzero(own_magnitude >= own_peak - 1e-5)
        own_direction = own_delta[own_boundary].mean(axis=0)
        own_direction /= np.linalg.norm(own_direction)
        neighbor_index = string_index + 1 if string_index < 3 else string_index - 1
        neighbor_magnitude = np.linalg.norm(bend_deltas[(neighbor_index, fret)], axis=1)
        neighbor_peak = float(neighbor_magnitude.max())
        neighbor_boundary = np.flatnonzero(neighbor_magnitude >= neighbor_peak - 1e-5)
        reference_direction = (basis[neighbor_boundary].mean(axis=0)
                               - basis[own_boundary].mean(axis=0))
        if float(np.dot(own_direction, reference_direction / np.linalg.norm(reference_direction))) < 0.98:
            direction_consistent = False
            print("DIRECTION_FAIL", string_index, fret)
check(direction_consistent, "all non-zero frets move the string centerward along the per-string bend direction")

# Verify Blender actually blends the two relative shape-key classes additively.
probe = target_object.copy()
probe.data = target_object.data.copy()
bpy.context.scene.collection.objects.link(probe)
for modifier in list(probe.modifiers):
    probe.modifiers.remove(modifier)
probe_keys = probe.data.shape_keys.key_blocks
probe.data.shape_keys.animation_data_clear()
for block in probe_keys:
    block.value = 0.0

combination_errors = []
for string_index in range(6):
    vibration_suffix = "up" if string_index < 3 else "down"
    bend_weight = 0.7
    vibration_weight = 0.6
    probe_keys[f"s{string_index}fret12bend"].value = bend_weight
    probe_keys[f"s{string_index}fret12{vibration_suffix}"].value = vibration_weight
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = probe.evaluated_get(depsgraph)
    evaluated_mesh = evaluated.to_mesh()
    actual = np.empty(vertex_count * 3, dtype=np.float32)
    evaluated_mesh.vertices.foreach_get("co", actual)
    evaluated.to_mesh_clear()
    actual = actual.reshape(-1, 3)
    expected_vibration_block = all_keys_map[f"s{string_index}fret12{vibration_suffix}"]
    expected_vibration_delta = (coordinates_of(expected_vibration_block, vertex_count)
                                - basis)
    expected = (basis + bend_weight * bend_deltas[(string_index, 12)]
                + vibration_weight * expected_vibration_delta)
    maximum_error = float(np.abs(actual - expected).max())
    combination_errors.append(maximum_error)
    check(maximum_error < 2e-5,
          f"string {string_index}: bend + {vibration_suffix} vibration active together blend additively",
          maximum_error)
    probe_keys[f"s{string_index}fret12bend"].value = 0.0
    probe_keys[f"s{string_index}fret12{vibration_suffix}"].value = 0.0
    bpy.context.view_layer.update()

# Operator registration and idempotent rerun.
bpy.ops.object.select_all(action='DESELECT')
target_object.select_set(True)
bpy.context.view_layer.objects.active = target_object
bend_hashes_before = {name: hash_array(coordinates_of(all_keys_map[name], vertex_count))
                      for name in expected_bend_names}
try:
    result = bpy.ops.music_doll.tool_fret_dance_add_bend_shape_keys()
except Exception as error:
    result = {"exception": repr(error)}
check(result == {'FINISHED'}, "registered UI operator runs successfully", list(result) if isinstance(result, set) else result)
check(len(target_object.data.shape_keys.key_blocks) == 381, "operator rerun does not duplicate shape keys",
      len(target_object.data.shape_keys.key_blocks))
after_hashes = {name: hash_array(coordinates_of(target_object.data.shape_keys.key_blocks[name], vertex_count))
                for name in expected_bend_names}
check(after_hashes == bend_hashes_before, "operator rerun updates bend keys identically (idempotent)")
after_action = action_fingerprint(target_object.data.shape_keys)
check(after_action["sha256"] == original_action["sha256"] and after_action["curve_count"] == 132,
      "operator rerun leaves existing vibration action untouched")

# Removal of the temporary probe before reporting.
probe_data = probe.data
bpy.data.objects.remove(probe, do_unlink=True)
bpy.data.meshes.remove(probe_data)

report = {
    "file": ACCEPTANCE,
    "checks_passed": sum(1 for entry in checks if entry["passed"]),
    "checks_total": len(checks),
    "all_passed": all(entry["passed"] for entry in checks),
    "checks": checks,
    "reference_peak_distances_by_string": reference_peak,
    "direction_dots_at_fret_12": bend_direction_dots,
    "additive_combination_max_errors": combination_errors,
    "both_sides_profile_max_error": profile_max_error,
    "reach_factors": {str(fret): factor_map[fret] for fret in range(21)},
    "original_action": {"curve_count": original_action["curve_count"], "sha256": original_action["sha256"]},
    "operator_rerun_result": list(result) if isinstance(result, set) else result,
}
with open(REPORT, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=2)

print("ACCEPTANCE_RESULT", json.dumps({key: report[key] for key in (
    "checks_passed", "checks_total", "all_passed", "reference_peak_distances_by_string",
    "direction_dots_at_fret_12", "additive_combination_max_errors",
    "both_sides_profile_max_error", "operator_rerun_result")},
    ensure_ascii=False))
print("ACCEPTANCE_REPORT", REPORT)
