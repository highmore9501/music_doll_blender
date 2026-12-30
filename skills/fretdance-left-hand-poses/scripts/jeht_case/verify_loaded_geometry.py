import bpy, json, math
from mathutils import Vector
scene = bpy.context.scene
arm = bpy.data.objects["Jeht_Jeht"]
stored = json.loads(arm["fret_dance_controller_data"])
poses = [("P0","NORMAL"),("P0","OUTER"),("P0","BARRE"),("P1","NORMAL"),("P1","INNER"),("P1","BARRE"),("P2","NORMAL"),("P2","OUTER"),("P2","BARRE"),("P3","NORMAL"),("P3","INNER"),("P3","BARRE"),("P4","NORMAL")]
state_value = {"NORMAL":"Normal","OUTER":"Outer","INNER":"Inner","BARRE":"Barre"}

def bworld(bone_name, part):
    pose_bone = arm.pose.bones[bone_name]
    return arm.matrix_world @ (pose_bone.head if part == "head" else pose_bone.tail)

def wall(name):
    return bpy.data.objects[name + "_Jeht"].matrix_world.translation.copy()

def bearing(first, second):
    return math.degrees(math.acos(max(-1.0, min(1.0, first.normalized().dot(second.normalized())))))

for position, state in poses:
    scene.fret_dance_base_positions = position
    scene.fret_dance_left_hand_states = state_value[state]
    scene.fret_dance_right_hand_states = "low"
    result = bpy.ops.music_doll.fret_dance_load_state()
    if result != {"FINISHED"}:
        raise RuntimeError((position, state, result))
    bpy.context.view_layer.update()
    scene.frame_set(scene.frame_current)
    bpy.context.view_layer.update()
    shoulder = bworld("MCH_腕.L", "head")
    elbow = bworld("MCH_ひじ.L", "head")
    wrist = bworld("MCH_ひじ.L", "tail")
    hand_head = bworld("手首.L", "head")
    hand_tail = bworld("手首.L", "tail")
    hand_dir = (hand_tail - hand_head).normalized()
    visible_forearm = (wrist - elbow).normalized()
    mch_forearm = (wrist - shoulder)
    upper_len = (elbow - shoulder).length
    fore_len = (wrist - elbow).length
    axis_vec = wrist - shoulder
    distance = axis_vec.length
    axis_unit = axis_vec.normalized()
    center_distance = (upper_len**2 - fore_len**2 + distance**2)/(2*distance)
    center = shoulder + axis_unit*center_distance
    radius = math.sqrt(max(0.0, upper_len**2 - center_distance**2))
    hand_perp = hand_dir - axis_unit*hand_dir.dot(axis_unit)
    opt_dir = -hand_perp.normalized()
    opt_elbow = center + opt_dir*radius
    opt_forearm = (wrist - opt_elbow).normalized()
    actual_pole_dir = (elbow - center).normalized()
    inverse_hand = bpy.data.objects["H_L_Jeht"].matrix_world.inverted()
    targets = {finger: inverse_hand @ wall(finger + "_L") for finger in ["I", "P"]}
    mcps = {finger: inverse_hand @ bworld(prefix, "head") for finger, prefix in [("I","人指１.L"),("P","小指１.L")]}
    target_line = targets["P"] - targets["I"]
    mcp_line = mcps["P"] - mcps["I"]
    print("LOAD_GEOM", position, state, f"forearm_hand={bearing(visible_forearm, hand_dir):.2f}", f"optimal={bearing(opt_forearm, hand_dir):.2f}", f"pole_dir_err={bearing(actual_pole_dir, opt_dir):.2f}", f"mcp_ctrl={bearing(target_line, mcp_line):.2f}", f"hp_elbow_err={(elbow-opt_elbow).length:.3f}")
