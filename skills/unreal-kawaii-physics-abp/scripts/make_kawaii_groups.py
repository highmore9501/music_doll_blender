"""Turn a Blender bone tree into a KawaiiPhysics AnimBlueprint config.

Example:
    python make_kawaii_groups.py --bones bone_tree.json --regions regions.json --out config.json
    python make_kawaii_groups.py --bones bone_tree.json --summary

``regions.json`` is written by the agent after inspecting the bone tree.  One region is
one KawaiiPhysics node (one shared physics setting for all its strands):

{
  "asset_name": "ABP_角色名",
  "package_path": "/Game/MyCharacters/角色名",
  "target_skeleton": "/Game/MyCharacters/角色名/角色名_body_Skeleton",
  "preview_skeletal_mesh": "/Game/MyCharacters/角色名/角色名_body",
  "target_mesh": "/Game/MyCharacters/角色名/角色名_body",
  "target_actor_label": "角色名_Body",
  "assign_mode": "mesh_post_process",
  "overwrite": false,
  "defaults": {
    "bone_forward_axis": "X_POSITIVE",
    "simulation_space": "COMPONENT_SPACE",
    "dummy_bone_length": 0.0,
    "physics_settings": {
      "world_damping_location": 0.8, "world_damping_rotation": 0.8,
      "radius": 3.0, "limit_angle": 0.0
    }
  },
  "regions": [
    {"name": "BackHair", "prefixes": ["backHair_"],
     "physics_settings": {"damping": 0.1, "stiffness": 0.05}},
    {"name": "Skirt", "prefixes": ["Skirt_"], "primary": "Skirt_C00_R00",
     "physics_settings": {"damping": 0.1, "stiffness": 0.3}},
    {"name": "Manual", "roots": ["some_root_a", "some_root_b"],
     "physics_settings": {"damping": 0.1, "stiffness": 0.05}}
  ]
}

A region with ``prefixes`` claims every bone whose Unreal name (dots converted to
underscores) starts with one of the prefixes, unless it starts with one of ``excludes``.
Its *chain roots* are the claimed bones whose parent is not claimed by the same region.
The first root becomes KawaiiPhysics.RootBone and the other chain roots go into
AdditionalRootBones (never put mid-chain bones into AdditionalRootBones).  Use explicit
``roots`` when name-based regions are not natural.  ``primary`` optionally chooses which
chain root is RootBone; otherwise roots are sorted by name.
"""
import argparse
import json
import re
from collections import defaultdict


def to_unreal_name(blender_name):
    return blender_name.replace(".", "_")


def load_bones(path):
    with open(path, "r", encoding="utf-8") as handle:
        info = json.load(handle)
    return info


def print_summary(info):
    bones = info["bones"]
    normalized = {to_unreal_name(bone["name"]): bone for bone in bones}
    parent_by_name = {
        name: to_unreal_name(bone["parent"]) if bone.get("parent") else None
        for name, bone in normalized.items()
    }
    stems = defaultdict(list)
    for name in normalized:
        match = re.match(r"^[^\d._]+", name)
        stem = match.group(0) if match else name.split("_")[0]
        stems[stem].append(name)
    print("armature=%s bones=%d" % (info.get("armature"), len(bones)))
    print("--- name-stem families (candidate hair/cloth groups) ---")
    for stem in sorted(stems, key=lambda item: (-len(stems[item]), item)):
        members = stems[stem]
        if len(members) < 2:
            continue
        roots = [name for name in members if parent_by_name.get(name) not in members and normalized[name].get("children")]
        leaves = [name for name in members if not normalized[name].get("children")]
        examples = ", ".join(roots[:8])
        print("%-28s bones=%3d roots=%2d leaves=%3d  e.g. %s" % (stem, len(members), len(roots), len(leaves), examples))


def resolve_region_roots(region, normalized, parent_by_name):
    region_name = region.get("name", "unnamed")
    if region.get("roots"):
        roots = []
        for name in region["roots"]:
            unreal_name = to_unreal_name(name)
            if unreal_name not in normalized:
                raise ValueError("region %s: root bone not in bone tree: %s" % (region_name, unreal_name))
            if unreal_name not in roots:
                roots.append(unreal_name)
        claimed = []
        for root_name in roots:
            claimed.append(root_name)
            # Explicit roots own their descendants for reporting only; no auto extras are added.
        return roots, claimed

    prefixes = [to_unreal_name(prefix) for prefix in region.get("prefixes", [])]
    excludes = [to_unreal_name(prefix) for prefix in region.get("excludes", [])]
    if not prefixes:
        raise ValueError("region %s needs roots or prefixes" % region_name)

    def claimed_by_region(unreal_name):
        if unreal_name is None:
            return False
        if any(unreal_name.startswith(prefix) for prefix in excludes):
            return False
        return any(unreal_name.startswith(prefix) for prefix in prefixes)

    claimed = [name for name in normalized if claimed_by_region(name)]
    roots = [
        name for name in claimed
        if not claimed_by_region(parent_by_name.get(name))
    ]
    return roots, claimed


