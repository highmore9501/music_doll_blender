import bpy
from mathutils import Vector
scene = bpy.context.scene
arm = bpy.data.objects["Jeht_Jeht"]
poses = [("P0","NORMAL"),("P0","OUTER"),("P0","BARRE"),("P1","NORMAL"),("P1","INNER"),("P1","BARRE"),("P2","NORMAL"),("P2","OUTER"),("P2","BARRE"),("P3","NORMAL"),("P3","INNER"),("P3","BARRE"),("P4","NORMAL")]
values = {"NORMAL":"Normal","OUTER":"Outer","INNER":"Inner","BARRE":"Barre"}
arms = [("I",["人指１.L","人指２.L","人指３.L"],"I_L_Jeht"),("M",["中指１.L","中指２.L","中指３.L"],"M_L_Jeht"),("R",["薬指１.L","薬指２.L","薬指３.L"],"R_L_Jeht"),("P",["小指１.L","小指２.L","小指３.L"],"P_L_Jeht"),("T",["親指０.L","親指１.L","親指２.L"],"T_L_Jeht")]
for position, state in poses:
    scene.fret_dance_base_positions = position
    scene.fret_dance_left_hand_states = values[state]
    scene.fret_dance_right_hand_states = "low"
    result = bpy.ops.music_doll.fret_dance_load_state()
    bpy.context.view_layer.update()
    if result != {"FINISHED"}:
        print("LOADFAILED", position, state, result)
        continue
    parts = []
    worst_error = 0.0
    for label, bones, target in arms:
        chain_len = sum(arm.data.bones[name].length for name in bones)
        tip = arm.matrix_world @ arm.pose.bones[bones[-1]].tail
        target_point = bpy.data.objects[target].matrix_world.translation
        error = (tip - target_point).length
        worst_error = max(worst_error, error)
        root = arm.matrix_world @ arm.pose.bones[bones[0]].head
        fraction = (target_point - root).length / chain_len
        parts.append(f"{label}:{fraction:.3f}/{error:.3f}")
    wrist = arm.matrix_world @ arm.pose.bones["手首.L"].head
    wrist_error = (wrist - bpy.data.objects["H_L_Jeht"].matrix_world.translation).length
    print("LOADMEASURE", position, state, " ".join(parts), f"wrist={wrist_error:.3f}", f"worst={worst_error:.3f}")
