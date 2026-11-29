# -*- coding: utf-8 -*-
"""父级绑定体检：导出 FBX 之前先跑它，把「引擎会错位」的物体找出来。

判据（和导出闸门 `parent_binding_sane` 同一套）：

    父级世界矩阵 × 物体本地变换  ==  物体真实世界位置？

Blender 自己还会再乘一个「父级逆矩阵」，所以按「保留变换」挂出来的物体在视口里看着正常，
但引擎/导出端只算「父级 × 本地」，原样导出会整体错位。差得多又不能用物体自身约束解释的，
就是这条闸门要拦的东西。

用法：

    blender -b -P parent_binding_check.py -- <文件.blend 或 目录> [--json 结果.json] [--all]

    --all   连「父级逆矩阵不是单位阵、但位置仍然对得上」的物体一起列出来（默认只列坏的）

退出码：只查单个文件且有问题时返回 1，方便脚本串联。
"""

import json
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fbx_common  # noqa: E402  （要在 sys.path 补好之后才能 import）


def parse_args():
    values = {"target": None, "json": None, "all": False}
    tokens = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--json" and index + 1 < len(tokens):
            values["json"] = tokens[index + 1]
            index += 2
            continue
        if token == "--all":
            values["all"] = True
            index += 1
            continue
        if not token.startswith("--") and values["target"] is None:
            values["target"] = token
        index += 1
    return values


def collect_blend_files(target):
    if os.path.isdir(target):
        found = []
        for base, _dirs, names in os.walk(target):
            for name in names:
                if name.lower().endswith(".blend"):
                    found.append(os.path.join(base, name))
        return sorted(found)
    return [target]


def format_row(row):
    return "      · %-34s 父级 %-26s 偏 %8.3f mm / %6.2f°" % (
        row["name"], row["parent"], row["translation_mm"], row["rotation_deg"])


def main():
    options = parse_args()
    if not options["target"]:
        print(__doc__)
        return

    files = collect_blend_files(options["target"])
    base_dir = options["target"] if os.path.isdir(options["target"]) else os.path.dirname(
        os.path.abspath(options["target"]))
    results = []

    for filepath in files:
        entry = {"file": filepath, "rel": os.path.relpath(filepath, base_dir)}
        try:
            bpy.ops.wm.open_mainfile(filepath=filepath)
            bpy.context.view_layer.update()
            scene = bpy.context.scene
            offenders, explained, keep_transform = fbx_common.parent_binding_offenders(scene)
            with_parent = sum(1 for obj in scene.objects if obj.parent is not None)
            entry.update({
                "ok": not offenders,
                "objects": len(scene.objects),
                "with_parent": with_parent,
                "offenders": offenders,
                "explained_by_constraints": explained,
                "keep_transform_count": len(keep_transform),
                "keep_transform_names": sorted(keep_transform),
            })
        except Exception as error:  # noqa: BLE001 - 单个文件失败不影响整体
            entry.update({"ok": None, "error": "%s: %s" % (type(error).__name__, error)})
        results.append(entry)

        if entry.get("error"):
            print("  ✗ %s —— 打不开：%s" % (entry["rel"], entry["error"]))
        elif entry["offenders"]:
            print("  ✗ %s：%d/%d 个有父级的物体绑定有问题（另 %d 个由约束解释）%s" % (
                entry["rel"], len(entry["offenders"]), entry["with_parent"],
                entry["explained_by_constraints"],
                "，%d 个带非单位逆矩阵" % entry["keep_transform_count"]
                if entry["keep_transform_count"] else ""))
            for row in entry["offenders"][:8]:
                print(format_row(row))
            if len(entry["offenders"]) > 8:
                print("      … 其余 %d 个见 JSON" % (len(entry["offenders"]) - 8))
        elif options["all"]:
            print("  ✓ %s：干净（%d 个父级，%d 个由约束解释）%s" % (
                entry["rel"], entry["with_parent"], entry["explained_by_constraints"],
                "，%d 个带非单位逆矩阵但位置一致" % entry["keep_transform_count"]
                if entry["keep_transform_count"] else ""))

    broken = [entry for entry in results if entry.get("ok") is False]
    unreadable = [entry for entry in results if entry.get("ok") is None]
    print("")
    print("父级绑定体检：%d 个文件，%d 个有问题，%d 个打不开，%d 个干净" % (
        len(results), len(broken), len(unreadable), len(results) - len(broken) - len(unreadable)))
    if broken:
        print("  " + "、".join(entry["rel"] for entry in broken))

    if options["json"]:
        json_path = options["json"]
        if not os.path.isabs(json_path):
            json_path = os.path.join(base_dir, json_path)
        with open(json_path, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=1)
        print("报告：%s" % json_path)

    if len(files) == 1 and broken:
        sys.exit(1)


main()
