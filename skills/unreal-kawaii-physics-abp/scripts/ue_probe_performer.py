"""Probe one performer's SkeletalMeshActor, mesh, anim class and optional LevelSequence.

Edit TARGET_ACTOR_LABEL and SEQUENCE_PATH, then run as a UE Python job (exposes ``result``).
Read the output before building anything: it tells you whether a primary Slot AnimClass
already drives the mesh, whether a Kawaii ABP is already attached, and whether the
sequence feeds the mesh with a SkeletalAnimation track or only a ControlRig track.
"""
import traceback

import unreal

TARGET_ACTOR_LABEL = "大肥鱼_Body"
SEQUENCE_PATH = "/Game/KR_Dafeiyu_Seq"


def _path_of(asset):
    if asset is None:
        return None
    return asset.get_path_name() if hasattr(asset, "get_path_name") else str(asset)


def probe_performer(actor_label=TARGET_ACTOR_LABEL, sequence_path=SEQUENCE_PATH):
    report = {"actor_label": actor_label, "sequence_path": sequence_path}
    try:
        actor = None
        for candidate in unreal.EditorLevelLibrary.get_all_level_actors():
            if str(candidate.get_actor_label()) == actor_label:
                actor = candidate
                break
        report["actor_found"] = bool(actor)
        if actor:
            report["actor_class"] = actor.get_class().get_name()
            components = actor.get_components_by_class(unreal.SkeletalMeshComponent)
            report["skeletal_component_count"] = len(components)
            if components:
                component = components[0]
                report["component_name"] = component.get_name()
                report["animation_mode"] = str(component.get_editor_property("animation_mode"))
                report["anim_class"] = _path_of(component.get_editor_property("anim_class"))
                try:
                    report["post_process_instance_class"] = _path_of(component.get_post_process_instance())
                except Exception:
                    report["post_process_instance_class"] = None
                mesh = component.get_editor_property("skeletal_mesh_asset")
                report["mesh"] = _path_of(mesh)
                if mesh:
                    report["mesh_post_process_anim_blueprint"] = _path_of(
                        mesh.get_editor_property("post_process_anim_blueprint")
                    )
                    skeleton = mesh.get_editor_property("skeleton")
                    report["skeleton"] = _path_of(skeleton)
                    report["physics_asset"] = _path_of(mesh.get_editor_property("physics_asset"))
                anim_class = component.get_editor_property("anim_class")
                if anim_class:
                    report["anim_class_kawaii_node_count"] = _count_kawaii_on_generated_class(anim_class)
                mesh = component.get_editor_property("skeletal_mesh_asset")
                if mesh and mesh.get_editor_property("post_process_anim_blueprint"):
                    report["mesh_post_process_kawaii_node_count"] = _count_kawaii_on_generated_class(
                        mesh.get_editor_property("post_process_anim_blueprint")
                    )

        if sequence_path:
            sequence = unreal.EditorAssetLibrary.load_asset(sequence_path)
            report["sequence_found"] = bool(sequence)
            if sequence:
                binding_rows = []
                for binding in sequence.get_bindings():
                    try:
                        binding_name = str(binding.get_display_name())
                    except Exception:
                        binding_name = ""
                    tracks = []
                    try:
                        for track in binding.get_tracks():
                            tracks.append({
                                "class": track.get_class().get_name(),
                                "name": str(track.get_display_name()),
                            })
                    except Exception:
                        tracks.append({"class": "ERR", "name": traceback.format_exc()[:300]})
                    binding_rows.append({"binding": binding_name, "tracks": tracks})
                report["sequence_bindings"] = binding_rows
    except Exception:
        report["error"] = traceback.format_exc()
    return report


def _count_kawaii_on_generated_class(anim_class):
    """Count Kawaii nodes on the UAnimBlueprint that generated anim_class.

    BlueprintGeneratedClass's link back to its UAnimBlueprint is awkward to reach through
    Python, so derive the asset path from ``.../ABP_Name.ABP_Name_C`` and load the asset.
    """
    try:
        class_path = anim_class.get_path_name()  # e.g. /Game/X/ABP_Name.ABP_Name_C
        asset_path = class_path.split(".")[0]
        blueprint = unreal.EditorAssetLibrary.load_asset(asset_path)
        if not blueprint:
            return None
        return len(blueprint.get_nodes_of_class(unreal.AnimGraphNode_KawaiiPhysics, True))
    except Exception:
        return None


if __name__ in ("__main__", "ue_job"):
    result = probe_performer()
