"""Build a KawaiiPhysics POST-PROCESS AnimBlueprint from a JSON config.

Runs inside the Unreal editor (UE 5.8 Python).  This skill only builds post-process
blueprints; there is no Slot/primary-AnimClass variant:

    InputPose(InPose) -> LocalToComponent -> KawaiiPhysics x N -> ComponentToLocal -> OutputPose

The generated class is written to target_mesh.post_process_anim_blueprint and the mesh
asset is saved.  Do NOT set a component's AnimClass to this class: the engine clears the
post-process instance when PostProcessAnimBlueprint == AnimClass.  (The component's
``OverridePostProcessAnimBP`` is transient and cannot be used for persistence either.)
``assign_mode: "none"`` skips the mesh write for a scratch-only build.

The config schema is documented in the skill's SKILL.md and shown in
examples/dafeiyu_kawaii_config.json.  Running this file directly as a UE Python job
uses CONFIG_PATH below; importing it from a wrapper job should call
``build_from_config(path)`` and expose the return value as ``result``.
"""
import json
import os
import traceback

import unreal

CONFIG_PATH = os.environ.get("KAWAII_ABP_CONFIG", r"H:\music_doll_blender\skills\unreal-kawaii-physics-abp\backup\kawaii_abp_config.json")


def _bone_ref(bone_name):
    bone = unreal.BoneReference()
    bone.set_editor_property("bone_name", bone_name)
    return bone


def _root_setting(bone_name):
    setting = unreal.KawaiiPhysicsRootBoneSetting()
    setting.set_editor_property("root_bone", _bone_ref(bone_name))
    return setting


def _configure_kawaii(node, group):
    kawaii = node.get_editor_property("node")
    kawaii.set_editor_property("root_bone", _bone_ref(group["root_bone"]))
    extras = unreal.Array(unreal.KawaiiPhysicsRootBoneSetting)
    for extra_name in group.get("additional_root_bones", []):
        extras.append(_root_setting(extra_name))
    kawaii.set_editor_property("additional_root_bones", extras)
    kawaii.set_editor_property("exclude_bones", [])
    physics = kawaii.get_editor_property("physics_settings")
    for key, value in group.get("physics_settings", {}).items():
        physics.set_editor_property(key, float(value))
    kawaii.set_editor_property("physics_settings", physics)
    kawaii.set_editor_property("dummy_bone_length", float(group.get("dummy_bone_length", 0.0)))
    if "bone_forward_axis" in group:
        kawaii.set_editor_property(
            "bone_forward_axis", getattr(unreal.BoneForwardAxis, group["bone_forward_axis"])
        )
    if "simulation_space" in group:
        kawaii.set_editor_property(
            "simulation_space", getattr(unreal.KawaiiPhysicsSimulationSpace, group["simulation_space"])
        )
    if "gravity" in group:
        gravity = kawaii.get_editor_property("gravity")
        gravity_values = group["gravity"]
        gravity.set_editor_property("x", float(gravity_values[0]))
        gravity.set_editor_property("y", float(gravity_values[1]))
        gravity.set_editor_property("z", float(gravity_values[2]))
        kawaii.set_editor_property("gravity", gravity)
    node.set_editor_property("node", kawaii)


def _describe_kawaii(node):
    kawaii = node.get_editor_property("node")
    physics = kawaii.get_editor_property("physics_settings")
    return {
        "root_bone": str(kawaii.get_editor_property("root_bone").get_editor_property("bone_name")),
        "additional_root_bones": [
            str(setting.get_editor_property("root_bone").get_editor_property("bone_name"))
            for setting in kawaii.get_editor_property("additional_root_bones")
        ],
        "damping": round(physics.get_editor_property("damping"), 4),
        "stiffness": round(physics.get_editor_property("stiffness"), 4),
        "world_damping_location": round(physics.get_editor_property("world_damping_location"), 4),
        "world_damping_rotation": round(physics.get_editor_property("world_damping_rotation"), 4),
        "radius": round(physics.get_editor_property("radius"), 4),
        "limit_angle": round(physics.get_editor_property("limit_angle"), 4),
        "dummy_bone_length": round(kawaii.get_editor_property("dummy_bone_length"), 4),
        "forward_axis": str(kawaii.get_editor_property("bone_forward_axis")),
        "simulation_space": str(kawaii.get_editor_property("simulation_space")),
    }


