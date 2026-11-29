"""第 0 步：把导出包（manifest.json + fbx + textures/）导进 UE。

读清单决定每个 fbx 是骨骼网格还是静态网格，不靠文件名猜；导完数形态键——
带形态键的部件被当静态网格导时，形态键是静默丢失的，不数就发现不了。

材质：FBX 带出来的材质实例统一挂到 MMD 母材质，`diffuse` 参数接清单里记的那张 Base Color 贴图。
"""

import json
import os

import unreal

# ============================== CONFIG ==============================
PACKAGE_DIR = r"D:\kr_import\mia_fbx_20261129"
DEST_FOLDER = "/Game/MyCharacters/米娅鼓手"
TEXTURE_FOLDER = DEST_FOLDER + "/Textures"
MMD_MATERIAL = "/Game/MyCharacters/薇斯纳/M_mmd.M_mmd"
TEXTURE_PARAMETER = "diffuse"
CLEAN_FIRST = True          # 目标目录里已有的资产先删掉（这次是从零重来）
# ====================================================================

library = unreal.EditorAssetLibrary
asset_tools = unreal.AssetToolsHelpers.get_asset_tools()

report = {"steps": {}}


def step(name, payload):
    report["steps"][name] = payload


with open(os.path.join(PACKAGE_DIR, "manifest.json"), "r", encoding="utf-8") as handle:
    manifest = json.load(handle)

if CLEAN_FIRST and library.does_directory_exist(DEST_FOLDER):
    removed = []
    for asset_path in list(library.list_assets(DEST_FOLDER, recursive=True, include_folder=False)):
        path_text = str(asset_path).split(".")[0]
        if library.delete_asset(path_text):
            removed.append(path_text)
    step("cleanup", {"removed": len(removed)})

# ---- 网格 ----
imported = []
for unit in manifest["units"]:
    file_path = os.path.join(PACKAGE_DIR, unit["file"])
    skeletal = unit["parent"]["type"] == "armature" or bool(unit.get("root_bone"))
    shape_keys = unit["meshes"][0].get("shape_keys") or []
    expected_morphs = max(0, len(shape_keys) - 1) if skeletal else 0

    def run_import(force_skeletal, morph_targets=False):
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", file_path)
        task.set_editor_property("destination_path", DEST_FOLDER)
        task.set_editor_property("automated", True)
        task.set_editor_property("save", True)
        task.set_editor_property("replace_existing", True)
        if force_skeletal:
            options = unreal.FbxImportUI()
            options.set_editor_property("import_mesh", True)
            options.set_editor_property("import_materials", True)
            options.set_editor_property("import_textures", False)
            options.set_editor_property("import_animations", False)
            options.set_editor_property("import_as_skeletal", True)
            options.set_editor_property("import_rigid_mesh", False)
            options.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH)
            # 形态键开关不在 FbxImportUI 上，在 skeletal_mesh_import_data 上；默认是关的，
            # 关着导进来形态键静默变成 0 个。
            data = options.get_editor_property("skeletal_mesh_import_data")
            data.set_editor_property("import_morph_targets", bool(morph_targets))
            options.set_editor_property("skeletal_mesh_import_data", data)
            task.set_editor_property("options", options)
        asset_tools.import_asset_tasks([task])
        return [str(path) for path in task.get_editor_property("imported_object_paths")]

    def mesh_report(path_list):
        entries = []
        for asset_path in path_list:
            asset = library.load_asset(asset_path)
            if isinstance(asset, unreal.SkeletalMesh):
                entries.append({
                    "path": asset_path, "class": "SkeletalMesh",
                    "morph_targets": len(asset.get_editor_property("morph_targets") or []),
                    "materials": len(asset.get_editor_property("materials") or []),
                    "skeleton": asset.get_editor_property("skeleton").get_path_name()
                    if asset.get_editor_property("skeleton") else None,
                })
            elif isinstance(asset, unreal.StaticMesh):
                entries.append({"path": asset_path, "class": "StaticMesh"})
        return entries

    # 带形态键的部件直接走「强制骨骼网格 + 开形态键」；默认 task 会把只有根骨的网格当静态网格。
    if skeletal and expected_morphs > 0:
        paths = run_import(True, True)
    else:
        paths = run_import(False)
    meshes = mesh_report(paths)
    used_fallback = bool(skeletal and expected_morphs > 0)
    actual_morphs = next((entry["morph_targets"] for entry in meshes
                          if entry["class"] == "SkeletalMesh"), None)
    if skeletal and (actual_morphs is None or actual_morphs < expected_morphs):
        # 兜底：仍不够就再强制一次（形态键开关已开）
        for asset_path in paths:
            library.delete_asset(asset_path.split(".")[0])
        paths = run_import(True, True)
        meshes = mesh_report(paths)
        used_fallback = True

    imported.append({"file": unit["file"], "skeletal": skeletal, "imported": paths,
                     "meshes": meshes, "expected_morphs": expected_morphs,
                     "used_forced_skeletal": used_fallback})
