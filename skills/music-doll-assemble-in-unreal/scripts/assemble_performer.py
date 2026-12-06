"""第 1–2 步：在 BigCollection 里搭出 <乐器前缀>_<角色> 一组，填好引用，加载乐器配置，并从网格生成两套 Control Rig。

演员标签的前缀说明它演奏哪种乐器，不是通用的「演奏者」前缀：架子鼓是 `BB_`、手风琴 `BP_`、
钢琴 `KR_`、弦乐 `SF_`、吉他 `FD_`、古筝 `ZD_`、竖琴 `HG_`、吹管 `WR_`、歌手 `S_`。
下面的 INSTRUMENT_PREFIX 按乐器填，标签由 前缀 + 角色名 拼出来。

跑之前改下面的 CONFIG。任何一步失败都写在返回的 JSON 里，不静默跳过。

数据文件（.drumkit / .drummer / .beatbloom）从导出包的 manifest.json 的 performer 段读，
不再在脚本里写死；渲染机上的镜像路径用 DATA_MIRROR 前缀换算。
"""

import json
import os

import unreal

# ============================== CONFIG ==============================
LEVEL_PATH = "/Game/BigCollection"
PACKAGE_DIR = r"D:\kr_import\mia_fbx_20261129"
FOLDER = "/Game/MyCharacters/米娅鼓手"
KIT_RIG_FOLDER = "/Game/MusicInstructment/米娅_drumkit"

# 演员标签 = 乐器前缀 + 角色名。前缀只能是本乐器的缩写：
# BB_ 架子鼓 / BP_ 手风琴 / KR_ 钢琴 / SF_ 弦乐 / FD_ 吉他 / ZD_ 古筝 / HG_ 竖琴 / WR_ 吹管 / S_ 歌手
INSTRUMENT_PREFIX = "BB_"
ROLE_NAME = "米娅"
PERFORMER_LABEL = INSTRUMENT_PREFIX + ROLE_NAME
PLAYERS_FOLDER = "players"
REFERENCE_LABEL = "BB_夜兰"          # 摆位参照：只用来取一个不重叠的位置
OFFSET = (400.0, 0.0, 0.0)

# 数据文件：manifest 里记的是作者机器上的原路径；渲染机上用镜像路径
DATA_MIRROR = {
    "H:\\beat_bloom_rust\\asset": r"D:\kr_import\beat_bloom\asset",
    "H:\\beat_bloom_rust\\output": r"D:\kr_import\beat_bloom\output",
}
CONFIG_CANONICAL = "H:/beat_bloom_rust/asset/drum_kit/米娅_blender.drumkit"
DRUMMER_CANONICAL = "H:/beat_bloom_rust/asset/avatar/米娅_unreal.drummer"
BEATBLOOM_MIRROR = r"D:\kr_import\beat_bloom\output\final_result\米娅_mirror.beatbloom"
ANIMATION_CANONICAL = ("H:/beat_bloom_rust/output/final_result/"
                       "米娅_unreal_猪猪侠_drums_all_0.beatbloom")

PERFORMER_RIG = FOLDER + "/米娅_Drummer_CtrlRig"
KIT_RIG = KIT_RIG_FOLDER + "/米娅_DrumKit_CtrlRig"
# ====================================================================

library = unreal.EditorAssetLibrary
actor_subsystem = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
level_subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
assembly = unreal.MusicDollAssemblyTools

report = {"phases": {}}


def phase(name, payload):
    report["phases"][name] = payload


def struct_field(struct_value, *names, default=None):
    for name in names:
        try:
            return getattr(struct_value, name)
        except Exception:
            pass
        try:
            return struct_value.get_editor_property(name)
        except Exception:
            pass
    return default


def messages_of(result_struct):
    return [str(message) for message in (struct_field(result_struct, "messages", default=[]) or [])]


def mirrored(path):
    for source_prefix, target_prefix in DATA_MIRROR.items():
        normalized = path.replace("/", "\\")
        if normalized.lower().startswith(source_prefix.lower()):
            return target_prefix + normalized[len(source_prefix):]
    return path


with open(os.path.join(PACKAGE_DIR, "manifest.json"), "r", encoding="utf-8") as handle:
    manifest = json.load(handle)
with open(os.path.join(PACKAGE_DIR, "rig.json"), "r", encoding="utf-8") as handle:
    rig_spec = json.load(handle)

role_by_file = {unit["file"]: unit for unit in manifest["units"]}
skeletal_files = [unit["file"] for unit in manifest["units"]
                  if unit["parent"]["type"] == "armature"]
world_skeletal = {unit["file"]: unit for unit in manifest["units"] if unit.get("root_bone")}
bone_parts = [unit for unit in manifest["units"] if unit["parent"]["type"] == "bone"]
world_parts = [unit["file"] for unit in manifest["units"]
               if unit["parent"]["type"] == "world" and not unit.get("root_bone")]