def build_groups(tree_info, regions_spec):
    normalized = {to_unreal_name(bone["name"]): bone for bone in tree_info["bones"]}
    parent_by_name = {
        name: to_unreal_name(bone["parent"]) if bone.get("parent") else None
        for name, bone in normalized.items()
    }
    defaults = regions_spec.get("defaults", {})
    default_physics = defaults.get("physics_settings", {})
    regions = regions_spec.get("regions", [])
    if not regions:
        raise ValueError("regions spec has no regions")

    groups = []
    used_roots = {}
    for region in regions:
        region_name = region.get("name", "unnamed")
        roots, claimed = resolve_region_roots(region, normalized, parent_by_name)
        if not roots:
            raise ValueError("region %s resolved to zero chain roots" % region_name)
        primary = region.get("primary")
        if primary:
            primary = to_unreal_name(primary)
            if primary not in roots:
                raise ValueError("region %s: primary %s is not one of its roots" % (region_name, primary))
            ordered_roots = [primary] + [root for root in roots if root != primary]
        else:
            ordered_roots = sorted(roots)
        for root_name in ordered_roots:
            if root_name in used_roots:
                raise ValueError(
                    "bone %s is a chain root in both %s and %s" % (root_name, used_roots[root_name], region_name)
                )
            used_roots[root_name] = region_name

        group = {
            "name": region_name,
            "root_bone": ordered_roots[0],
            "additional_root_bones": ordered_roots[1:],
            "physics_settings": {},
        }
        for key in ("bone_forward_axis", "simulation_space", "dummy_bone_length", "gravity"):
            if key in defaults:
                group[key] = defaults[key]
            if key in region:
                group[key] = region[key]
        physics = dict(default_physics)
        physics.update(region.get("physics_settings", {}))
        group["physics_settings"] = physics
        groups.append(group)
        print(
            "region %-18s bones=%3d roots=%2d  primary=%s"
            % (region_name, len(claimed), len(ordered_roots), ordered_roots[0])
        )

    if "physics_settings" not in defaults:
        pass
    return groups


def build_config(regions_spec, groups):
    config = {}
    target_keys = (
        "asset_name", "package_path", "target_skeleton", "preview_skeletal_mesh",
        "target_mesh", "target_actor_label", "assign_mode", "overwrite",
    )
    for key in target_keys:
        if key in regions_spec:
            config[key] = regions_spec[key]
    config.setdefault("assign_mode", "mesh_post_process")
    if config.get("assign_mode") == "mesh_post_process" and "target_mesh" not in config:
        raise ValueError("target_mesh is required for assign_mode mesh_post_process")
    if "preview_skeletal_mesh" not in config and "target_mesh" in config:
        config["preview_skeletal_mesh"] = config["target_mesh"]
    config["groups"] = groups
    return config


def check_skeleton_names(groups, skeleton_uasset_path):
    with open(skeleton_uasset_path, "rb") as handle:
        skeleton_bytes = handle.read()
    names = []
    for group in groups:
        names.append(group["root_bone"])
        names.extend(group["additional_root_bones"])
    missing = [name for name in names if name.encode("utf-8") not in skeleton_bytes]
    if missing:
        print("WARNING: these chain-root names were not found in the skeleton uasset bytes:")
        print(", ".join(missing))
    else:
        print("skeleton name check: all %d chain-root names appear in %s" % (len(names), skeleton_uasset_path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bones", required=True, help="bone_tree.json from blender_dump_bone_tree.py")
    parser.add_argument("--regions", help="regions spec JSON")
    parser.add_argument("--out", help="config JSON output path")
    parser.add_argument("--summary", action="store_true", help="print candidate name-stem families and exit")
    parser.add_argument("--skeleton-uasset", help="optional skeleton .uasset for a name sanity check")
    arguments = parser.parse_args()

    tree_info = load_bones(arguments.bones)
    if arguments.summary:
        print_summary(tree_info)
        return
    if not arguments.regions or not arguments.out:
        parser.error("--regions and --out are required unless --summary is used")
    with open(arguments.regions, "r", encoding="utf-8") as handle:
        regions_spec = json.load(handle)
    groups = build_groups(tree_info, regions_spec)
    config = build_config(regions_spec, groups)
    with open(arguments.out, "w", encoding="utf-8") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2)
    print("wrote %s with %d groups, %d chain roots" % (
        arguments.out, len(groups), sum(1 + len(group["additional_root_bones"]) for group in groups)
    ))
    if arguments.skeleton_uasset:
        check_skeleton_names(groups, arguments.skeleton_uasset)


if __name__ == "__main__":
    main()
