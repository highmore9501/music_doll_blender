"""按配置建重定向资产：每个动画源一套「目标 IK Rig + IK Retargeter」。

配置见同目录 config.example.json。脚本里没有任何工程专属路径，换项目只改配置。
幂等：同名资产复用，先清链、清 op 再重填，可以反复跑。

在 UE 里执行（投递器 / -run=pythonscript），结果写到 Saved/create_retarget_assets.json，
末尾的 result 里也有摘要。
"""
import json
import os

import unreal

# 配置文件：默认读脚本旁边的 config.json，也可以用环境变量 RETARGET_CONFIG 指定
try:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    SCRIPT_DIR = None
CONFIG_PATH = os.environ.get("RETARGET_CONFIG") or os.path.join(SCRIPT_DIR or "", "config.json")
OUTPUT_NAME = "create_retarget_assets.json"


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def load_or_create(path, asset_class, factory):
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.load_asset(path), "reuse"
    package, name = path.rsplit("/", 1)
    asset = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, package, asset_class, factory)
    return asset, "created"


def build_set(config, character, mesh, source_config):
    package = character["package"]
    suffix = "_" + source_config["name"]
    character_name = package.rsplit("/", 1)[-1]
    rig_path = f"{package}/IK_{character_name}{suffix}"
    rtg_path = f"{package}/RTG_{character_name}{suffix}"
    info = {"rig": rig_path, "retargeter": rtg_path, "source_rig": source_config["source_rig"]}

    source_rig = unreal.load_asset(source_config["source_rig"])
    if source_rig is None:
        info["error"] = "找不到源 IK Rig：" + source_config["source_rig"]
        return info

    rig, info["rig_action"] = load_or_create(rig_path, unreal.IKRigDefinition, unreal.IKRigDefinitionFactory())
    controller = unreal.IKRigController.get_controller(rig)
    controller.set_skeletal_mesh(mesh)
    controller.set_retarget_root(character["retarget_root"])
    for chain in list(controller.get_retarget_chains()):
        controller.remove_retarget_chain(str(chain.get_editor_property("chain_name")))
    for chain_name, start_bone, end_bone in source_config["chains"]:
        controller.add_retarget_chain(chain_name, start_bone, end_bone, "")
    info["chain_count"] = len(controller.get_retarget_chains())
    info["expected_chains"] = len(source_config["chains"])
    unreal.EditorAssetLibrary.save_asset(rig_path)

    retargeter, info["retargeter_action"] = load_or_create(rtg_path, unreal.IKRetargeter, unreal.IKRetargetFactory())
    rtg_controller = unreal.IKRetargeterController.get_controller(retargeter)
    rtg_controller.set_ik_rig(unreal.RetargetSourceOrTarget.SOURCE, source_rig)
    rtg_controller.set_ik_rig(unreal.RetargetSourceOrTarget.TARGET, rig)
    # add_default_ops 不幂等，已有 op 会再追加一套，先清空（参数是序号）
    while rtg_controller.get_num_retarget_ops() > 0:
        rtg_controller.remove_retarget_op(0)
    rtg_controller.add_default_ops()
    rtg_controller.auto_map_chains(unreal.AutoMapChainType.CLEAR, True)
    rtg_controller.auto_map_chains(unreal.AutoMapChainType.EXACT, True)
    info["mapping"] = {
        str(chain.get_editor_property("chain_name")): str(
            rtg_controller.get_source_chain(str(chain.get_editor_property("chain_name"))))
        for chain in controller.get_retarget_chains()
    }
    info["unmapped"] = [name for name, source in info["mapping"].items() if source in ("None", "")]
    info["op_names"] = [str(rtg_controller.get_op_name(index))
                        for index in range(rtg_controller.get_num_retarget_ops())]
    try:
        rtg_controller.auto_align_all_bones(unreal.RetargetSourceOrTarget.TARGET,
                                            unreal.RetargetAutoAlignMethod.CHAIN_TO_CHAIN)
        info["aligned"] = True
    except Exception as exc:  # noqa: BLE001
        info["aligned"] = "error: %s" % exc
    unreal.EditorAssetLibrary.save_asset(rtg_path)
    return info


def main():
    config = load_config()
    character = config["character"]
    report = {"config": CONFIG_PATH, "character": character["package"], "sets": {}}

    mesh = unreal.load_asset(character["mesh"])
    if mesh is None:
        report["error"] = "找不到目标网格：" + character["mesh"]
        return report
    if character.get("output_folder"):
        unreal.EditorAssetLibrary.make_directory(character["output_folder"])

    for source_config in config["sets"]:
        report["sets"][source_config["name"]] = build_set(config, character, mesh, source_config)
    return report


result = main()
out_path = unreal.Paths.combine([unreal.Paths.project_saved_dir(), OUTPUT_NAME])
with open(out_path, "w", encoding="utf-8") as handle:
    json.dump(result, handle, indent=2, ensure_ascii=False, default=str)
unreal.log("CREATE RETARGET DONE " + out_path)
