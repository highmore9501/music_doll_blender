"""验收重定向资产：每套源各端到端重定向一条真实动画，比肢体方向夹角。

读的是 create_retarget_assets.py 用的同一份配置（sets 里要有 source_mesh / test_animation，
以及可选的 test_pairs：每条链在源骨架上对应的起止骨）。临时产物写到唯一目录，验完删除。

在 UE 里执行，结果写到 Saved/verify_retarget.json。
"""
import json
import math
import os
import time

import unreal

try:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    SCRIPT_DIR = None
CONFIG_PATH = os.environ.get("RETARGET_CONFIG") or os.path.join(SCRIPT_DIR or "", "config.json")
OUTPUT_NAME = "verify_retarget.json"
TEMP_ROOT = "/Game/RetargetVerify"


def angle_between(first, second):
    dot = first.x * second.x + first.y * second.y + first.z * second.z
    length_a = math.sqrt(first.x ** 2 + first.y ** 2 + first.z ** 2)
    length_b = math.sqrt(second.x ** 2 + second.y ** 2 + second.z ** 2)
    if length_a == 0 or length_b == 0:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, dot / (length_a * length_b)))))


def direction(pose, from_bone, to_bone):
    start = pose.get_bone_pose(from_bone, unreal.AnimPoseSpaces.WORLD).translation
    end = pose.get_bone_pose(to_bone, unreal.AnimPoseSpaces.WORLD).translation
    return unreal.Vector(end.x - start.x, end.y - start.y, end.z - start.z)


def empty_folder(path):
    for asset_path in unreal.EditorAssetLibrary.list_assets(path, recursive=True, include_folder=False):
        unreal.EditorAssetLibrary.delete_asset(str(asset_path))
    unreal.EditorAssetLibrary.delete_directory(path)


def load_asset_safe(path):
    asset = unreal.load_asset(path)
    if asset is None:
        asset = unreal.load_asset(path + "." + path.rsplit("/", 1)[-1])
    return asset


def field(settings, name):
    try:
        return settings.get_editor_property(name)
    except Exception:  # noqa: BLE001
        return getattr(settings, name, None)


def check_fbik(rig_controller, retargeter):
    """检查目标 rig 的 FullBodyIK 与 Retargeter 里的 IK op 接线是否齐全。

    只看资产结构：solver 在不在、goal 有没有挂到链上并且连进 solver、每根骨有没有设置、
    Retargeter 里 Run IK Rig op 有没有链、有没有 Retarget IK Goals 子 op。
    IK 是否参与烘焙由 op 的 enabled 决定，这里只记录，不判失败。
    """
    checks = {}
    solver_index = None
    solver_controller = None
    for index in range(rig_controller.get_num_solvers()):
        candidate = rig_controller.get_solver_controller(index)
        if type(candidate).__name__ == "IKRigFBIKController":
            solver_index, solver_controller = index, candidate
            break
    goals = [str(goal.get_editor_property("goal_name")) for goal in rig_controller.get_all_goals()]
    checks["goal_count"] = len(goals)
    checks["solver_present"] = solver_controller is not None
    if solver_controller is not None:
        settings = solver_controller.get_solver_settings()
        checks["solver_root"] = str(field(settings, "root_bone"))
        checks["iterations"] = int(field(settings, "iterations"))
        connected = [goal for goal in goals
                     if rig_controller.is_goal_connected_to_solver(unreal.Name(goal), solver_index)]
        checks["connected_goals"] = len(connected)
        non_default = 0
        mesh = rig_controller.get_skeletal_mesh()
        skeleton = mesh.get_editor_property("skeleton")
        for bone_name in skeleton.get_reference_pose().get_bone_names():
            bone_settings = solver_controller.get_bone_settings(bone_name)
            if bone_settings is None:
                continue
            if (field(bone_settings, "rotation_stiffness") or field(bone_settings, "position_stiffness")
                    or field(bone_settings, "use_preferred_angles")):
                non_default += 1
        checks["bone_settings_non_default"] = non_default

    controller = unreal.IKRetargeterController.get_controller(retargeter)
    run_index = None
    goal_op = False
    for index in range(controller.get_num_retarget_ops()):
        class_name = type(controller.get_op_controller(index)).__name__
        if class_name == "IKRetargetRunIKRigController":
            run_index = index
        elif class_name == "IKRetargetIKChainsController":
            goal_op = True
    checks["ik_goals_op"] = goal_op
    if run_index is not None:
        run_settings = controller.get_op_controller(run_index).get_settings()
        checks["run_ik_chains"] = len(run_settings.chains)
        checks["run_ik_enabled"] = bool(controller.get_retarget_op_enabled(run_index))
    checks["pass"] = bool(
        checks["solver_present"]
        and checks["goal_count"] > 0
        and checks.get("connected_goals", 0) >= checks["goal_count"]
        and checks.get("bone_settings_non_default", 0) > 0
        and checks.get("run_ik_chains", 0) > 0
        and checks["ik_goals_op"])
    return checks


