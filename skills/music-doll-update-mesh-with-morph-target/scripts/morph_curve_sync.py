"""检查 MusicDoll 网格的 Morph Target 曲线链路，并可补齐 Skeleton 曲线元数据。

在 Unreal 编辑器里运行（作业投递器 / -run=pythonscript）。
配置读取顺序：环境变量 MORPH_CURVE_CONFIG，或脚本同目录的 morph_curve_config.json。
mode=check 只读；mode=fix 才补 Skeleton 的 Morph Target 标记并保存。
"""

import json
import os
import traceback
from datetime import datetime

import unreal

CONFIG_FILENAME = "morph_curve_config.json"
REPORT_FOLDER = "MorphCurveSync"
REPORT_NAME = "morph_curve_sync.json"

try:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    SCRIPT_DIR = None
CONFIG_PATH = os.environ.get("MORPH_CURVE_CONFIG") or os.path.join(
    SCRIPT_DIR or "", CONFIG_FILENAME
)


def unique_names(raw_names):
    """保留原始顺序去重，同时返回重复出现的名字。"""
    unique_values = []
    duplicate_values = []
    seen_values = set()
    for raw_name in raw_names:
        name = str(raw_name)
        if name in seen_values:
            duplicate_values.append(name)
        else:
            seen_values.add(name)
            unique_values.append(name)
    return unique_values, duplicate_values


def load_config():
    if not CONFIG_PATH or not os.path.isfile(CONFIG_PATH):
        raise FileNotFoundError("找不到配置：%s" % CONFIG_PATH)
    with open(CONFIG_PATH, "r", encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict):
        raise ValueError("配置顶层必须是 JSON 对象")
    return config


def asset_file_info(object_path):
    """把 /Game/... 对象路径换算成磁盘上的 .uasset 信息。"""
    info = {"path": None, "exists": False}
    try:
        package_path = str(object_path).split(".")[0]
        if not package_path.startswith("/Game/"):
            return info
        content_dir = unreal.Paths.convert_relative_path_to_full(
            unreal.Paths.project_content_dir()
        )
        relative_parts = package_path[len("/Game/"):].split("/")
        file_path = os.path.join(content_dir, *relative_parts) + ".uasset"
        info["path"] = file_path.replace("\\", "/")
        if os.path.isfile(file_path):
            modified_at = os.path.getmtime(file_path)
            info.update({
                "exists": True,
                "size": os.path.getsize(file_path),
                "mtime_epoch": modified_at,
                "mtime": datetime.fromtimestamp(modified_at).strftime("%Y-%m-%d %H:%M:%S"),
            })
    except Exception:
        info["error"] = traceback.format_exc()[-400:]
    return info


def read_curve_meta(skeleton):
    raw_names = [str(name) for name in skeleton.get_curve_meta_data_names()]
    meta_names, duplicate_names = unique_names(raw_names)
    flags = {
        name: bool(skeleton.get_curve_meta_data_morph_target(name)) for name in meta_names
    }
    reported_count = int(skeleton.get_num_curve_meta_data())
    return {
        "names": meta_names,
        "flags": flags,
        "reported_count": reported_count,
        "duplicate_names": duplicate_names,
    }


def registry_curve_summary(asset, mesh_morph_names):
    summary = {"available": False}
    try:
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        asset_path = asset.get_path_name()
        asset_data = registry.get_asset_by_object_path(asset_path)
        if not asset_data or not asset_data.is_valid():
            asset_data = registry.get_asset_by_package_name(asset_path.split(".")[0])
        if not asset_data or not asset_data.is_valid():
            summary["error"] = "AssetRegistry 中找不到该资产"
            return summary
        tag_value = str(asset_data.get_tag_value("CurveNameList"))
        tag_names = [name for name in tag_value.split(";") if name]
        summary.update({
            "available": True,
            "curve_name_tag_count": len(tag_names),
            "morph_names_missing_from_tag": sorted(set(mesh_morph_names) - set(tag_names)),
        })
    except Exception:
        summary["error"] = traceback.format_exc()[-400:]
    return summary


