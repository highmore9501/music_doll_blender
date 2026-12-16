"""Read-only survey of existing KawaiiPhysics AnimBlueprints (reference parameters).

Edit ROOT_PATH below if the project keeps the character ABPs elsewhere.  The result is a
JSON-serializable dict; the job poller writes it to out/<job name>.json.  It never
compiles or saves the reference assets it reads.
"""
import traceback

import unreal

ROOT_PATH = "/Game/MyCharacters"


def _asset_class_name(asset_data):
    try:
        return str(asset_data.asset_class_path.asset_name)
    except Exception:
        try:
            return str(asset_data.asset_class)
        except Exception:
            return ""


def inspect_reference_abps(root_path=ROOT_PATH):
    report = {"root_path": root_path, "abps": {}, "kawaii_abp_count": 0, "kawaii_node_total": 0}
    try:
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        assets = registry.get_assets_by_path(root_path, recursive=True)
        report["scanned_assets"] = len(assets)
        for asset_data in assets:
            if _asset_class_name(asset_data) != "AnimBlueprint":
                continue
            package_name = str(asset_data.package_name)
            abp = unreal.EditorAssetLibrary.load_asset(package_name)
            if not abp:
                continue
            kawaii_nodes = abp.get_nodes_of_class(unreal.AnimGraphNode_KawaiiPhysics, True)
            if not kawaii_nodes:
                continue
            entry = {"kawaii_count": len(kawaii_nodes), "kawaii": []}
            try:
                skeleton = abp.get_editor_property("target_skeleton")
                entry["target_skeleton"] = skeleton.get_path_name() if skeleton else None
            except Exception:
                entry["target_skeleton"] = None
            for node in kawaii_nodes:
                kawaii = node.get_editor_property("node")
                physics = kawaii.get_editor_property("physics_settings")
                try:
                    additional_count = len(kawaii.get_editor_property("additional_root_bones"))
                except Exception:
                    additional_count = -1
                entry["kawaii"].append({
                    "root_bone": str(kawaii.get_editor_property("root_bone").get_editor_property("bone_name")),
                    "additional_root_count": additional_count,
                    "damping": float(physics.get_editor_property("damping")),
                    "stiffness": float(physics.get_editor_property("stiffness")),
                    "world_damping_location": float(physics.get_editor_property("world_damping_location")),
                    "world_damping_rotation": float(physics.get_editor_property("world_damping_rotation")),
                    "radius": float(physics.get_editor_property("radius")),
                    "limit_angle": float(physics.get_editor_property("limit_angle")),
                    "dummy_bone_length": float(kawaii.get_editor_property("dummy_bone_length")),
                    "forward_axis": str(kawaii.get_editor_property("bone_forward_axis")),
                    "simulation_space": str(kawaii.get_editor_property("simulation_space")),
                })
            report["abps"][package_name] = entry
            report["kawaii_abp_count"] += 1
            report["kawaii_node_total"] += len(kawaii_nodes)
        report["ok"] = True
    except Exception:
        report["error"] = traceback.format_exc()
    return report


if __name__ in ("__main__", "ue_job"):
    result = inspect_reference_abps()
