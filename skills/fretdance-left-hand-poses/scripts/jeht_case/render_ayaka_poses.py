import bpy
import json
import os
import sys
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
pose_spec = argv[0] if len(argv) > 0 else "P0_NORMAL"
OUTDIR = argv[1] if len(argv) > 1 else r"H:\music_doll_blender\temp\jeht_rig_audit_20261231\hand_pose_work\renders_ayaka"
RES = int(argv[2]) if len(argv) > 2 else 760
VIEW_SPEC = argv[3].split(",") if len(argv) > 3 else [
    "front", "top", "side", "wide"
]
os.makedirs(OUTDIR, exist_ok=True)

STATE_VALUES = {
    "NORMAL": "Normal",
    "OUTER": "Outer",
    "INNER": "Inner",
    "BARRE": "Barre",
}
scene = bpy.context.scene
armature = scene.md_target_skeleton
stored_data = json.loads(armature["fret_dance_controller_data"])
# The reference file still has animation actions on the hand controllers.
# A frame update / render re-evaluates those actions and overwrites Load State
# unless their action is detached for this inspection session.
left_controller_names = [
    "H_L_Ayaka", "HP_L_Ayaka", "T_L_Ayaka", "I_L_Ayaka",
    "M_L_Ayaka", "R_L_Ayaka", "P_L_Ayaka",
]
for controller_name in left_controller_names:
    controller = bpy.data.objects[controller_name]
    animation_data = controller.animation_data
    if animation_data is not None:
        animation_data.action = None
        for nla_track in animation_data.nla_tracks:
            nla_track.mute = True
scene.render.engine = "BLENDER_WORKBENCH"
scene.render.resolution_x = RES
scene.render.resolution_y = RES
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
shading = scene.display.shading
shading.light = "STUDIO"
shading.studio_light = "paint.sl"
shading.color_type = "MATERIAL"
shading.show_shadows = True
shading.show_cavity = True
shading.cavity_type = "BOTH"
shading.curvature_ridge_factor = 1.5
shading.curvature_valley_factor = 1.5
shading.show_specular_highlight = True
shading.background_type = "VIEWPORT"
shading.background_color = (0.35, 0.35, 0.38)
scene.display.render_aa = "8"
scene.view_settings.view_transform = "Standard"
for material in bpy.data.materials:
    try:
        material.diffuse_color = (0.72, 0.68, 0.62, 1.0)
    except Exception:
        pass

cam_data = bpy.data.cameras.new("AyakaPreviewCam")
cam_obj = bpy.data.objects.new("AyakaPreviewCam", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj


def look_at(cam, location, target):
    cam.location = Vector(location)
    direction = Vector(target) - Vector(location)
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


poses = [item for item in pose_spec.split(",") if item]
for key in poses:
    position, state = key.split("_")
    scene.fret_dance_base_positions = position
    scene.fret_dance_left_hand_states = STATE_VALUES[state]
    scene.fret_dance_right_hand_states = "low"
    operator_result = bpy.ops.music_doll.fret_dance_load_state()
    if operator_result != {"FINISHED"}:
        raise RuntimeError(f"Load failed for {key}: {operator_result}")
    bpy.context.view_layer.update()
    # Force a real animation evaluation. With the actions detached above, the
    # loaded poses must survive this step.
    scene.frame_set(scene.frame_current)
    bpy.context.view_layer.update()
    stored_entry = stored_data["left_hand"][position][state]
    for controller_name in left_controller_names:
        controller = bpy.data.objects[controller_name]
        short_name = controller_name[:-6]
        expected_location = stored_entry[short_name]["location"]
        expected_rotation = stored_entry[short_name]["rotation"]
        if any(
            abs(controller.location[index] - expected_location[index]) > 1e-5
            for index in range(3)
        ):
            raise RuntimeError(
                f"Loaded location overwritten: {key}/{short_name}"
            )
        if any(
            abs(controller.rotation_quaternion[index] - expected_rotation[index]) > 1e-5
            for index in range(4)
        ):
            raise RuntimeError(
                f"Loaded rotation overwritten: {key}/{short_name}"
            )
    hand = bpy.data.objects["H_L_Ayaka"].matrix_world.translation.copy()
    print("LOADED_VERIFIED", key, "HAND", [round(value, 2) for value in hand])
    all_views = {
        "front": (
            (hand.x + 14, hand.y - 85, hand.z + 12),
            (hand.x, hand.y - 10, hand.z + 4),
            75,
        ),
        "top": (
            (hand.x + 20, hand.y - 40, hand.z + 75),
            (hand.x - 2, hand.y - 12, hand.z + 4),
            75,
        ),
        "side": (
            (hand.x + 95, hand.y - 35, hand.z + 12),
            (hand.x, hand.y - 12, hand.z + 4),
            75,
        ),
        "wide": (
            (hand.x + 35, hand.y - 120, hand.z + 20),
            (hand.x - 8, hand.y - 10, hand.z - 2),
            65,
        ),
    }
    for view_name in VIEW_SPEC:
        location, target, lens = all_views[view_name]
        look_at(cam_obj, location, target)
        cam_data.lens = lens
        scene.render.filepath = os.path.join(
            OUTDIR, f"{key}_{view_name}.png"
        )
        bpy.ops.render.render(write_still=True)
    print("RENDERED", key)
print("DONE")