def asset_path_for(file_name):
    return FOLDER + "/" + os.path.splitext(file_name)[0]


# ---- 打开关卡 ----
current_world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
if LEVEL_PATH.split("/")[-1] not in (current_world.get_path_name() if current_world else ""):
    phase("load_level", level_subsystem.load_level(LEVEL_PATH))

# ---- 清掉同名旧 actor（脚本可重复执行）----
removed = []
prefix = ROLE_NAME
for actor in list(actor_subsystem.get_all_level_actors()):
    label = actor.get_actor_label()
    if label == PERFORMER_LABEL or label.startswith(prefix + "_"):
        removed.append(label)
        actor_subsystem.destroy_actor(actor)
phase("removed_previous", removed)

# ---- 摆位 ----
reference_location = unreal.Vector(0, 0, 0)
for actor in actor_subsystem.get_all_level_actors():
    if actor.get_actor_label() == REFERENCE_LABEL:
        reference_location = actor.get_actor_location()
        break
target_location = unreal.Vector(reference_location.x + OFFSET[0],
                                reference_location.y + OFFSET[1],
                                reference_location.z + OFFSET[2])
phase("location", [round(target_location.x, 1), round(target_location.y, 1), round(target_location.z, 1)])

snap = unreal.AttachmentRule.SNAP_TO_TARGET

beat_bloom = actor_subsystem.spawn_actor_from_class(unreal.BeatBloomUnreal, target_location,
                                                    unreal.Rotator(0, 0, 0))
beat_bloom.set_actor_label(PERFORMER_LABEL)


def zero_relative(actor):
    """把子物体的相对变换压成单位变换。

    `AttachToActor` 的 KEEP_RELATIVE 保留的是**相对变换**：刚 spawn 出来的 actor 相对变换就是它的
    世界坐标，挂上去之后世界位置会变成「父级 + 自己原来那个坐标」，看起来就是离父级很远。
    子物体的顶点已经烘焙成父级空间（或骨空间）坐标，所以正确做法是 SNAP_TO_TARGET（相对归零）。
    """
    component = actor.get_editor_property("root_component")
    if component is None:
        return None
    identity = unreal.Vector(0, 0, 0)
    for property_name, value in (("relative_location", identity),
                                 ("relative_rotation", unreal.Rotator(0, 0, 0)),
                                 ("relative_scale3d", unreal.Vector(1, 1, 1))):
        try:
            component.set_editor_property(property_name, value)
        except Exception:
            pass
    location = component.get_editor_property("relative_location")
    return [round(location.x, 4), round(location.y, 4), round(location.z, 4)]


def spawn_mesh(label, asset_path, parent=None, attach_name=""):
    mesh = library.load_asset(asset_path)
    if mesh is None:
        return {"error": "asset missing: " + asset_path}
    actor = actor_subsystem.spawn_actor_from_object(mesh, target_location, unreal.Rotator(0, 0, 0))
    actor.set_actor_label(label)
    component_name = "static_mesh_component" if isinstance(mesh, unreal.StaticMesh) else "skeletal_mesh_component"
    try:
        actor.get_editor_property(component_name).set_mobility(unreal.ComponentMobility.MOVABLE)
    except Exception:
        pass
    if parent is not None:
        # attach_name 为空 = 挂父级原点；非空 = 挂 socket 或骨名。两种情况相对变换都必须是 0。
        ok = bool(actor.attach_to_actor(parent, attach_name, snap, snap, snap, True))
        if not ok:
            return {"error": "attach failed: " + label}
        zero_relative(actor)
    return actor


body_file = skeletal_files[0] if skeletal_files else None
body_actor = spawn_mesh(prefix + "_Body", asset_path_for(body_file), beat_bloom) if body_file else None
kit_actor = None
for file_name in world_skeletal:
    kit_actor = spawn_mesh(prefix + "_DrumKit", asset_path_for(file_name), beat_bloom)
stool_actor = None
if world_parts:
    stool_actor = spawn_mesh(prefix + "_Stool", asset_path_for(world_parts[0]), beat_bloom)

stick_actors = []
for unit in bone_parts:
    stem = os.path.splitext(unit["file"])[0]
    suffix = "_" + "_".join(stem.split("_")[-2:])
    stick_actors.append(spawn_mesh(prefix + suffix, asset_path_for(unit["file"]),
                                   body_actor, unit["parent"]["bone"]))

phase("spawned", {
    "body": getattr(body_actor, "get_actor_label", lambda: None)(),
    "kit": getattr(kit_actor, "get_actor_label", lambda: None)(),
    "stool": getattr(stool_actor, "get_actor_label", lambda: None)(),
    "sticks": [getattr(actor, "get_actor_label", lambda: None)() for actor in stick_actors],
})

