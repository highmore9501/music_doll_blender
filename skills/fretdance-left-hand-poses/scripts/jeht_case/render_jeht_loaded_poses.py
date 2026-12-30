import bpy
import os
import sys
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
pose_spec = argv[0]
OUTDIR = argv[1]
RES = int(argv[2]) if len(argv) > 2 else 760
VIEW_SPEC = argv[3].split(",") if len(argv) > 3 else [
    "front", "top", "side", "wide"
]
os.makedirs(OUTDIR, exist_ok=True)
state_values = {
    "NORMAL": "Normal",
    "OUTER": "Outer",
    "INNER": "Inner",
    "BARRE": "Barre",
}
scene = bpy.context.scene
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
cam_data = bpy.data.cameras.new("JehtLoadedPreviewCam")
cam_obj = bpy.data.objects.new("JehtLoadedPreviewCam", cam_data)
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
    scene.fret_dance_left_hand_states = state_values[state]
    scene.fret_dance_right_hand_states = "low"
    operator_result = bpy.ops.music_doll.fret_dance_load_state()
    if operator_result != {"FINISHED"}:
        raise RuntimeError(f"Load failed for {key}: {operator_result}")
    bpy.context.view_layer.update()
    hand = bpy.data.objects["H_L_Jeht"].matrix_world.translation.copy()
    print("LOADED", key, "HAND", [round(value, 2) for value in hand])
    views = {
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
        location, target, lens = views[view_name]
        look_at(cam_obj, location, target)
        cam_data.lens = lens
        scene.render.filepath = os.path.join(
            OUTDIR, f"{key}_{view_name}.png"
        )
        bpy.ops.render.render(write_still=True)
    print("RENDERED", key)
print("DONE")