step("meshes", imported)

# ---- 贴图 ----
textures = {}
texture_errors = []
for texture in manifest.get("textures", []):
    source = os.path.join(PACKAGE_DIR, texture["file"].replace("/", os.sep))
    if not os.path.exists(source):
        texture_errors.append({"file": source, "error": "missing"})
        continue
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", source)
    task.set_editor_property("destination_path", TEXTURE_FOLDER)
    # 用文件名而不是 image 的 basename：Image_0.001/.002/.003 的 basename 都是 Image_0，
    # 按 name 命名会互相覆盖（三张图最后只剩一张）。
    unique_name = os.path.splitext(os.path.basename(texture["file"]))[0]
    task.set_editor_property("destination_name", unique_name)
    task.set_editor_property("automated", True)
    task.set_editor_property("save", True)
    task.set_editor_property("replace_existing", True)
    try:
        asset_tools.import_asset_tasks([task])
        asset = library.load_asset(TEXTURE_FOLDER + "/" + unique_name)
        if asset is None:
            texture_errors.append({"file": source, "error": "load failed"})
        else:
            textures[texture["file"]] = asset
    except Exception as error:
        texture_errors.append({"file": source, "error": str(error)[:200]})
step("textures", {"ok": sorted(textures), "errors": texture_errors})

# ---- 材质 ----
mmd = library.load_asset(MMD_MATERIAL)
image_to_texture = {entry["image"]: textures.get(entry["file"]) for entry in manifest.get("textures", [])}

material_textures = []
for unit in manifest["units"]:
    for record in unit["meshes"]:
        for material_name, info in (record.get("material_textures") or {}).items():
            candidate = None
            for image_name in info.get("base_color") or info.get("images") or []:
                if image_to_texture.get(image_name) is not None:
                    candidate = image_to_texture[image_name]
                    break
            # fbx 材质名带点（xiaotiqin.001），UE 资产名是下划线
            material_textures.append({"material": material_name.replace(".", "_"), "texture": candidate})

instances = [str(path) for path in library.list_assets(DEST_FOLDER, recursive=False, include_folder=False)
             if isinstance(library.load_asset(str(path).split(".")[0]), unreal.MaterialInstanceConstant)]
material_results = []
for asset_path in instances:
    instance = library.load_asset(asset_path)
    short_name = str(asset_path).split(".")[-1]
    texture = next((entry["texture"] for entry in material_textures
                    if entry["material"] == short_name and entry["texture"] is not None), None)
    entry = {"material": short_name, "texture": texture.get_name() if texture else None}
    try:
        if mmd is not None:
            instance.set_editor_property("parent", mmd)
        if texture is not None:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(
                instance, TEXTURE_PARAMETER, texture)
        unreal.MaterialEditingLibrary.update_material_instance(instance)
        library.save_loaded_asset(instance)
        entry["ok"] = True
    except Exception as error:
        entry["error"] = str(error)[:200]
    material_results.append(entry)
step("materials", material_results)

report["ok"] = bool(imported) and not texture_errors
result = report
