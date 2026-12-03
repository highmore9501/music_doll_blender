"""导出一个角色所有骨的骨名与父级（识别链的输入），外加每根骨的蒙皮权重总量。

在 UE 里跑（投递器 / -run=pythonscript 都行），结果写到 Saved/bone_hierarchy.json，
脚本末尾的 result 里也会带上摘要。

骨名只能通过 ControlRig 读：Skeleton.bone_tree 里 BoneNode 的 name 在 Python 里是 protected。
所以这里会去每个角色的目录里找一个 ControlRig（骨最多的那个），再顺着 hierarchy 读父级。

权重从 GeometryScript 读（SkeletalMesh → DynamicMesh → 每顶点骨骼权重）：Python 没有直接读
SkeletalMesh 权重的接口，这条是唯一能拿到真实蒙皮数据通路。plan_chains.py 靠它区分
「同名但没权重」的并行链（MMD 的 足/ひざ/足首 与 足D/ひざD/足首D）。

用法：改下面的 CHARACTERS，或者把它当成「按目录扫描」的工具直接用。
"""
import json
import os

import unreal

# 要扫的角色目录（一个目录 = 一个角色）。可以直接改这里，也可以用环境变量 RETARGET_FOLDERS
# 传一个 JSON 数组，例如：set RETARGET_FOLDERS=["/Game/MyCharacters/A","/Game/MyCharacters/B"]
CHARACTER_FOLDERS = [
    # "/Game/MyCharacters/Example",
]
if os.environ.get("RETARGET_FOLDERS"):
    CHARACTER_FOLDERS = json.loads(os.environ["RETARGET_FOLDERS"])

# 网格靠什么骨判断「这是身体」：常见的骨盆骨名，命中任意一个即可
PELVIS_PROBES = ["Hips", "hips", "pelvis", "hip", "腰", "root_x", "Bip001-Pelvis"]
OUTPUT_NAME = "bone_hierarchy.json"
WEIGHT_SAMPLE_STEP = 5      # 权重按每 5 个顶点取 1 个，足够判断「这条链有没有权重」


def class_of(asset_path):
    data = unreal.EditorAssetLibrary.find_asset_data(asset_path)
    try:
        return str(data.asset_class_path.asset_name)
    except Exception:  # noqa: BLE001
        return str(data.asset_class)


def list_assets(folder, class_names):
    found = []
    for asset_path in unreal.EditorAssetLibrary.list_assets(folder, recursive=True, include_folder=False):
        asset_path = str(asset_path).split(".")[0]
        if class_of(asset_path) in class_names:
            found.append(asset_path)
    return found


def read_hierarchy(ctrl_rig):
    hierarchy = ctrl_rig.get_editor_property("hierarchy")
    keys = hierarchy.get_bones()
    parents = {}
    for key in keys:
        name = str(key.get_editor_property("name"))
        parent_key = hierarchy.get_first_parent(key)
        parents[name] = str(parent_key.get_editor_property("name")) if parent_key is not None else None
    return parents


def bone_exists(mesh, bone):
    try:
        return bool(mesh.get_bone_parent(bone))
    except Exception:  # noqa: BLE001
        return False


def pick_mesh(meshes):
    # 优先挑「能查到骨盆骨」的网格：衣服/乐器/按钮网格通常查不到
    ordered = sorted(meshes, key=lambda path: (0 if "body" in path.lower() else 1, len(path)))
    for mesh_path in ordered:
        mesh = unreal.load_asset(mesh_path)
        if mesh is not None and any(bone_exists(mesh, probe) for probe in PELVIS_PROBES):
            return mesh_path
    return ordered[0] if ordered else None


def read_bone_weights(mesh_path):
    """每根骨的蒙皮权重总量（按顶点抽样）。读不到就返回空字典，plan 会退回按骨名挑链。"""
    mesh = unreal.load_asset(mesh_path) if mesh_path else None
    if mesh is None:
        return {}
    try:
        dynamic = unreal.new_object(unreal.DynamicMesh)
        copied, _ = unreal.GeometryScript_AssetUtils.copy_mesh_from_skeletal_mesh(
            mesh, dynamic, unreal.GeometryScriptCopyMeshFromAssetOptions(),
            unreal.GeometryScriptMeshReadLOD())
        has_weights, _ = unreal.GeometryScript_BoneWeights.mesh_has_bone_weights(copied)
        if not has_weights:
            return {}
        bones = unreal.GeometryScript_BoneWeights.get_all_bones_info(copied)[1]
        names = {int(bone.index): str(bone.name) for bone in bones}
        vertex_count = int(unreal.GeometryScript_MeshQueries.get_vertex_count(copied))
        totals = {}
        for vertex_id in range(0, vertex_count, WEIGHT_SAMPLE_STEP):
            _, weights, ok = unreal.GeometryScript_BoneWeights.get_vertex_bone_weights(copied, vertex_id)
            if not ok:
                continue
            for weight in weights:
                if weight.weight <= 0.0:
                    continue
                name = names.get(int(weight.bone_index))
                if not name:
                    continue
                totals[name] = totals.get(name, 0.0) + float(weight.weight)
        return {name: round(value, 2) for name, value in totals.items()}
    except Exception as exc:  # noqa: BLE001
        unreal.log_warning("read_bone_weights failed for %s: %s" % (mesh_path, exc))
        return {}


def main():
    report = {"characters": {}, "errors": []}
    for folder in CHARACTER_FOLDERS:
        name = folder.rsplit("/", 1)[-1]
        try:
            ctrl_paths = list_assets(folder, {"ControlRigBlueprint", "ControlRigRuntimeAsset"})
            best = {"bones": {}, "ctrl": None}
            for ctrl_path in ctrl_paths:
                ctrl_rig = unreal.load_asset(ctrl_path)
                if ctrl_rig is None:
                    continue
                try:
                    parents = read_hierarchy(ctrl_rig)
                except Exception:  # noqa: BLE001
                    continue
                if len(parents) > len(best["bones"]):
                    best = {"bones": parents, "ctrl": ctrl_path}
            if not best["bones"]:
                report["errors"].append({"character": name, "error": "找不到可读的 ControlRig"})
                continue
            mesh_path = pick_mesh(list_assets(folder, {"SkeletalMesh"}))
            report["characters"][name] = {
                "folder": folder,
                "control_rig": best["ctrl"],
                "mesh": mesh_path,
                "parents": best["bones"],
                "weights": read_bone_weights(mesh_path),
            }
        except Exception as exc:  # noqa: BLE001
            report["errors"].append({"character": name, "error": str(exc)})

    out_path = unreal.Paths.combine([unreal.Paths.project_saved_dir(), OUTPUT_NAME])
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=str)
    report["output"] = out_path
    return report


result = main()