def main():
    with open(CONFIG_PATH, encoding="utf-8") as handle:
        config = json.load(handle)
    character = config["character"]
    character_name = character["package"].rsplit("/", 1)[-1]
    frames = config.get("verification", {}).get("frames", [0, 15])
    max_angle = config.get("verification", {}).get("max_angle_deg", 10.0)
    report = {"sets": {}, "max_angle_deg": max_angle}

    for source_config in config["sets"]:
        name = source_config["name"]
        rig_path = f"{character['package']}/IK_{character_name}_{name}"
        rtg_path = f"{character['package']}/RTG_{character_name}_{name}"
        rig = unreal.load_asset(rig_path)
        retargeter = unreal.load_asset(rtg_path)
        info = {"rig": rig_path, "retargeter": rtg_path, "checks": {}}
        if rig is None or retargeter is None:
            info["error"] = "资产不存在，先跑 create_retarget_assets.py"
            report["sets"][name] = info
            continue

        rig_controller = unreal.IKRigController.get_controller(rig)
        info["fbik"] = check_fbik(rig_controller, retargeter)
        pairs = source_config.get("test_pairs")
        if not pairs:
            info["error"] = "配置里缺少 test_pairs（源骨架上每条链的起止骨）"
            report["sets"][name] = info
            continue

        temp_dir = f"{TEMP_ROOT}_{character_name}_{name}_{time.strftime('%H%M%S')}"
        empty_folder(temp_dir)
        inputs = unreal.IKRetargetBatchOperationInputs()
        inputs.set_editor_property("assets_to_retarget",
                                   [unreal.EditorAssetLibrary.find_asset_data(source_config["test_animation"])])
        inputs.set_editor_property("source_mesh", unreal.load_asset(source_config["source_mesh"]))
        inputs.set_editor_property("target_mesh", rig_controller.get_skeletal_mesh())
        inputs.set_editor_property("ik_retarget_asset", retargeter)
        inputs.set_editor_property("target_path", temp_dir)
        inputs.set_editor_property("suffix", "_V")
        inputs.set_editor_property("overwrite_existing_files", True)
        try:
            unreal.IKRetargetBatchOperation.run_batch_retarget(inputs)
        except Exception as exc:  # noqa: BLE001
            info["error"] = "重定向失败：%s" % exc
            report["sets"][name] = info
            continue

        animation_name = source_config["test_animation"].rsplit("/", 1)[-1].split(".")[0]
        product = load_asset_safe(f"{temp_dir}/{animation_name}_V")
        source = unreal.load_asset(source_config["test_animation"])
        info["checks"]["product_loaded"] = product is not None
        if product is not None and source is not None:
            info["checks"]["product_skeleton"] = str(product.get_editor_property("skeleton"))
            info["lengths"] = [float(product.get_editor_property("sequence_length")),
                               float(source.get_editor_property("sequence_length"))]
            info["checks"]["length_pass"] = abs(info["lengths"][0] - info["lengths"][1]) < 0.01

            angles = {}
            for frame in frames:
                source_pose = source.get_anim_pose_at_frame(frame, unreal.AnimPoseEvaluationOptions())
                product_pose = product.get_anim_pose_at_frame(frame, unreal.AnimPoseEvaluationOptions())
                for chain_name, source_bones in pairs.items():
                    target_start = str(rig_controller.get_retarget_chain_start_bone(chain_name))
                    target_end = str(rig_controller.get_retarget_chain_end_bone(chain_name))
                    if target_start == target_end:
                        continue
                    value = angle_between(direction(source_pose, source_bones[0], source_bones[1]),
                                          direction(product_pose, target_start, target_end))
                    angles[f"{chain_name}@{frame}"] = round(value, 2) if value is not None else None
            info["angles"] = angles
            values = [value for value in angles.values() if value is not None]
            info["checks"]["max_angle"] = round(max(values), 2) if values else None
            info["checks"]["angles_pass"] = bool(values) and max(values) <= max_angle
        empty_folder(temp_dir)
        report["sets"][name] = info

    return report


# 被批量脚本 import 时只取函数，不执行 main。
if not os.environ.get("RETARGET_IMPORT_ONLY"):
    result = main()
    out_path = unreal.Paths.combine([unreal.Paths.project_saved_dir(), OUTPUT_NAME])
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False, default=str)
    unreal.log("VERIFY RETARGET DONE " + out_path)
