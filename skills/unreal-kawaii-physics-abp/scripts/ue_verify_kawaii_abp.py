"""Read-back verification for a Kawaii post-process AnimBlueprint built by this skill.

Run inside the Unreal editor Python environment with the same config that was passed to
ue_build_kawaii_abp.build_from_config().  It only reads state (does not save anything).
Exposes ``result`` for the UE Python job poller.
"""
import json
import os
import traceback

import unreal

CONFIG_PATH = os.environ.get("KAWAII_ABP_CONFIG", r"H:\music_doll_blender\skills\unreal-kawaii-physics-abp\backup\kawaii_abp_config.json")


def _asset_path_for_skeleton(skeleton_path):
    try:
        content_dir = unreal.SystemLibrary.get_project_content_directory()
        relative = skeleton_path
        if relative.startswith("/Game/"):
            relative = relative[len("/Game/"):]
        relative = relative.split(".")[0] + ".uasset"
        return os.path.join(content_dir, relative)
    except Exception:
        return None


def verify_from_config(config_path):
    report = {"config_path": config_path, "ok": False}
    try:
        with open(config_path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
        asset_name = config["asset_name"]
        package_path = config["package_path"].rstrip("/")
        abp = unreal.EditorAssetLibrary.load_asset(package_path + "/" + asset_name)
        if not abp:
            raise ValueError("AnimBlueprint not found: " + package_path + "/" + asset_name)

        skeleton = abp.get_editor_property("target_skeleton")
        report["target_skeleton"] = skeleton.get_path_name() if skeleton else None
        report["blueprint_status"] = str(abp.get_editor_property("status"))

        nodes = abp.get_nodes_of_class(unreal.AnimGraphNode_Base, True)
        by_class = {}
        for node in nodes:
            by_class.setdefault(node.get_class().get_name(), []).append(node)
        report["node_count"] = len(nodes)
        report["node_classes"] = {
            "Root": len(by_class.get("AnimGraphNode_Root", [])),
            "LinkedInputPose": len(by_class.get("AnimGraphNode_LinkedInputPose", [])),
            "LocalToComponentSpace": len(by_class.get("AnimGraphNode_LocalToComponentSpace", [])),
            "ComponentToLocalSpace": len(by_class.get("AnimGraphNode_ComponentToLocalSpace", [])),
            "KawaiiPhysics": len(by_class.get("AnimGraphNode_KawaiiPhysics", [])),
        }
        # A converted old-style ABP can still contain its now-disconnected Slot node.  What
        # matters is that LocalToComponent.LocalPose is fed by InputPose.Pose, below.
        report["has_slot_node"] = "AnimGraphNode_Slot" in by_class
        report["has_disconnected_slot_node"] = "AnimGraphNode_Slot" in by_class

        input_nodes = by_class.get("AnimGraphNode_LinkedInputPose", [])
        if input_nodes:
            report["input_pose_name"] = str(input_nodes[0].get_editor_property("node").get_editor_property("name"))

        def connected_from(pin):
            return [
                str(other.get_owning_node().get_class().get_name()) + "|" + str(other.get_pin_name())
                for other in pin.list_connected_pins()
            ]

        def input_connection(node, pin_name):
            pin = node.find_input_pin(pin_name)
            return connected_from(pin) if pin else None

        kawaii_nodes = by_class.get("AnimGraphNode_KawaiiPhysics", [])
        kawaii_report = []
        for node in kawaii_nodes:
            kawaii = node.get_editor_property("node")
            physics = kawaii.get_editor_property("physics_settings")
            extras = [
                str(setting.get_editor_property("root_bone").get_editor_property("bone_name"))
                for setting in kawaii.get_editor_property("additional_root_bones")
            ]
            kawaii_report.append({
                "root_bone": str(kawaii.get_editor_property("root_bone").get_editor_property("bone_name")),
                "additional_root_count": len(extras),
                "additional_root_bones": extras,
                "damping": round(physics.get_editor_property("damping"), 4),
                "stiffness": round(physics.get_editor_property("stiffness"), 4),
                "world_damping_location": round(physics.get_editor_property("world_damping_location"), 4),
                "world_damping_rotation": round(physics.get_editor_property("world_damping_rotation"), 4),
                "radius": round(physics.get_editor_property("radius"), 4),
                "limit_angle": round(physics.get_editor_property("limit_angle"), 4),
                "dummy_bone_length": round(kawaii.get_editor_property("dummy_bone_length"), 4),
                "input_links": input_connection(node, "ComponentPose"),
            })
        report["kawaii_nodes"] = kawaii_report
        report["root_bone_total"] = sum(1 + item["additional_root_count"] for item in kawaii_report)
        report["matches_config_group_count"] = len(kawaii_nodes) == len(config.get("groups", []))

        # Check the intended straight chain: each Kawaii node's input comes from the previous
        # Kawaii node (the first one comes from LocalToComponent), and the last goes to ComponentToLocal.
        chain_ok = len(kawaii_nodes) == len(config.get("groups", [])) and len(kawaii_nodes) > 0
        previous_expected = "AnimGraphNode_LocalToComponentSpace|ComponentPose"
        for index, item in enumerate(kawaii_report):
            links = item.get("input_links") or []
            if links != [previous_expected]:
                chain_ok = False
                report.setdefault("chain_problems", []).append(
                    "Kawaii[%d] input is %s, expected %s" % (index, links, previous_expected)
                )
            previous_expected = "AnimGraphNode_KawaiiPhysics|Pose"
        if chain_ok and kawaii_nodes:
            last_node = kawaii_nodes[-1]
            last_output_pin = last_node.find_output_pin("Pose")
            last_targets = connected_from(last_output_pin) if last_output_pin else []
            report["last_kawaii_output_links"] = last_targets
            if last_targets != ["AnimGraphNode_ComponentToLocalSpace|ComponentPose"]:
                chain_ok = False
        output_nodes = by_class.get("AnimGraphNode_Root", [])
        if output_nodes:
            report["output_pose_input_links"] = input_connection(output_nodes[0], "Result")
            if report["output_pose_input_links"] != ["AnimGraphNode_ComponentToLocalSpace|Pose"]:
                chain_ok = False
        else:
            chain_ok = False
        local_nodes = by_class.get("AnimGraphNode_LocalToComponentSpace", [])
        if local_nodes:
            report["local_pose_input_links"] = input_connection(local_nodes[0], "LocalPose")
            if report["local_pose_input_links"] != ["AnimGraphNode_LinkedInputPose|Pose"]:
                chain_ok = False
        else:
            chain_ok = False
        report["chain_ok"] = chain_ok

        generated_class = unreal.BlueprintEditorLibrary.generated_class(abp)
        report["generated_class"] = generated_class.get_path_name() if generated_class else None

        if config.get("assign_mode", "mesh_post_process") == "mesh_post_process":
            target_mesh_path = config["target_mesh"]
            mesh = unreal.EditorAssetLibrary.load_asset(target_mesh_path)
            mesh_class = mesh.get_editor_property("post_process_anim_blueprint") if mesh else None
            report["target_mesh"] = target_mesh_path
            report["mesh_post_process_anim_blueprint"] = mesh_class.get_path_name() if mesh_class else None
            report["mesh_matches_generated_class"] = bool(mesh_class == generated_class)

        actor_label = config.get("target_actor_label")
        if actor_label:
            actor = None
            for candidate in unreal.EditorLevelLibrary.get_all_level_actors():
                if str(candidate.get_actor_label()) == actor_label:
                    actor = candidate
                    break
            report["actor_found"] = bool(actor)
            if actor:
                components = actor.get_components_by_class(unreal.SkeletalMeshComponent)
                if components:
                    component = components[0]
                    report["component_mesh"] = component.get_editor_property("skeletal_mesh_asset").get_path_name()
                    report["component_anim_class"] = str(component.get_editor_property("anim_class"))
                    try:
                        post_instance = component.get_post_process_instance()
                        report["post_process_instance"] = (
                            post_instance.get_class().get_path_name() if post_instance else None
                        )
                        report["post_process_instance_ok"] = bool(
                            post_instance and post_instance.get_class() == generated_class
                        )
                    except Exception:
                        report["post_process_instance_err"] = traceback.format_exc()
                        report["post_process_instance_ok"] = False

        # Cheap existence check of the bone names in the skeleton uasset bytes.  It is only a
        # sanity check: the blueprints' compiled status is the real validation.
        all_bone_names = []
        for item in kawaii_report:
            all_bone_names.append(item["root_bone"])
            all_bone_names.extend(item["additional_root_bones"])
        skeleton_path = config.get("target_skeleton")
        skeleton_file = _asset_path_for_skeleton(skeleton_path) if skeleton_path else None
        if skeleton_file and os.path.isfile(skeleton_file):
            with open(skeleton_file, "rb") as handle:
                skeleton_bytes = handle.read()
            missing = [name for name in all_bone_names if name.encode("utf-8") not in skeleton_bytes]
            report["missing_bone_names_in_skeleton_bytes"] = missing
        report["ok"] = bool(
            report.get("chain_ok")
            and len(input_nodes) == 1
            and report.get("input_pose_name") == "InPose"
            and report.get("mesh_matches_generated_class")
            and report.get("component_anim_class") in (None, "None")
            and report.get("post_process_instance_ok", True)
            and not report.get("missing_bone_names_in_skeleton_bytes")
        )
    except Exception:
        report["error"] = traceback.format_exc()
    return report


if __name__ in ("__main__", "ue_job"):
    result = verify_from_config(CONFIG_PATH)