all_actors = [beat_bloom, body_actor, kit_actor, stool_actor] + stick_actors
for actor in all_actors:
    if actor is not None and hasattr(actor, "set_folder_path"):
        actor.set_folder_path(PLAYERS_FOLDER)
phase("folder", PLAYERS_FOLDER)

# ---- 1 填引用 ----
reference_result = assembly.set_performer_references(beat_bloom, body_actor, kit_actor)
phase("references", {
    "success": struct_field(reference_result, "success", "b_success", default=False),
    "messages": messages_of(reference_result),
})

performer_info = manifest.get("performer") or {}
drummer_path = mirrored(performer_info.get("info_path") or "")
if drummer_path.endswith("_blender.drummer"):
    drummer_path = drummer_path.replace("_blender.drummer", "_unreal.drummer")
beat_bloom.set_editor_property("io_file_path", drummer_path or DRUMMER_CANONICAL)
beat_bloom.set_editor_property("animation_file_path", BEATBLOOM_MIRROR)
phase("data_paths", {"drummer": drummer_path, "animation": BEATBLOOM_MIRROR})

# ---- 1b 加载乐器配置 ----
config_path = mirrored(performer_info.get("info_path") or "")
if config_path.endswith(".drummer"):
    config_path = os.path.join(os.path.dirname(config_path), "..", "drum_kit",
                               "米娅_blender.drumkit")
config_path = os.path.normpath(config_path)
config_result = assembly.load_performer_config(beat_bloom, config_path)
phase("config", {
    "success": struct_field(config_result, "success", "b_success", default=False),
    "components": struct_field(config_result, "affected_count", default=0),
    "path": config_path,
    "messages": messages_of(config_result),
})
if config_path != CONFIG_CANONICAL:
    beat_bloom.set_editor_property("drum_kit_config_path", CONFIG_CANONICAL)
config = beat_bloom.get_editor_property("drum_kit_config")
phase("config_state", {
    "components": len(config.get_editor_property("components")),
    "recorders": len(beat_bloom.get_editor_property("recorder_transforms")),
})


# ---- 2 生成两套 Control Rig 资产（UE 5.8 起一律用运行时资产，不建老蓝图） ----
def ensure_rig(asset_path, mesh_asset_path):
    if not library.does_asset_exist(asset_path):
        mesh = library.load_asset(mesh_asset_path)
        rig = unreal.ControlRigAssetFactory.create_control_rig_from_skeletal_mesh_or_skeleton(mesh)
        if rig is None:
            return {"error": "create_control_rig failed"}
        created_path = rig.get_path_name().split(".")[0]
        if created_path != asset_path:
            library.rename_asset(created_path, asset_path)
        library.save_asset(asset_path)
    rig = library.load_asset(asset_path)
    info = {"path": rig.get_path_name(), "class": rig.get_class().get_name()}
    try:
        control_rig_class = rig.get_control_rig_class()
        info["generated_class"] = control_rig_class.get_path_name() if control_rig_class else None
    except Exception:
        # 运行时资产没有生成类，实例是普通 ControlRig
        info["generated_class"] = None
    return info


phase("performer_rig", ensure_rig(PERFORMER_RIG, asset_path_for(body_file)))
kit_file = next(iter(world_skeletal), None)
phase("kit_rig", ensure_rig(KIT_RIG, asset_path_for(kit_file)))

# ---- 复核：直接子级的相对变换必须是单位变换 ----
checks = []
bad_children = []
for actor in all_actors:
    if actor is None:
        continue
    component = actor.get_editor_property("root_component")
    parent = actor.get_attach_parent_actor()
    entry = {"label": actor.get_actor_label(),
             "parent": parent.get_actor_label() if parent else None}
    if component is not None:
        location = component.get_editor_property("relative_location")
        rotation = component.get_editor_property("relative_rotation")
        scale = component.get_editor_property("relative_scale3d")
        entry["relative_location"] = [round(location.x, 4), round(location.y, 4), round(location.z, 4)]
        entry["relative_rotation"] = [round(rotation.pitch, 3), round(rotation.yaw, 3), round(rotation.roll, 3)]
        entry["relative_scale"] = [round(scale.x, 4), round(scale.y, 4), round(scale.z, 4)]
        if parent is not None:
            drift = max(abs(location.x), abs(location.y), abs(location.z),
                        abs(rotation.pitch), abs(rotation.yaw), abs(rotation.roll),
                        abs(scale.x - 1), abs(scale.y - 1), abs(scale.z - 1))
            if drift > 0.01:
                bad_children.append(entry)
    checks.append(entry)
phase("relative_transforms", checks)
if bad_children:
    report["ok"] = False
    report["error"] = "子物体相对变换不是单位变换（位置/旋转/缩放应为 0/0/1），不保存关卡"
    report["bad_children"] = bad_children
    result = report
else:
    level_subsystem.save_current_level()
    report["ok"] = True
    result = report
