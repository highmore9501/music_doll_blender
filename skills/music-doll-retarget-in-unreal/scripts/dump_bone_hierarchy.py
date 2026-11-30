"""导出一个角色所有骨的骨名与父级（识别链的输入）。

在 UE 里跑（投递器 / -run=pythonscript 都行），结果写到 Saved/bone_hierarchy.json，
脚本末尾的 result 里也会带上摘要。

骨名只能通过 ControlRig 读：Skeleton.bone_tree 里 BoneNode 的 name 在 Python 里是 protected。
所以这里会去每个角色的目录里找一个 ControlRig（骨最多的那个），再顺着 hierarchy 读父级。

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
            report["characters"][name] = {
                "folder": folder,
                "control_rig": best["ctrl"],
                "mesh": pick_mesh(list_assets(folder, {"SkeletalMesh"})),
                "parents": best["bones"],
            }
        except Exception as exc:  # noqa: BLE001
            report["errors"].append({"character": name, "error": str(exc)})

    out_path = unreal.Paths.combine([unreal.Paths.project_saved_dir(), OUTPUT_NAME])
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=str)
    report["output"] = out_path
    return report


result = main()
