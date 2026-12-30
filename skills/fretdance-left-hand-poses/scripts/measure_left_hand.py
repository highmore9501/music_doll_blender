"""Measure FretDance left-hand poses through the real Load State path.

Run inside Blender, not with the system Python:

    blender -b file.blend --python measure_left_hand.py -- \
        --armature Jeht_Jeht --suffix Jeht

The script does not save the .blend file. It sets the scene's FretDance state
properties, calls Load State, forces a frame evaluation, and reports geometry
for every selected pose. Bones and controller prefixes are CLI options because
the names differ between performers.
"""

import argparse
import json
import math
import sys

import bpy
from mathutils import Quaternion, Vector


DEFAULT_POSES = (
    "P0:NORMAL,P0:OUTER,P0:BARRE,"
    "P1:NORMAL,P1:INNER,P1:BARRE,"
    "P2:NORMAL,P2:OUTER,P2:BARRE,"
    "P3:NORMAL,P3:INNER,P3:BARRE,"
    "P4:NORMAL"
)
STATE_VALUES = {
    "NORMAL": "Normal",
    "OUTER": "Outer",
    "INNER": "Inner",
    "BARRE": "Barre",
}


def parse_arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(
        description="Measure FretDance left-hand poses after Load State."
    )
    parser.add_argument("--armature", help="Armature object; defaults to scene.md_target_skeleton.")
    parser.add_argument("--suffix", help="Controller suffix; defaults to the armature name's last part.")
    parser.add_argument("--poses", default=DEFAULT_POSES, help="Comma list like P1:NORMAL,P2:OUTER.")
    parser.add_argument("--right-state", default="low", help="Right-hand state loaded alongside each left pose.")
    parser.add_argument("--no-load", action="store_true", help="Measure current controllers without calling Load State.")
    parser.add_argument("--json", help="Write all measurements to this JSON path.")
    parser.add_argument("--shoulder-bone", default="MCH_腕.L")
    parser.add_argument("--elbow-bone", default="MCH_ひじ.L")
    parser.add_argument("--hand-bone", default="手首.L")
    parser.add_argument("--visible-forearm-bone", default="ひじ.L")
    parser.add_argument("--index-mcp-bone", default="人指１.L")
    parser.add_argument("--pinky-mcp-bone", default="小指１.L")
    return parser.parse_args(argv)


def angle_degrees(first_vector, second_vector):
    if first_vector.length == 0.0 or second_vector.length == 0.0:
        return float("nan")
    cosine = first_vector.normalized().dot(second_vector.normalized())
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def rounded_vector(vector):
    return [round(component, 4) for component in vector]


def find_armature(scene, requested_name):
    if requested_name:
        armature = bpy.data.objects.get(requested_name)
        if armature is None or armature.type != "ARMATURE":
            raise RuntimeError(f"Armature not found: {requested_name}")
        return armature
    target = getattr(scene, "md_target_skeleton", None)
    if target is not None and getattr(target, "type", None) == "ARMATURE":
        return target
    armatures = [obj for obj in scene.objects if obj.type == "ARMATURE"]
    if len(armatures) == 1:
        return armatures[0]
    raise RuntimeError("Cannot infer the armature; pass --armature.")


def infer_suffix(armature_name):
    return armature_name.rsplit("_", 1)[-1]


def load_pose(scene, position, state, right_state):
    if state not in STATE_VALUES:
        raise RuntimeError(f"Unknown hand state in pose list: {state}")
    scene.fret_dance_base_positions = position
    scene.fret_dance_left_hand_states = STATE_VALUES[state]
    scene.fret_dance_right_hand_states = right_state
    result = bpy.ops.music_doll.fret_dance_load_state()
    if result != {"FINISHED"}:
        raise RuntimeError(f"Load State failed for {position}/{state}: {result}")


def pose_bone_world(armature, bone_name, end):
    pose_bone = armature.pose.bones.get(bone_name)
    if pose_bone is None:
        raise RuntimeError(f"Missing pose bone: {bone_name}")
    point = pose_bone.head if end == "head" else pose_bone.tail
    return armature.matrix_world @ point


