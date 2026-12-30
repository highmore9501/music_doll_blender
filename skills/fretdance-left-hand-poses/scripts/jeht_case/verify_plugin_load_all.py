import bpy
import json
import math

scene = bpy.context.scene
armature = bpy.data.objects["Jeht_Jeht"]
stored_data = json.loads(armature["fret_dance_controller_data"])
poses = [
    ("P0", "NORMAL"), ("P0", "OUTER"), ("P0", "BARRE"),
    ("P1", "NORMAL"), ("P1", "INNER"), ("P1", "BARRE"),
    ("P2", "NORMAL"), ("P2", "OUTER"), ("P2", "BARRE"),
    ("P3", "NORMAL"), ("P3", "INNER"), ("P3", "BARRE"),
    ("P4", "NORMAL"),
]
state_values = {
    "NORMAL": "Normal", "OUTER": "Outer",
    "INNER": "Inner", "BARRE": "Barre",
}
controller_names = ["H_L", "HP_L", "T_L", "I_L", "M_L", "R_L", "P_L"]
worst_location_difference = 0.0
worst_rotation_difference = 0.0
verified_pose_count = 0

for position, state in poses:
    scene.fret_dance_base_positions = position
    scene.fret_dance_left_hand_states = state_values[state]
    scene.fret_dance_right_hand_states = "low"
    result = bpy.ops.music_doll.fret_dance_load_state()
    if result != {"FINISHED"}:
        raise RuntimeError(f"Load failed for {position}/{state}: {result}")
    bpy.context.view_layer.update()
    scene.frame_set(scene.frame_current)
    bpy.context.view_layer.update()
    stored_entry = stored_data["left_hand"][position][state]
    for short_name in controller_names:
        controller = bpy.data.objects[short_name + "_Jeht"]
        expected_location = stored_entry[short_name]["location"]
        expected_rotation = stored_entry[short_name]["rotation"]
        actual_rotation = (
            list(controller.rotation_quaternion)
            if controller.rotation_mode == "QUATERNION"
            else list(controller.rotation_euler.to_quaternion())
        )
        for index in range(3):
            worst_location_difference = max(
                worst_location_difference,
                abs(controller.location[index] - expected_location[index]),
            )
        for index in range(4):
            worst_rotation_difference = max(
                worst_rotation_difference,
                abs(abs(actual_rotation[index]) - abs(expected_rotation[index])),
            )
    verified_pose_count += 1

print(
    "PLUGIN_VERIFIED",
    json.dumps({
        "verified_pose_count": verified_pose_count,
        "checked_controller_count_per_pose": len(controller_names),
        "worst_location_difference": worst_location_difference,
        "worst_rotation_difference": worst_rotation_difference,
        "scene_state_after_loads": {
            "base": scene.fret_dance_base_positions,
            "left": scene.fret_dance_left_hand_states,
            "right": scene.fret_dance_right_hand_states,
        },
    }),
)
