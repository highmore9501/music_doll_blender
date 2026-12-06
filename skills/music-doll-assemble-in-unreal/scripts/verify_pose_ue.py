"""Evaluate the performer Control Rig offline with a control pose and dump bone geometry (step 2).

Pairs with ``dump_pose_blender.py``: it applies the *same* control local transforms and writes the same
kind of geometry (bone joints + joint-to-child directions), so ``compare_pose.py`` can diff the two.

Why offline instead of Sequencer: with ``-nullrhi`` the level sequence API does not give back a usable
time, so nothing ever gets posed. Constructing a rig instance and executing its events directly works.

Two details that cost hours if missed:

* the solve event is called ``"Forwards Solve"`` (with a space). ``"Update"`` runs nothing, and the
  symptom is "Unreal ignores every control".
* write controls with the six-argument ``set_local_transform(key, t, bInitial, bAffectChildren,
  bSetupUndo, bForce)``; ``set_global_transform(..., bInitial=True)`` silently does nothing for
  controls that hang under another control.

Run through the editor job runner (``ue_job.ps1``); it prints its result as JSON.
"""

import json

import unreal

# ---------------------------------------------------------------- CONFIG
RIG_PATH = "/Game/MyCharacters/米提亚/米提亚_body_CtrlRig"
POSE_FILE = r"D:\kr_import\pose\pose.json"      # the "ue_pose" block of dump_pose_blender.py
OUT_FILE = r"D:\kr_import\pose\out.json"
ACTOR_LABEL = "米提亚_Body"                       # any level actor; only used as the new object's outer
# ---------------------------------------------------------------- CONFIG

with open(POSE_FILE, encoding="utf-8") as handle:
    payload = json.load(handle)
pose_controls = payload.get("controls") or payload.get("ue_pose") or payload

report = {"rig": RIG_PATH}
rig = unreal.EditorAssetLibrary.load_asset(RIG_PATH)

body = None
for actor in unreal.EditorLevelLibrary.get_all_level_actors():
    if str(actor.get_actor_label()) == ACTOR_LABEL:
        body = actor

instance = unreal.new_object(rig.generated_class(), outer=body)
hierarchy = instance.get_hierarchy()
instance.execute("Construction")
report["bones_after_construction"] = len(hierarchy.get_bones())
report["supported_events"] = [str(name) for name in (instance.get_supported_events() or [])]


def element_key(control_type, name):
    key = unreal.RigElementKey()
    key.set_editor_property("type", control_type)
    key.set_editor_property("name", name)
    return key


def make_transform(entry):
    location = entry.get("local_location") or entry.get("location") or [0.0, 0.0, 0.0]
    rotation = entry.get("local_rotation") or entry.get("rotation") or [0.0, 0.0, 0.0, 1.0]
    transform = unreal.Transform()
    transform.set_editor_property("translation", unreal.Vector(location[0], location[1], location[2]))
    quaternion = unreal.Quat()
    quaternion.set_editor_property("x", rotation[0])
    quaternion.set_editor_property("y", rotation[1])
    quaternion.set_editor_property("z", rotation[2])
    quaternion.set_editor_property("w", rotation[3])
    transform.set_editor_property("rotation", quaternion)
    transform.set_editor_property("scale3d", unreal.Vector(1.0, 1.0, 1.0))
    return transform


applied = []
missing = []
for control_name, entry in pose_controls.items():
    key = element_key(unreal.RigElementType.CONTROL, control_name)
    if not hierarchy.contains(key):
        missing.append(control_name)
        continue
    try:
        transform = make_transform(entry)
        # Current transform only. Writing bInitial=True would rewrite what the IK nodes treat as the
        # rest pose (several of them read the control's initial transform as a reference), and the
        # solve then reproduces a different arm configuration.
        hierarchy.set_local_transform(key, transform, False, True, False, False)
        applied.append(control_name)
    except Exception as error:
        missing.append(control_name + ": " + str(error)[:80])
report["applied"] = len(applied)
report["missing"] = missing

instance.execute("Forwards Solve")

bones = {}
parents = {}
for key in hierarchy.get_all_keys():
    if key.type != unreal.RigElementType.BONE:
        continue
    name = str(key.name)
    transform = hierarchy.get_global_transform(key)
    bones[name] = [round(float(transform.translation.x), 3), round(float(transform.translation.y), 3),
                   round(float(transform.translation.z), 3)]
    try:
        parent = hierarchy.get_first_parent(key)
        parents[name] = str(parent.name) if parent else None
    except Exception:
        parents[name] = None

children = {}
for bone_name, parent_name in parents.items():
    if parent_name:
        children.setdefault(parent_name, []).append(bone_name)

directions = {}
for bone_name, head in bones.items():
    for child_name in children.get(bone_name, []):
        child_head = bones.get(child_name)
        if not child_head:
            continue
        delta = [child_head[index] - head[index] for index in range(3)]
        length = sum(component * component for component in delta) ** 0.5
        if length < 1e-6:
            continue
        directions.setdefault(bone_name, {})[child_name] = [round(component / length, 4)
                                                            for component in delta]

controls_global = {}
for key in hierarchy.get_all_keys():
    if key.type != unreal.RigElementType.CONTROL:
        continue
    transform = hierarchy.get_global_transform(key)
    controls_global[str(key.name)] = [round(float(transform.translation.x), 3),
                                      round(float(transform.translation.y), 3),
                                      round(float(transform.translation.z), 3)]

report["bones"] = bones
report["directions"] = directions
report["parents"] = parents
report["controls_global"] = controls_global
report["ok"] = True

with open(OUT_FILE, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False)

result = report