def pose_bone_direction(armature, bone_name):
    pose_bone = armature.pose.bones.get(bone_name)
    if pose_bone is None:
        return None
    direction = armature.matrix_world.to_3x3() @ (pose_bone.tail - pose_bone.head)
    return direction.normalized() if direction.length > 0.0 else vector_origin()


def vector_origin():
    return Vector((0.0, 0.0, 0.0))


def measure_current_pose(scene, armature, suffix, arguments):
    hand_controller = bpy.data.objects.get("H_L_" + suffix)
    index_controller = bpy.data.objects.get("I_L_" + suffix)
    pinky_controller = bpy.data.objects.get("P_L_" + suffix)
    if hand_controller is None or index_controller is None or pinky_controller is None:
        raise RuntimeError("One of H_L, I_L, P_L is missing for suffix " + suffix)

    inverse_hand = hand_controller.matrix_world.inverted()
    index_mcp = pose_bone_world(armature, arguments.index_mcp_bone, "head")
    pinky_mcp = pose_bone_world(armature, arguments.pinky_mcp_bone, "head")
    controller_line = inverse_hand @ pinky_controller.matrix_world.translation - inverse_hand @ index_controller.matrix_world.translation
    knuckle_line = inverse_hand @ pinky_mcp - inverse_hand @ index_mcp

    shoulder = pose_bone_world(armature, arguments.shoulder_bone, "head")
    elbow = pose_bone_world(armature, arguments.elbow_bone, "head")
    wrist = pose_bone_world(armature, arguments.elbow_bone, "tail")
    hand_direction = pose_bone_direction(armature, arguments.hand_bone)
    forearm_mch_direction = (wrist - elbow).normalized()

    upper_length = (elbow - shoulder).length
    forearm_length = (wrist - elbow).length
    axis_vector = wrist - shoulder
    axis_distance = axis_vector.length
    if axis_distance <= 1e-8:
        raise RuntimeError("Shoulder and wrist are coincident; cannot solve the elbow circle.")
    axis_direction = axis_vector.normalized()
    center_distance = (
        upper_length * upper_length
        - forearm_length * forearm_length
        + axis_distance * axis_distance
    ) / (2.0 * axis_distance)
    circle_center = shoulder + axis_direction * center_distance
    circle_radius = math.sqrt(max(
        0.0, upper_length * upper_length - center_distance * center_distance
    ))
    hand_perpendicular = (
        hand_direction - axis_direction * hand_direction.dot(axis_direction)
    )
    if hand_perpendicular.length <= 1e-6:
        optimal_direction = None
        optimal_elbow = None
        optimal_angle = float("nan")
        optimal_forearm_deviation = float("nan")
        hp_error = float("nan")
    else:
        optimal_direction = -hand_perpendicular.normalized()
        optimal_elbow = circle_center + optimal_direction * circle_radius
        optimal_forearm_direction = (wrist - optimal_elbow).normalized()
        optimal_angle = angle_degrees(optimal_forearm_direction, hand_direction)
        actual_elbow_direction = (elbow - circle_center)
        optimal_forearm_deviation = angle_degrees(actual_elbow_direction, optimal_direction)
        hp_error = (elbow - optimal_elbow).length

    visible_forearm_direction = pose_bone_direction(
        armature, arguments.visible_forearm_bone
    )
    visible_forearm_vs_hand = (
        angle_degrees(visible_forearm_direction, hand_direction)
        if visible_forearm_direction is not None else None
    )

    return {
        "mcp_vs_control_deg": angle_degrees(knuckle_line, controller_line),
        "mch_forearm_vs_hand_deg": angle_degrees(
            forearm_mch_direction, hand_direction
        ),
        "visible_forearm_vs_hand_deg": visible_forearm_vs_hand,
        "optimal_arm_vs_hand_deg": optimal_angle,
        "elbow_direction_vs_optimal_deg": optimal_forearm_deviation,
        "elbow_to_optimal_distance": hp_error,
        "shoulder": rounded_vector(shoulder),
        "elbow": rounded_vector(elbow),
        "wrist": rounded_vector(wrist),
        "circle_center": rounded_vector(circle_center),
        "circle_radius": round(circle_radius, 4),
        "hand_direction": rounded_vector(hand_direction),
        "optimal_direction": (
            rounded_vector(optimal_direction)
            if optimal_direction is not None else None
        ),
        "optimal_elbow": (
            rounded_vector(optimal_elbow) if optimal_elbow is not None else None
        ),
    }