def read_control_rig(rig_path, mesh_morph_names):
    info = {
        "path": rig_path,
        "loaded": False,
        "curve_count": 0,
        "mesh_morphs_missing_from_rig": [],
        "extra_curve_count": 0,
        "covers_all_mesh_morphs": False,
        "curve_names": [],
    }
    rig = unreal.load_asset(rig_path)
    if rig is None:
        info["error"] = "Control Rig 资产加载失败"
        return info
    info["loaded"] = True
    try:
        hierarchy = rig.get_editor_property("hierarchy")
        curve_names = [str(key.name) for key in hierarchy.get_curves()]
        curve_name_set = set(curve_names)
        missing_names = sorted(set(mesh_morph_names) - curve_name_set)
        info.update({
            "curve_names": curve_names,
            "curve_count": len(curve_names),
            "mesh_morphs_missing_from_rig": missing_names,
            "extra_curve_count": len(curve_name_set - set(mesh_morph_names)),
            "covers_all_mesh_morphs": len(missing_names) == 0,
        })
    except Exception:
        info["error"] = traceback.format_exc()[-600:]
    return info


def write_report(report, details, mesh_name):
    try:
        saved_dir = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir())
        report_dir = os.path.join(saved_dir, REPORT_FOLDER)
        os.makedirs(report_dir, exist_ok=True)
        base_name = mesh_name or "morph_curve_sync"
        report_path = os.path.join(report_dir, base_name + ".json")
        payload = {"result": report, "details": details}
        temporary_path = report_path + ".tmp"
        with open(temporary_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)
        os.replace(temporary_path, report_path)
        return report_path.replace("\\", "/")
    except Exception:
        return None


