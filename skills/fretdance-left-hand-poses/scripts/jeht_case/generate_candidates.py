import bpy, json, math, sys, os
from mathutils import Vector, Quaternion, Matrix

W = r"H:\music_doll_blender\temp\jeht_rig_audit_20261231\hand_pose_work"
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
OUT = argv[0] if len(argv) > 0 else os.path.join(W, 'candidates_v1.json')
PARAMS = argv[1] if len(argv) > 1 else ''   # optional json param file

arm = bpy.data.objects['Jeht_Jeht']
newdata = json.loads(arm['fret_dance_controller_data'])
old = json.load(open(r'G:\fretDance_rust\asset\controller_infos\Jeht.json', encoding='utf-8'))
root = bpy.data.objects['controller_root_offset_Jeht']
P = root.matrix_world.copy()
Pq = P.to_quaternion()
S = (bpy.data.objects['Jeht_Jeht'].matrix_world @ bpy.data.objects['Jeht_Jeht'].data.bones['腕.L'].head_local)  # shoulder joint
print("SHOULDER", [round(x,3) for x in S])

STATE_MAP = {
    'NORMAL': ('NORMAL', 'NORMAL_LEFT_HAND_POSITIONS'),
    'OUTER': ('OUTER', 'OUTER_LEFT_HAND_POSITIONS'),
    'INNER': ('INNER', 'INNER_LEFT_HAND_POSITIONS'),
    'BARRE': ('BARRE', 'BARRE_LEFT_HAND_POSITIONS'),
}
# direction for elbow pole (world), calibrated from user's P0 values
ELBOW_DIRS = {
    'NORMAL': Vector((0.948, 0.114, -0.288)),
    'OUTER': Vector((0.71, 0.39, -0.59)),
    'BARRE': Vector((0.994, -0.03, -0.104)),
    'INNER': Vector((0.90, 0.15, -0.35)),
}
POLE_DIST = 80.0
if PARAMS and os.path.exists(PARAMS):
    params = json.load(open(PARAMS, encoding='utf-8'))
else:
    params = {}
GLOBAL = params.get('_global', {})
ORIENT_MODE = GLOBAL.get('orientation', 'delta')  # delta | p0 | p0x
INNER_FROM = GLOBAL.get('inner_from', 'NORMAL')
P0_WORLD_Q = {}
P0_PALM_WORLD = {}
P0_TARGET_CENTROID = {}
for _state in ['NORMAL','OUTER','BARRE','INNER']:
    _src = _state
    if _state == 'INNER':
        _src = INNER_FROM
    _p0 = newdata['left_hand']['P0'].get(_src)
    if _p0 is not None:
        P0_WORLD_Q[_state] = Pq @ Quaternion(_p0['H_L']['rotation'])
        P0_PALM_WORLD[_state] = P @ Vector(_p0['H_L']['location'])
        _centroid = Vector((0.0, 0.0, 0.0))
        _p0_hand_q = Quaternion(_p0['H_L']['rotation'])
        _p0_hand_p = Vector(_p0['H_L']['location'])
        for _finger in ['I_L','M_L','R_L','P_L']:
            _centroid += P @ (_p0_hand_p + _p0_hand_q @ Vector(_p0[_finger]['location']))
        P0_TARGET_CENTROID[_state] = _centroid / 4.0

# rotation correction derived from user's P0: world delta new = D_state @ old
deltas = {}
for state, (newkey, oldkey) in STATE_MAP.items():
    oldp0 = old[oldkey].get('P0')
    newp0 = newdata['left_hand']['P0'].get(state)
    if oldp0 is None or newp0 is None:
        continue
    q_old_world = Pq @ Quaternion(oldp0['H_L']['rotation'])
    q_new_world = Pq @ Quaternion(newp0['H_L']['rotation'])
    D = q_new_world @ q_old_world.inverted()
    deltas[state] = D
    axis, ang = D.to_axis_angle()
    print("DELTA", state, "axis", [round(x,4) for x in axis], "angle_deg", round(math.degrees(ang),3))