def measure_loaded_pose(scene, armature, suffix, position, state, stored_data, arguments):
    stored_entry = stored_data["left_hand"][position][state]
    if not arguments.no_load:
        load_pose(scene, position, state, arguments.right_state)
    bpy.context.view_layer.update()
    scene.frame_set(scene.frame_current)
    bpy.context.view_layer.update()

    hand_controller = bpy.data.objects["H_L_" + suffix]
    stored_location = Vector(stored_entry["H_L"]["location"])
    stored_rotation = Quaternion(stored_entry["H_L"]["rotation"])
    location_error = (hand_controller.location - stored_location).length
    rotation_error = max(
        abs(actual - expected)
        for actual, expected in zip(
            hand_controller.rotation_quaternion, stored_rotation
        )
    )
    metrics = measure_current_pose(scene, armature, suffix, arguments)
    metrics.update({
        "pose": position + ":" + state,
        "h_l_in_memory_location_error": location_error,
        "h_l_in_memory_rotation_error": rotation_error,
    })
    return metrics


def format_optional(value, digits):
    if value is None:
        return "unavailable"
    if isinstance(value, float) and math.isnan(value):
        return "undefined"
    return f"{value:.{digits}f}"


def main():
    arguments = parse_arguments()
    scene = bpy.context.scene
    armature = find_armature(scene, arguments.armature)
    suffix = arguments.suffix or infer_suffix(armature.name)
    stored_data = json.loads(armature["fret_dance_controller_data"])
    pose_pairs = []
    for token in arguments.poses.split(","):
        token = token.strip()
        if not token:
            continue
        position, state = token.split(":", 1)
        pose_pairs.append((position, state.upper()))

    measured = []
    for position, state in pose_pairs:
        metrics = measure_loaded_pose(
            scene, armature, suffix, position, state, stored_data, arguments
        )
        measured.append(metrics)
        print(
            "MEASURE", position, state,
            "mcp_vs_control=" + f"{metrics['mcp_vs_control_deg']:.2f}",
            "mch_forearm_vs_hand=" + f"{metrics['mch_forearm_vs_hand_deg']:.2f}",
            "visible_forearm_vs_hand=" + format_optional(
                metrics["visible_forearm_vs_hand_deg"], 2
            ),
            "optimal_arm_vs_hand=" + format_optional(
                metrics["optimal_arm_vs_hand_deg"], 2
            ),
            "elbow_direction_vs_optimal=" + format_optional(
                metrics["elbow_direction_vs_optimal_deg"], 2
            ),
            "elbow_to_optimal=" + format_optional(
                metrics["elbow_to_optimal_distance"], 4
            ),
            "h_l_location_error=" + f"{metrics['h_l_in_memory_location_error']:.6f}",
            "h_l_rotation_error=" + f"{metrics['h_l_in_memory_rotation_error']:.6f}",
        )
        if metrics["h_l_in_memory_location_error"] > 1e-4 or metrics["h_l_in_memory_rotation_error"] > 1e-4:
            print(
                "WARNING", position, state,
                "H_L does not match stored data after Load + frame update; "
                "check Action/NLA/driver overrides before trusting these measurements."
            )

    if arguments.json:
        with open(arguments.json, "w", encoding="utf-8") as handle:
            json.dump(measured, handle, ensure_ascii=False, indent=1)
    print("DONE measured=" + str(len(measured)) + " json=" + str(arguments.json))


if __name__ == "__main__":
    main()