def run_sync(config):
    mode = str(config.get("mode", "check") or "check").strip().lower()
    if mode not in ("check", "fix"):
        raise ValueError("mode 只能是 check 或 fix，收到：%s" % mode)

    mesh_path = str(config.get("mesh") or "").strip()
    if not mesh_path:
        raise ValueError("配置缺少 mesh 路径")

    mesh = unreal.load_asset(mesh_path)
    if mesh is None:
        raise RuntimeError("找不到 Mesh 资产：%s" % mesh_path)
    mesh_class = mesh.get_class().get_name()
    if mesh_class != "SkeletalMesh":
        raise RuntimeError("目标资产不是 SkeletalMesh，而是 %s" % mesh_class)

    morph_raw_names = [str(name) for name in mesh.get_all_morph_target_names()]
    morph_names, duplicate_morph_names = unique_names(morph_raw_names)
    morph_set = set(morph_names)

    mesh_skeleton = mesh.get_editor_property("skeleton")
    if mesh_skeleton is None:
        raise RuntimeError("Mesh 没有 Skeleton，无法检查 Morph Target 曲线链路")

    configured_skeleton_path = str(config.get("skeleton") or "").strip()
    if configured_skeleton_path:
        configured_skeleton = unreal.load_asset(configured_skeleton_path)
        if configured_skeleton is None:
            raise RuntimeError("找不到配置指定的 Skeleton：%s" % configured_skeleton_path)
        if configured_skeleton.get_path_name() != mesh_skeleton.get_path_name():
            raise RuntimeError(
                "配置的 Skeleton 与 Mesh 实际绑定的不是同一个：%s != %s"
                % (configured_skeleton.get_path_name(), mesh_skeleton.get_path_name())
            )

    skeleton = mesh_skeleton

    report = {
        "ok": False,
        "fully_ready": False,
        "mode": mode,
        "config_path": str(CONFIG_PATH).replace("\\", "/"),
        "mesh": {},
        "expected_morphs": {},
        "skeleton": {},
        "control_rig": None,
        "registry": {},
        "checks": {},
        "errors": [],
        "warnings": [],
        "report_file": None,
    }
    details = {}

    report["mesh"] = {
        "path": mesh.get_path_name(),
        "class": mesh_class,
        "morph_target_count": len(morph_names),
        "duplicate_morph_target_names": duplicate_morph_names,
        "skeleton": mesh_skeleton.get_path_name(),
        "sample_first": morph_raw_names[:5],
        "sample_last": morph_raw_names[-5:],
    }
    details["mesh_morph_target_names"] = morph_raw_names

    if not morph_names:
        report["errors"].append(
            "Mesh 没有任何 morph target：先检查 FBX 是否真的带形态键、import_morph_targets 是否打开、"
            "以及是否被导成了 StaticMesh。"
        )
    if duplicate_morph_names:
        report["warnings"].append(
            "Mesh 返回了重复的 morph target 名：%s"
            % ", ".join(sorted(set(duplicate_morph_names))[:20])
        )

    raw_expected = config.get("expected_morphs") or []
    if not isinstance(raw_expected, list):
        raise ValueError("expected_morphs 必须是字符串数组")
    expected_names, duplicate_expected_names = unique_names(
        [str(name) for name in raw_expected]
    )
    ignored_basis_names = [
        name for name in expected_names if name.strip().lower() == "basis"
    ]
    expected_names = [
        name for name in expected_names if name.strip().lower() != "basis"
    ]
    expected_set = set(expected_names)
    expected_provided = bool(expected_names)
    missing_expected = sorted(expected_set - morph_set)
    unexpected_morphs = sorted(morph_set - expected_set) if expected_provided else []

    report["expected_morphs"] = {
        "provided": expected_provided,
        "count": len(expected_names),
        "ignored_basis_names": ignored_basis_names,
        "duplicate_names": duplicate_expected_names,
        "missing_from_mesh": missing_expected,
        "extra_on_mesh_count": len(unexpected_morphs),
        "extra_on_mesh_sample": unexpected_morphs[:20],
    }
    details["expected_morph_names"] = expected_names
    if missing_expected:
        report["errors"].append(
            "Mesh 缺少 %d 个期望的 morph target：%s"
            % (len(missing_expected), ", ".join(missing_expected[:30]))
        )
    if expected_provided and unexpected_morphs:
        report["warnings"].append(
            "Mesh 上另有 %d 个不在 expected_morphs 里的 morph target：%s"
            % (len(unexpected_morphs), ", ".join(unexpected_morphs[:30]))
        )

    meta_before = read_curve_meta(skeleton)
    meta_names_before = meta_before["names"]
    meta_name_set_before = set(meta_names_before)
    flags_before = meta_before["flags"]
    missing_meta = sorted(morph_set - meta_name_set_before)
    false_flags = sorted(
        name for name in (morph_set & meta_name_set_before) if not flags_before[name]
    )
    needs_fix = sorted(set(missing_meta) | set(false_flags))
    meta_not_in_mesh = sorted(meta_name_set_before - morph_set)

    report["skeleton"] = {
        "path": skeleton.get_path_name(),
        "meta_count_before": meta_before["reported_count"],
        "meta_name_count_before": len(meta_names_before),
        "morph_flag_true_count_before": sum(
            1 for flag in flags_before.values() if flag
        ),
        "duplicate_meta_names_before": meta_before["duplicate_names"],
        "missing_morph_curve_meta": missing_meta,
        "mesh_morph_flag_false": false_flags,
        "needs_fix_count": len(needs_fix),
        "meta_entries_not_in_mesh_count": len(meta_not_in_mesh),
        "meta_entries_not_in_mesh_sample": meta_not_in_mesh[:20],
    }
    if meta_before["reported_count"] != len(meta_names_before):
        report["warnings"].append(
            "Skeleton 的 get_num_curve_meta_data()=%d 与名字数量 %d 不一致。"
            % (meta_before["reported_count"], len(meta_names_before))
        )
    if meta_before["duplicate_names"]:
        report["warnings"].append("Skeleton 曲线元数据返回了重复名字。")
    details["skeleton_curve_meta_names_before"] = meta_names_before

    rig_curve_names = []
    control_rig_path = str(config.get("control_rig") or "").strip()
    if control_rig_path:
        rig_info = read_control_rig(control_rig_path, morph_set)
        rig_curve_names = rig_info.pop("curve_names")
        report["control_rig"] = rig_info
        details["control_rig_curve_names"] = rig_curve_names
        if not rig_info.get("loaded"):
            report["errors"].append(
                "找不到 Control Rig 资产：%s（路径填错的话改配置；不需要检查 rig 就把 control_rig 留空）"
                % control_rig_path
            )
        elif rig_info.get("error"):
            report["warnings"].append(
                "读取 Control Rig 的 hierarchy 曲线失败：%s" % rig_info["error"].splitlines()[-1]
            )
        elif rig_info["mesh_morphs_missing_from_rig"]:
            report["warnings"].append(
                "Control Rig 缺 %d 条与 Mesh 同名的曲线，它们没有 rig 驱动：%s"
                % (
                    len(rig_info["mesh_morphs_missing_from_rig"]),
                    ", ".join(rig_info["mesh_morphs_missing_from_rig"][:30]),
                )
            )

    added_names = []
    flagged_names = []
    add_returned_false = []
    saved = None
    fix_blocked = False
    if mode == "fix" and needs_fix:
        for curve_name in missing_meta:
            try:
                if bool(skeleton.add_curve_meta_data(curve_name, False)):
                    added_names.append(curve_name)
                else:
                    add_returned_false.append(curve_name)
            except Exception:
                report["errors"].append(
                    "添加曲线元数据失败（%s）：%s"
                    % (curve_name, traceback.format_exc()[-500:])
                )
                fix_blocked = True
        for curve_name in needs_fix:
            try:
                skeleton.set_curve_meta_data_morph_target(curve_name, True)
                flagged_names.append(curve_name)
            except Exception:
                report["errors"].append(
                    "设置 Morph Target 标记失败（%s）：%s"
                    % (curve_name, traceback.format_exc()[-500:])
                )
                fix_blocked = True

        meta_after = read_curve_meta(skeleton)
        meta_names_after = meta_after["names"]
        flags_after = meta_after["flags"]
        missing_after = sorted(morph_set - set(meta_names_after))
        false_after = sorted(
            name for name in (morph_set & set(meta_names_after)) if not flags_after[name]
        )
        lost_meta = sorted(meta_name_set_before - set(meta_names_after))
        changed_existing_flags = []
        for name, old_flag in flags_before.items():
            expected_flag = True if name in needs_fix else old_flag
            if flags_after.get(name) != expected_flag:
                changed_existing_flags.append(name)
        if missing_after:
            report["errors"].append(
                "修复后仍有 %d 个 morph target 没有曲线元数据。" % len(missing_after)
            )
            fix_blocked = True
        if false_after:
            report["errors"].append(
                "修复后仍有 %d 个 morph target 的标记不是 true。" % len(false_after)
            )
            fix_blocked = True
        if lost_meta:
            report["errors"].append(
                "修复过程中丢失了原有曲线元数据：%s" % ", ".join(lost_meta[:30])
            )
            fix_blocked = True
        if changed_existing_flags:
            report["errors"].append(
                "修复意外改动了其他曲线的标记：%s" % ", ".join(changed_existing_flags[:30])
            )
            fix_blocked = True
        if not fix_blocked:
            try:
                saved = bool(unreal.EditorAssetLibrary.save_loaded_asset(skeleton, False))
            except Exception:
                saved = False
                report["errors"].append(
                    "保存 Skeleton 时抛出异常：%s" % traceback.format_exc()[-500:]
                )
            if not saved:
                report["errors"].append("save_loaded_asset 返回 false，Skeleton 没保存成功。")
    else:
        meta_after = meta_before
        meta_names_after = meta_names_before
        flags_after = flags_before
        missing_after = missing_meta
        false_after = false_flags
        lost_meta = []
        changed_existing_flags = []

    report["skeleton"].update({
        "meta_count_after": meta_after["reported_count"],
        "meta_name_count_after": len(meta_names_after),
        "morph_flag_true_count_after": sum(
            1 for flag in flags_after.values() if flag
        ),
        "missing_morph_curve_meta_after": missing_after,
        "mesh_morph_flag_false_after": false_after,
        "lost_meta_names": lost_meta,
        "changed_existing_flags": changed_existing_flags,
    })
    if mode == "fix":
        report["skeleton"].update({
            "fix_requested": True,
            "fix_performed": bool(needs_fix) and not fix_blocked,
            "added_count": len(added_names),
            "added": added_names,
            "flagged_count": len(flagged_names),
            "flagged": flagged_names,
            "add_returned_false": add_returned_false,
            "saved": saved,
        })
        if needs_fix and not fix_blocked and saved:
            report["skeleton"]["asset_file_after_save"] = asset_file_info(
                skeleton.get_path_name()
            )
        elif not needs_fix:
            report["skeleton"]["note"] = "没有需要补的标记，未保存。"
    else:
        report["skeleton"].update({
            "fix_requested": False,
            "fix_performed": False,
            "added_count": 0,
            "added": [],
            "flagged_count": 0,
            "flagged": [],
            "add_returned_false": [],
            "saved": None,
        })

    details["skeleton_curve_meta_names_after"] = meta_names_after

    report["registry"] = {
        "skeleton_curve_name_tag": registry_curve_summary(skeleton, morph_set),
    }

    metadata_complete_before = not missing_meta and not false_flags
    metadata_complete_after = not missing_after and not false_after and not lost_meta
    control_rig_ok = None
    if report["control_rig"] is not None:
        control_rig_info = report["control_rig"]
        control_rig_ok = bool(
            control_rig_info.get("loaded")
            and control_rig_info.get("covers_all_mesh_morphs")
        )

    save_ok = True
    if mode == "fix" and needs_fix:
        save_ok = saved is True and not fix_blocked

    expected_ok = not missing_expected
    report["checks"] = {
        "mesh_loaded": True,
        "mesh_has_morph_targets": bool(morph_names),
        "expected_morphs_present": expected_ok if expected_provided else None,
        "metadata_complete_before": metadata_complete_before,
        "metadata_needs_fix": bool(needs_fix),
        "metadata_complete_after": metadata_complete_after,
        "metadata_fix_saved": saved if mode == "fix" and needs_fix else None,
        "control_rig_loaded": None
        if report["control_rig"] is None
        else bool(report["control_rig"].get("loaded")),
        "control_rig_covers_all_morphs": control_rig_ok,
    }

    report["ok"] = bool(
        not report["errors"]
        and bool(morph_names)
        and expected_ok
        and metadata_complete_after
        and save_ok
    )
    report["fully_ready"] = bool(
        report["ok"] and (control_rig_ok is not False)
    )
    return report, details


def main():
    mesh_name = None
    try:
        config = load_config()
        report, details = run_sync(config)
        mesh_path = str(config.get("mesh") or "").strip()
        if mesh_path:
            mesh_name = mesh_path.rsplit("/", 1)[-1].split(".")[0]
        report_path = write_report(report, details, mesh_name)
        report["report_file"] = report_path
        if report_path:
            unreal.log("MorphCurveSync report written: " + report_path)
        else:
            report["warnings"].append("检查完成，但写入报告文件失败。")
        return report
    except Exception:
        error_report = {
            "ok": False,
            "fully_ready": False,
            "errors": ["脚本执行失败"],
            "fatal": traceback.format_exc(),
            "config_path": str(CONFIG_PATH).replace("\\", "/"),
        }
        report_path = write_report(error_report, {}, mesh_name)
        error_report["report_file"] = report_path
        return error_report


# 被别的 UE 脚本 import 时可只取函数、不执行 main；与其它技能脚本的约定一致。
if not os.environ.get("MORPH_CURVE_IMPORT_ONLY"):
    result = main()
