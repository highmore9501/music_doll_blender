# common/data_path.py
"""汇总文件里引用的数据文件定位。

Rust 端写出的汇总文件（`.keyripple` / `.string_flow` / `.beatbloom` / `.bellows`
等）里只记数据文件的文件名，不记绝对路径，这样同一份产物换一台电脑、换一个
目录也能直接读。解析时按下面的顺序找，取第一个命中的：

1. 汇总文件所在目录（文件就放在它旁边）；
2. 汇总文件所在目录的子目录（递归）：整套 `output/` 被挪到一个新地方、
   汇总文件与数据文件的相对层级没变时走这一条；
3. 汇总文件的上一级目录及其子目录：Rust 端把汇总放在 `output/final_result/`、
   把数据放在 `output/animation/` 这类同级目录里，从上一级往下找就能碰到；
4. Blender 当前工程（.blend）所在目录及其子目录：文件被放在工程旁边时兜底。

绝对路径仍然原样认（老报告、作者手工改过的报告），不存在时退回按文件名找。
只认第一个命中的文件；找不到返回空串，由调用方给出具体的报错。
"""
from __future__ import annotations

import os

import bpy  # type: ignore

#: 递归搜索的最大目录层数（相对于搜索根目录）
MAX_SEARCH_DEPTH = 6

#: 单次搜索最多看多少个目录项，防止在超大目录上卡住
MAX_SCANNED_ENTRIES = 20000


def _normalized_name(name: str) -> str:
    """比较文件名用的大小写归一形式（Windows 上不区分大小写）。"""
    return os.path.normcase(name)


def _search_directory(root: str, target_name: str) -> str:
    """在 root 及其子目录里找 target_name；找到返回完整路径，找不到返回空串。"""
    if not root or not os.path.isdir(root):
        return ""

    normalized_target = _normalized_name(target_name)
    scanned_entries = 0
    pending_directories = [(root, 0)]

    while pending_directories:
        current_directory, current_depth = pending_directories.pop(0)
        try:
            with os.scandir(current_directory) as entries:
                directory_entries = sorted(entries, key=lambda entry: entry.name)
        except OSError:
            continue

        child_directories = []
        for entry in directory_entries:
            scanned_entries += 1
            if scanned_entries > MAX_SCANNED_ENTRIES:
                return ""
            try:
                if entry.is_file() and \
                        _normalized_name(entry.name) == normalized_target:
                    return os.path.abspath(entry.path)
                if entry.is_dir() and current_depth < MAX_SEARCH_DEPTH:
                    child_directories.append(
                        (entry.path, current_depth + 1))
            except OSError:
                continue

        pending_directories.extend(child_directories)

    return ""


def resolve_data_file(report_path: str, raw_path: str) -> str:
    """把汇总文件里的文件引用解析成本机路径；找不到返回空串。

    `raw_path` 可以是文件名、相对路径或绝对路径；`report_path` 是汇总文件本身。
    """
    if not raw_path:
        return ""

    raw_text = str(raw_path).strip()
    if not raw_text:
        return ""

    # 老报告里的绝对路径：本机还在就直接用
    if os.path.isabs(raw_text) and os.path.isfile(raw_text):
        return os.path.abspath(raw_text)

    if not report_path:
        return ""

    report_directory = os.path.dirname(os.path.abspath(report_path))
    file_name = os.path.basename(raw_text.replace("\\", "/"))

    # 1) 汇总文件旁边（保留相对子目录时也能直接命中）
    near_report = os.path.normpath(os.path.join(report_directory, raw_text))
    if os.path.isfile(near_report):
        return near_report

    # 2) 汇总文件所在目录的子目录
    found_path = _search_directory(report_directory, file_name)
    if found_path:
        return found_path

    # 3) 上一级目录及其子目录（output/final_result 与 output/animation 同级）
    parent_directory = os.path.dirname(report_directory)
    if parent_directory and parent_directory != report_directory:
        found_path = _search_directory(parent_directory, file_name)
        if found_path:
            return found_path

    # 4) 当前 Blender 工程所在目录
    blend_file_path = getattr(bpy.data, "filepath", "") or ""
    if blend_file_path:
        found_path = _search_directory(
            os.path.dirname(os.path.abspath(blend_file_path)), file_name)
        if found_path:
            return found_path

    return ""


def resolve_from_data(data: dict, report_path: str, key: str) -> str:
    """从已读出的 JSON 里取 `key` 并解析成本机路径；缺失或找不到返回空串。"""
    raw_path = data.get(key, "") if isinstance(data, dict) else ""
    if not isinstance(raw_path, str):
        return ""
    return resolve_data_file(report_path, raw_path)
