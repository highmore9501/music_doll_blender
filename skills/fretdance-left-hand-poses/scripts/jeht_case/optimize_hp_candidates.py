import bpy
import json
import math
import sys
from mathutils import Quaternion, Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
INPUT_PATH = argv[0]
OUTPUT_PATH = argv[1]
POLE_RADIUS = float(argv[2]) if len(argv) > 2 else 80.0

data = json.load(open(INPUT_PATH, encoding="utf-8"))
armature = bpy.data.objects["Jeht_Jeht"]
root = bpy.data.objects["controller_root_offset_Jeht"]
poses = [
    ("P1", "NORMAL"), ("P1", "INNER"), ("P1", "BARRE"),
    ("P2", "NORMAL"), ("P2", "OUTER"), ("P2", "BARRE"),
    ("P3", "NORMAL"), ("P3", "INNER"), ("P3", "BARRE"),
    ("P4", "NORMAL"),
]


def apply_entry(entry):
    for short_name in ["H_L", "HP_L", "T_L", "I_L", "M_L", "R_L", "P_L"]:
        controller = bpy.data.objects[short_name + "_Jeht"]
        controller.rotation_mode = "QUATERNION"
        controller.location = Vector(entry[short_name]["location"])
        controller.rotation_quaternion = Quaternion(entry[short_name]["rotation"])
    bpy.context.view_layer.update()


def angle_degrees(first, second):
    return math.degrees(math.acos(max(
        -1.0, min(1.0, first.normalized().dot(second.normalized()))
    )))


for position, state in poses:
    entry = data["left_hand"][position][state]
    apply_entry(entry)
    shoulder = armature.matrix_world @ armature.pose.bones["MCH_腕.L"].head
    elbow = armature.matrix_world @ armature.pose.bones["MCH_ひじ.L"].head
    wrist = armature.matrix_world @ armature.pose.bones["MCH_ひじ.L"].tail
    hand_pose_bone = armature.pose.bones["手首.L"]
    hand_direction = (
        armature.matrix_world.to_3x3()
        @ (hand_pose_bone.tail - hand_pose_bone.head)
    ).normalized()
    upper_length = (elbow - shoulder).length
    forearm_length = (wrist - elbow).length
    axis_vector = wrist - shoulder
    distance = axis_vector.length
    axis_unit = axis_vector.normalized()
    circle_center_distance = (
        upper_length * upper_length - forearm_length * forearm_length
        + distance * distance
    ) / (2.0 * distance)
    circle_center = shoulder + axis_unit * circle_center_distance
    circle_radius = math.sqrt(max(
        0.0, upper_length * upper_length - circle_center_distance ** 2
    ))
    hand_perpendicular = hand_direction - axis_unit * hand_direction.dot(axis_unit)
    if hand_perpendicular.length < 1e-6:
        raise RuntimeError(f"Hand direction parallel to arm axis: {position}/{state}")
    optimal_direction = -hand_perpendicular.normalized()
    desired_elbow = circle_center + optimal_direction * circle_radius
    desired_forearm = (wrist - desired_elbow).normalized()
    pole_world = circle_center + optimal_direction * POLE_RADIUS
    pole_local = root.matrix_world.inverted() @ pole_world
    entry["HP_L"]["location"] = list(pole_local)
    apply_entry(entry)
    actual_elbow = armature.matrix_world @ armature.pose.bones["MCH_ひじ.L"].head
    actual_forearm = (
        armature.matrix_world.to_3x3()
        @ (
            armature.pose.bones["MCH_ひじ.L"].tail
            - armature.pose.bones["MCH_ひじ.L"].head
        )
    ).normalized()
    print(
        "HP_OPT", position, state,
        "pole_local", [round(value, 3) for value in pole_local],
        "optimal_deg", round(angle_degrees(desired_forearm, hand_direction), 2),
        "actual_mch_deg", round(angle_degrees(actual_forearm, hand_direction), 2),
        "elbow_error", round((actual_elbow - desired_elbow).length, 4),
    )

json.dump(data, open(OUTPUT_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("WROTE", OUTPUT_PATH)
