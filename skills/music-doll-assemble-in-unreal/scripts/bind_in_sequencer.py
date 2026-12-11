"""第 3 步：把人物骨骼与乐器骨骼加进对应序列，并给两者各绑一条 Control Rig 轨道。

插件的 rig 定位靠「扫当前打开的序列里的 Control Rig 轨道」，所以这一步是后面所有初始化的前置。
绑轨道走工具集入口 ensure_control_rig_track：UE 5.8 的 rig 是运行时资产、没有生成类，
Python 侧的 find_or_create_control_rig_track 收不了它。
"""

import unreal

# ============================== CONFIG ==============================
SEQUENCE_PATH = "/Game/我开始摇滚了"     # 鼓手用这条；钢琴 /Game/双钢琴，其余用同乐器在演戏的那条
BODY_LABEL = "米娅_Body"
KIT_LABEL = "米娅_DrumKit"
PERFORMER_RIG = "/Game/MyCharacters/米娅鼓手/米娅_Drummer_CtrlRig"
KIT_RIG = "/Game/MusicInstructment/米娅_drumkit/米娅_DrumKit_CtrlRig"
PERFORMER_ROOT = "controller_root"
KIT_ROOT = "drumkit_control"     # 钢琴键 piano_key_root、提琴 violin_root、手风琴左右各一套
# ====================================================================

library = unreal.EditorAssetLibrary
assembly = unreal.MusicDollAssemblyTools
actor_subsystem = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

sequence = library.load_asset(SEQUENCE_PATH)
report = {}
report["sequence"] = sequence.get_path_name() if sequence else None
report["opened"] = bool(unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence))

wanted = {}
for actor in actor_subsystem.get_all_level_actors():
    if actor.get_actor_label() in (BODY_LABEL, KIT_LABEL):
        wanted[actor.get_actor_label()] = actor
report["found_actors"] = sorted(wanted.keys())

results = {}
for label, rig_path, root_control in (
        (BODY_LABEL, PERFORMER_RIG, PERFORMER_ROOT),
        (KIT_LABEL, KIT_RIG, KIT_ROOT)):
    actor = wanted.get(label)
    if actor is None:
        results[label] = {"error": "actor missing（先跑 assemble_performer.py）"}
        continue

    entry = assembly.ensure_control_rig_track(actor, rig_path, root_control)
    results[label] = {
        "success": bool(entry.get_editor_property("success")),
        "affected": entry.get_editor_property("affected_count"),
        "rig": rig_path,
        "messages": [str(item) for item in entry.get_editor_property("messages")],
    }
report["results"] = results

report["saved"] = bool(library.save_asset(SEQUENCE_PATH))

# 存盘后重开一次核对：绑定名应等于骨骼 Actor 的 label，各有一条 Control Rig 轨道
reloaded = library.load_asset(SEQUENCE_PATH)
unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(reloaded)
check = {}
for binding in reloaded.get_bindings():
    if binding.get_name() in (BODY_LABEL, KIT_LABEL):
        check[binding.get_name()] = [str(track.get_display_name()) for track in binding.get_tracks()]
report["after_save"] = check
report["ok"] = bool(check) and all(check.get(label) for label in (BODY_LABEL, KIT_LABEL))

result = report