# INNER has no P0 sample; start from NORMAL's correction until tuned separately
if 'INNER' not in deltas and 'NORMAL' in deltas:
    deltas['INNER'] = deltas['NORMAL']

VALID = [
    ('P0','NORMAL'),('P0','OUTER'),('P0','BARRE'),
    ('P1','NORMAL'),('P1','INNER'),('P1','BARRE'),
    ('P2','NORMAL'),('P2','OUTER'),('P2','BARRE'),
    ('P3','NORMAL'),('P3','INNER'),('P3','BARRE'),
    ('P4','NORMAL'),
]
out = {'left_hand': {}, 'right_hand': newdata.get('right_hand', {}), 'instruments': newdata.get('instruments',0), 'use_vibrato_bar': newdata.get('use_vibrato_bar',False)}

for pos, state in VALID:
    oldkey = STATE_MAP[state][1]
    ref = old.get(oldkey, {}).get(pos)
    if ref is None:
        print("SKIP missing ref", pos, state)
        continue
    if pos == 'P0':
        # keep user's existing P0 exactly
        out['left_hand'].setdefault(pos, {})[state] = newdata['left_hand'][pos][state]
        continue
    key = f"{pos}_{state}"
    prm = params.get(key, {})
    q_old_local = Quaternion(ref['H_L']['rotation'])
    q_old_world = Pq @ q_old_local
    if ORIENT_MODE == 'p0':
        q_new_world = P0_WORLD_Q[prm.get('orient_from', state)].copy()
    elif ORIENT_MODE == 'blend_p0_delta':
        # slerp between P0 orientation and delta-transformed old orientation; t=1 means pure P0
        t = float(prm.get('p0_weight', GLOBAL.get('p0_weight', 0.5)))
        q_delta = deltas[state] @ q_old_world
        q_new_world = q_delta.slerp(P0_WORLD_Q[prm.get('orient_from', state)], t)
    else:
        D = deltas[state]
        if 'use_delta_from' in prm:
            D = deltas[prm['use_delta_from']]
        q_new_world = D @ q_old_world
    # Rotate the palm so the knuckle (MCP) line becomes parallel to the line
    # through the finger controllers. The finger controllers are re-solved
    # below so they still reach the same string/fret contact points.
    align_default = state in GLOBAL.get('align_mcp_states', [])
    if prm.get('align_mcp', align_default):
        target_points_world = {}
        for finger in ['I_L', 'M_L', 'R_L', 'P_L']:
            target_points_world[finger] = P @ (
                Vector(ref['H_L'].get('position', ref['H_L'].get('location')))
                + Quaternion(ref['H_L']['rotation']) @ Vector(ref[finger]['position'])
            )
        target_line_world = (
            target_points_world['P_L'] - target_points_world['I_L']
        )
        # MCP line measured in the H_L object's local frame on this rig.
        # It is rigidly carried by H_L, independent of finger curl.
        mcp_line_local = Vector((-1.23, -0.35, 6.22))
        mcp_line_world = q_new_world @ mcp_line_local
        align_quaternion = mcp_line_world.rotation_difference(target_line_world)
        if 'align_offset_deg' in prm or 'align_offset_deg' in GLOBAL:
            offset_deg = float(prm.get(
                'align_offset_deg', GLOBAL.get('align_offset_deg', 0.0)
            ))
            align_quaternion = Quaternion(
                target_line_world.normalized().cross(mcp_line_world.normalized()),
                math.radians(offset_deg),
            ) @ align_quaternion
        q_new_world = align_quaternion @ q_new_world
    if 'roll_deg' in prm:
        q_new_world = Quaternion((0,1,0), math.radians(prm['roll_deg'])) @ q_new_world
    if 'local_roll_deg' in prm:
        q_new_world = q_new_world @ Quaternion((0,1,0), math.radians(prm['local_roll_deg']))
    q_new_local = Pq.inverted() @ q_new_world
    hl_loc_local = Vector(prm.get('hl_loc', ref['H_L']['position']))
    palm_mode = prm.get('palm_placement', GLOBAL.get('palm_placement', 'reference'))
    if palm_mode == 'p0_offset':
        # Carry the user's P0 palm-to-fingertip relationship to this hand shape.
        # The fingers stay on the reference string/fret points; the palm goes to
        # the same natural offset from that fingertip group as in the matching P0.
        _use_state = prm.get('palm_state', prm.get('orient_from', state))
        _ref_hand_p = Vector(ref['H_L'].get('position', ref['H_L'].get('location')))
        _ref_hand_q = Quaternion(ref['H_L']['rotation'])
        _centroid = Vector((0.0, 0.0, 0.0))
        for _finger in ['I_L','M_L','R_L','P_L']:
            _centroid += P @ (_ref_hand_p + _ref_hand_q @ Vector(ref[_finger]['position']))
        _centroid /= 4.0
        # Carry the palm-to-fingertip-group offset in the palm's own frame, so
        # that rotating the palm also moves it around the fingertip group. That
        # keeps the finger controllers' local positions close to the P0 example
        # instead of rotating the fingertip pattern out of the hand's frame.
        _p0_offset_world = (
            P0_PALM_WORLD[_use_state] - P0_TARGET_CENTROID[_use_state]
        )
        _p0_offset_local = (
            P0_WORLD_Q[_use_state].inverted() @ _p0_offset_world
        )
        _palm_world = _centroid + q_new_world @ _p0_offset_local
        hl_loc_local = P.inverted() @ _palm_world
    if 'hl_world_offset' in prm:
        hl_world = P @ hl_loc_local + Vector(prm['hl_world_offset'])
        hl_loc_local = P.inverted() @ hl_world
    entry = {}
    entry['H_L'] = {'location': list(hl_loc_local), 'rotation': list(q_new_local)}
    # Fingers: keep their old world contact point. The controls are parented to
    # H_L, so if the palm moves, the finger local positions must absorb the
    # shift as well as the rotation change.
    R_old = q_old_world  # includes parent, but conjugation cancels parent: P^-1 R_new_local^-1 Pq Pq R_old_local = R_new_local^-1 R_old_local
    R_new = q_new_world
    q_old_local_only = q_old_local
    q_new_local_only = q_new_local
    hl_old_local = Vector(ref['H_L']['position'])
    for finger in ['T_L','I_L','M_L','R_L','P_L']:
        f_old = Vector(ref[finger]['position'])
        f_old_in_parent = hl_old_local + q_old_local_only @ f_old
        f_new = q_new_local_only.inverted() @ (f_old_in_parent - hl_loc_local)
        if finger == 'T_L' and prm.get('thumb_placement', GLOBAL.get('thumb_placement', 'reference')) == 'p0_offset':
            # The thumb is the one contact that is not on a string; keep the
            # user's P0 thumb position relative to the palm for the same hand shape.
            _p0_state = prm.get('palm_state', prm.get('orient_from', state))
            if _p0_state == 'INNER':
                _p0_state = INNER_FROM
            _p0_entry = newdata['left_hand']['P0'][_p0_state]
            _p0_thumb = Vector(_p0_entry['T_L']['location'])
            # Keep the thumb in the same place in the palm's local frame, so
            # it turns with the palm like the other finger controls do.
            f_new = _p0_thumb
        entry[finger] = {'location': list(f_new), 'rotation': [1.0, 0.0, 0.0, 0.0]}
    # HP_L pole
    e_dir = Vector(prm.get('elbow_dir', list(ELBOW_DIRS[state]))).normalized()
    e_dist = float(prm.get('elbow_dist', POLE_DIST))
    hp_world = S + e_dir * e_dist
    hp_local = P.inverted() @ hp_world
    entry['HP_L'] = {'location': list(hp_local), 'rotation': [0.7675590515136719, -0.6409782767295837, 0.0, 0.0]}
    out['left_hand'].setdefault(pos, {})[state] = entry
    print("BUILT", key, "HL_local", [round(x,3) for x in hl_loc_local], "q_new_world", [round(x,4) for x in q_new_world], "HP_local", [round(x,3) for x in hp_local])

json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print("WROTE", OUT)