def _validate_groups(groups):
    """Reject configs that would simulate the same chain root twice."""
    owner = {}
    for group in groups:
        name = str(group.get("name", "unnamed"))
        root_bone = group.get("root_bone")
        if not root_bone:
            raise ValueError("group %s has no root_bone" % name)
        bones = [root_bone] + list(group.get("additional_root_bones", []))
        for bone_name in bones:
            if not bone_name:
                raise ValueError("group %s has an empty root bone name" % name)
            if bone_name in owner:
                raise ValueError(
                    "bone %s is used by both %s and %s" % (bone_name, owner[bone_name], name)
                )
            owner[bone_name] = name
    return owner


def build_from_config(config_path):
    """Create/rebuild the Kawaii AnimBlueprint described by config_path."""
    report = {"config_path": config_path, "ok": False, "steps": []}

    def step(message):
        report["steps"].append(message)

    try:
        with open(config_path, "r", encoding="utf-8") as handle:
            config = json.load(handle)

        asset_name = config["asset_name"]
        package_path = config["package_path"].rstrip("/")
        asset_path = package_path + "/" + asset_name
        groups = config["groups"]
        if not groups:
            raise ValueError("config has no groups")
        _validate_groups(groups)
        step("loaded config with %d groups" % len(groups))

        skeleton = unreal.EditorAssetLibrary.load_asset(config["target_skeleton"])
        preview_mesh_path = config.get("preview_skeletal_mesh") or config.get("target_mesh")
        preview_mesh = unreal.EditorAssetLibrary.load_asset(preview_mesh_path) if preview_mesh_path else None
        if not skeleton:
            raise ValueError("target skeleton not found: " + config["target_skeleton"])
        if not preview_mesh:
            raise ValueError("preview/target mesh not found: " + str(preview_mesh_path))

        if config.get("build_mode") not in (None, "post_process"):
            raise ValueError("this skill only builds post-process (InputPose) ABPs; build_mode=" + str(config.get("build_mode")))
        assign_mode = config.get("assign_mode", "mesh_post_process")
        if assign_mode not in ("mesh_post_process", "none"):
            raise ValueError("assign_mode must be 'mesh_post_process' or 'none' (never an AnimClass), got " + str(assign_mode))

        target_mesh = None
        if assign_mode == "mesh_post_process":
            target_mesh = unreal.EditorAssetLibrary.load_asset(config["target_mesh"])
            if not target_mesh:
                raise ValueError("target mesh not found: " + config["target_mesh"])
        if unreal.EditorAssetLibrary.does_asset_exist(asset_path):
            if not config.get("overwrite", False):
                raise ValueError("asset already exists and overwrite=false: " + asset_path)
            existing = unreal.EditorAssetLibrary.load_asset(asset_path)
            existing_class = unreal.BlueprintEditorLibrary.generated_class(existing) if existing else None
            # Drop the mesh's in-memory reference so the old package can be deleted.  The mesh
            # asset is only saved again after the new class has been assigned, below.
            if target_mesh and existing_class and target_mesh.get_editor_property("post_process_anim_blueprint") == existing_class:
                target_mesh.set_editor_property("post_process_anim_blueprint", None)
                step("cleared old post-process reference on target mesh")
            if not unreal.EditorAssetLibrary.delete_asset(asset_path):
                raise RuntimeError(
                    "cannot delete existing asset (close its editor tab, or build with a new asset_name): " + asset_path
                )
            step("deleted existing asset " + asset_path)

        factory = unreal.AnimBlueprintFactory()
        factory.set_editor_property("parent_class", unreal.AnimInstance)
        factory.set_editor_property("target_skeleton", skeleton)
        factory.set_editor_property("preview_skeletal_mesh", preview_mesh)
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        blueprint = asset_tools.create_asset(asset_name, package_path, unreal.AnimBlueprint, factory)
        if not blueprint:
            raise RuntimeError("failed to create AnimBlueprint asset " + asset_path)
        step("created AnimBlueprint " + asset_path)

        graphs = blueprint.get_animation_graphs()
        if not graphs:
            raise RuntimeError("created AnimBlueprint has no AnimationGraph")
        graph = graphs[0]
        editor = unreal.BlueprintGraphEditor.get_graph_editor(graph)

        def create(action_name, x_pos, y_pos):
            node = editor.create_node_from_name(action_name, unreal.Vector2D(x_pos, y_pos), [])
            if not node:
                raise RuntimeError("create_node_from_name failed: " + action_name)
            return node

        root_nodes = [node for node in editor.list_all_nodes() if node.get_class().get_name() == "AnimGraphNode_Root"]
        if not root_nodes:
            raise RuntimeError("no AnimGraphNode_Root on new graph")
        root_node = root_nodes[0]

        chain_start = create("Animation|LinkedAnimGraphs|InputPose", -1100, 0)
        input_pose_name = str(chain_start.get_editor_property("node").get_editor_property("name"))
        report["input_pose_name"] = input_pose_name
        if input_pose_name != "InPose":
            raise RuntimeError("InputPose node was created with unexpected name: " + input_pose_name)
        first_link_label = "InputPose.Pose -> LocalToComponent.LocalPose"
        local_to_component = create("Animation|ConvertSpaces|LocalToComponent", -900, 0)
        kawaii_nodes = []
        for group_index, group in enumerate(groups):
            kawaii_node = create("Animation|SkeletalControls|KawaiiPhysics", -700 + 260 * group_index, 300)
            _configure_kawaii(kawaii_node, group)
            kawaii_nodes.append(kawaii_node)
        component_to_local = create("Animation|ConvertSpaces|ComponentToLocal", -700 + 260 * len(groups), 0)
        step("created and configured %d KawaiiPhysics nodes" % len(kawaii_nodes))

        def require_pin(node, pin_name, method_name):
            pin = getattr(node, method_name)(pin_name)
            if pin is None:
                raise RuntimeError("pin not found: %s on %s" % (pin_name, node.get_class().get_name()))
            return pin

        def connect(source_pin, target_pin, label):
            if not source_pin.try_create_connection(target_pin):
                raise RuntimeError("failed to connect " + label)
            step("connected " + label)

        connect(
            require_pin(chain_start, "Pose", "find_output_pin"),
            require_pin(local_to_component, "LocalPose", "find_input_pin"),
            first_link_label,
        )
        previous_output = require_pin(local_to_component, "ComponentPose", "find_output_pin")
        for group_index, kawaii_node in enumerate(kawaii_nodes):
            connect(
                previous_output,
                require_pin(kawaii_node, "ComponentPose", "find_input_pin"),
                "Kawaii[%d].ComponentPose" % group_index,
            )
            previous_output = require_pin(kawaii_node, "Pose", "find_output_pin")
        connect(
            previous_output,
            require_pin(component_to_local, "ComponentPose", "find_input_pin"),
            "Kawaii[last].Pose -> ComponentToLocal.ComponentPose",
        )
        connect(
            require_pin(component_to_local, "Pose", "find_output_pin"),
            require_pin(root_node, "Result", "find_input_pin"),
            "ComponentToLocal.Pose -> OutputPose.Result",
        )

        compile_result = bool(unreal.BlueprintEditorLibrary.compile_blueprint(blueprint))
        report["compiled"] = compile_result
        report["blueprint_status"] = str(blueprint.get_editor_property("status"))
        if not compile_result:
            raise RuntimeError("compile_blueprint returned False - open ABP editor and inspect Compiler Results")
        report["group_count"] = len(groups)
        report["kawaii_nodes"] = [_describe_kawaii(node) for node in kawaii_nodes]
        report["root_bone_total"] = sum(
            1 + len(item["additional_root_bones"]) for item in report["kawaii_nodes"]
        )
        generated_class = unreal.BlueprintEditorLibrary.generated_class(blueprint)
        report["generated_class"] = generated_class.get_path_name() if generated_class else None
        if not generated_class:
            raise RuntimeError("generated_class is None after compile")
        report["blueprint_saved"] = bool(unreal.EditorAssetLibrary.save_loaded_asset(blueprint, False))
        step("compiled and saved the AnimBlueprint")

        report["assign_mode"] = assign_mode
        if assign_mode == "mesh_post_process":
            target_mesh.set_editor_property("post_process_anim_blueprint", generated_class)
            report["mesh_saved"] = bool(unreal.EditorAssetLibrary.save_loaded_asset(target_mesh, False))
            report["mesh_post_process_anim_blueprint"] = str(
                target_mesh.get_editor_property("post_process_anim_blueprint")
            )
            step("assigned to mesh asset post_process_anim_blueprint and saved mesh")

        report["ok"] = True
    except Exception:
        report["error"] = traceback.format_exc()
    return report


if __name__ in ("__main__", "ue_job"):
    result = build_from_config(CONFIG_PATH)
