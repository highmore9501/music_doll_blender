# common/activity_visibility.py
"""把 Rust 输出的活动曲线写进 Blender，并生成可见性驱动。

Rust 只负责「在不在演奏」：0 = 休息，1 = 演奏中。这里把它展开成两条曲线：

- `activity_curve`：原始 0/1 语义，保留给乐器自己的逻辑；
- `visibility_curve`：快速开关 × 慢速包络生成的 0/1 可见性，驱动每个物体的
  `hide_viewport` / `hide_render`。

Blender 的父子可见性不会自动传递，所以不能只隐藏演奏者根物体；这里遍历
演奏者集合，逐个物体加驱动。`controller_root` 是这条链路的主载体。

快速开关的半周期是 0.05 秒，慢速包络用 3 秒完成 0→1（出现）或 1→0（消失）。
可见性属性是 bool，不能写 0.37 这样的中间值，所以这里只生成 0/1 关键点。
关键点不是等距的：每个半周期保留一个上升沿，下降沿随包络后移（出现）或
前移（消失），于是 1 的区间变长、0 的区间变短。只把所有关键点整体加密，
只会让闪烁变快，1 和 0 的比例仍然是 50%。

不勾选「写入活动曲线」时不使用 Rust 给出的活动 / 不活动分段，而是写入
全程为 1 的活动曲线和全程为 1 的可见性曲线，演奏者整段都在活动、全程显示。
"""
from __future__ import annotations

import json
import math
import os

import bpy  # type: ignore

from . import animation_utils, data_path, performer_utils

ACTIVITY_CURVE_PROP = "activity_curve"
VISIBILITY_CURVE_PROP = "visibility_curve"

FLICKER_HALF_PERIOD_SECONDS = 0.05
APPEAR_SECONDS = 3.0
DISAPPEAR_SECONDS = 3.0
MIN_VISIBLE_FRAMES = 1

# 不写入活动曲线时使用的等价数据：整条时间轴都处于活动状态。
ALWAYS_ACTIVE_POINTS = [(0.0, 1.0)]

_ACTIVITY_MANIFEST_KEYS = (
    "activity_curve_path",
    "activity_curve_file",
    "activity_curve",
)
_VISIBILITY_DRIVER_EXPRESSION = "1.0 if visibility < 0.5 else 0.0"
_VISIBILITY_DATA_PATHS = ("hide_viewport", "hide_render")


def load_activity_curve(file_path: str) -> list[tuple[float, float]]:
    """读取 `[{"frame": …, "value": …}]`；文件不存在或内容为空时返回空列表。"""
    if not file_path or not os.path.exists(file_path):
        return []

    try:
        with open(file_path, "r", encoding="utf-8") as file_handle:
            raw_points = json.load(file_handle)
    except (OSError, ValueError):
        return []

    if not isinstance(raw_points, list):
        return []

    points: list[tuple[float, float]] = []
    for raw_point in raw_points:
        if not isinstance(raw_point, dict):
            continue
        frame_value = raw_point.get("frame")
        activity_value = raw_point.get("value")
        if not isinstance(frame_value, (int, float)):
            continue
        if not isinstance(activity_value, (int, float)):
            continue
        if not math.isfinite(frame_value) or not math.isfinite(activity_value):
            continue
        points.append((float(frame_value), max(0.0, min(1.0, float(activity_value)))))

    points.sort(key=lambda point: point[0])
    return points


def activity_curve_path_from_manifest(manifest_path: str) -> str:
    """从任意 MusicDoll 汇总文件里找活动曲线路径；找不到返回空串。"""
    if not manifest_path or not os.path.exists(manifest_path):
        return ""

    try:
        with open(manifest_path, "r", encoding="utf-8") as file_handle:
            manifest_data = json.load(file_handle)
    except (OSError, ValueError):
        return ""

    if not isinstance(manifest_data, dict):
        return ""

    for manifest_key in _ACTIVITY_MANIFEST_KEYS:
        raw_path = manifest_data.get(manifest_key)
        if isinstance(raw_path, str) and raw_path:
            resolved_path = data_path.resolve_data_file(manifest_path, raw_path)
            if resolved_path:
                return resolved_path
            return ""

    # BellowsPulse 等清单把它们放在 animation_paths 数组里。
    animation_paths = manifest_data.get("animation_paths")
    if isinstance(animation_paths, list):
        for raw_path in animation_paths:
            if isinstance(raw_path, str) and raw_path.endswith(".activity_curve"):
                resolved_path = data_path.resolve_data_file(
                    manifest_path, raw_path)
                if resolved_path:
                    return resolved_path

    return ""


def _scene_fps() -> float:
    scene = bpy.context.scene
    fps_base = float(scene.render.fps_base) if scene.render.fps_base else 1.0
    return float(scene.render.fps) / fps_base


def _extract_activity_intervals(
    points: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """把 0/1 曲线里的连续 1 段提取成 (开始帧, 结束帧)。

    结束帧取「回到 0 的那个点」，不是最后一个 1；否则稀疏曲线（只有首尾两个
    采样点）的平台会被压成零长度。
    """
    intervals: list[tuple[float, float]] = []
    interval_start: float | None = None
    interval_end: float | None = None

    for frame_value, activity_value in points:
        if activity_value >= 0.5:
            if interval_start is None:
                interval_start = frame_value
            interval_end = frame_value
        elif interval_start is not None:
            intervals.append((interval_start, frame_value))
            interval_start = None
            interval_end = None

    if interval_start is not None and interval_end is not None:
        intervals.append((interval_start, interval_end))

    return intervals


def build_visibility_curve(
    points: list[tuple[float, float]],
    fps: float,
) -> list[tuple[float, float]]:
    """把活动曲线展开成 0/1 可见性关键点（按帧采样后压掉重复状态）。"""
    intervals = _extract_activity_intervals(points)
    if not intervals:
        return []

    half_period_frames = max(1.0, FLICKER_HALF_PERIOD_SECONDS * fps)
    period_frames = half_period_frames * 2.0
    appear_frames = APPEAR_SECONDS * fps
    disappear_frames = DISAPPEAR_SECONDS * fps

    visibility_keys: list[tuple[float, float]] = []
    last_state: float | None = None

    def add_key(frame_value: float, visible_value: float) -> None:
        nonlocal last_state
        if last_state == visible_value:
            return
        visibility_keys.append((float(frame_value), float(visible_value)))
        last_state = visible_value

    add_key(0.0, 0.0)

    for interval_start, interval_end in intervals:
        appear_start = max(0.0, interval_start - appear_frames)
        add_key(appear_start, 0.0)
        _sample_pwm_window(
            add_key, appear_start, interval_start, 0.0, 1.0, period_frames,
            min_visible_frames=MIN_VISIBLE_FRAMES)
        add_key(interval_start, 1.0)
        add_key(interval_end, 1.0)

        disappear_end = interval_end + disappear_frames
        _sample_pwm_window(
            add_key, interval_end, disappear_end, 1.0, 0.0, period_frames,
            min_visible_frames=MIN_VISIBLE_FRAMES)
        add_key(disappear_end, 0.0)

    return visibility_keys


def _sample_pwm_window(
    add_key,
    window_start: float,
    window_end: float,
    envelope_start: float,
    envelope_end: float,
    period_frames: float,
    min_visible_frames: float,
) -> None:
    """按帧采样一个 PWM 窗口：周期内前 g 比例显示，g 从 envelope_start 过渡到 envelope_end。"""
    if window_end <= window_start or period_frames <= 0.0:
        return

    window_length = window_end - window_start
    frame_value = math.ceil(window_start)
    while frame_value < window_end:
        progress = (frame_value - window_start) / window_length
        envelope = envelope_start + (envelope_end - envelope_start) * progress
        on_frames = envelope * period_frames
        if on_frames < min_visible_frames:
            on_frames = 0.0
        elif period_frames - on_frames < min_visible_frames:
            on_frames = period_frames

        phase = (frame_value - window_start) % period_frames
        visible = 1.0 if phase < on_frames else 0.0
        add_key(frame_value, visible)
        frame_value += 1.0


def _write_custom_property_curve(
    target_object,
    property_name: str,
    points: list[tuple[float, float]],
    constant_interpolation: bool,
) -> None:
    """把关键点写到对象自定义属性的 fcurve 上（先清掉旧点）。"""
    if target_object is None:
        return
    if not target_object.animation_data:
        target_object.animation_data_create()
    animation_utils.get_or_create_action(
        target_object, f"{target_object.name}_anim")
    if property_name not in target_object:
        target_object[property_name] = 1.0

    fcurve = animation_utils.get_or_create_fcurve(
        target_object, f'["{property_name}"]')
    if fcurve is None:
        return

    fcurve.keyframe_points.clear()
    if points:
        fcurve.keyframe_points.add(count=len(points))
        for point, (frame_value, curve_value) in zip(fcurve.keyframe_points, points):
            point.co = (float(frame_value), float(curve_value))
            point.interpolation = 'CONSTANT' if constant_interpolation else 'BEZIER'
            if not constant_interpolation:
                point.handle_left_type = 'VECTOR'
                point.handle_right_type = 'VECTOR'
    fcurve.update()


def _iter_collection_objects(collection):
    seen_names: set[str] = set()

    def visit(current_collection):
        for collection_object in current_collection.objects:
            if collection_object.name in seen_names:
                continue
            seen_names.add(collection_object.name)
            yield collection_object
        for child_collection in current_collection.children:
            yield from visit(child_collection)

    yield from visit(collection)


def _is_our_visibility_driver(
    driver_fcurve,
    controller_root,
    property_name: str,
) -> bool:
    driver = driver_fcurve.driver
    if driver is None or len(driver.variables) != 1:
        return False
    variable = driver.variables[0]
    if variable.type != 'SINGLE_PROP' or len(variable.targets) != 1:
        return False
    target = variable.targets[0]
    return (
        target.id == controller_root
        and target.data_path == f'["{property_name}"]'
    )


def _remove_our_visibility_drivers(
    target_object,
    controller_root,
    property_name: str,
) -> None:
    animation_data = target_object.animation_data
    if animation_data is None:
        return
    for driver_fcurve in list(animation_data.drivers):
        if driver_fcurve.data_path not in _VISIBILITY_DATA_PATHS:
            continue
        if _is_our_visibility_driver(driver_fcurve, controller_root, property_name):
            target_object.driver_remove(driver_fcurve.data_path)


def _add_visibility_driver(
    target_object,
    data_path: str,
    controller_root,
    property_name: str,
) -> None:
    target_object.driver_remove(data_path)
    driver_fcurve = target_object.driver_add(data_path)
    driver = driver_fcurve.driver
    driver.type = 'SCRIPTED'

    variable = driver.variables.new()
    variable.name = "visibility"
    variable.type = 'SINGLE_PROP'
    variable.targets[0].id = controller_root
    variable.targets[0].data_path = f'["{property_name}"]'
    driver.expression = _VISIBILITY_DRIVER_EXPRESSION


def apply_activity_visibility(
    points: list[tuple[float, float]],
    suffix: str,
    performer=None,
    always_active: bool = False,
) -> bool:
    """写入活动曲线与可见性驱动；找不到 controller_root 时返回 False。

    `always_active=True` 时不按活动区间生成闪烁与淡入淡出，可见性全程为 1，
    驱动后就是全程可见。
    """
    if not points:
        return False

    if performer is None:
        performer = performer_utils.get_performer(suffix)
    if performer is None or performer.collection is None:
        print(f"未找到演奏者 {suffix!r}，跳过活动曲线可见性")
        return False

    controller_root = bpy.data.objects.get(
        performer_utils.resolve("controller_root", suffix))
    if controller_root is None:
        print(f"未找到 {performer_utils.resolve('controller_root', suffix)}，跳过活动曲线可见性")
        return False

    # 原始语义曲线：保留给乐器自己的逻辑（例如管乐的休息偏移）。
    _write_custom_property_curve(
        controller_root, ACTIVITY_CURVE_PROP, points,
        constant_interpolation=False)

    if always_active:
        visibility_points = [(0.0, 1.0)]
    else:
        fps = _scene_fps()
        visibility_points = build_visibility_curve(points, fps)
    _write_custom_property_curve(
        controller_root, VISIBILITY_CURVE_PROP, visibility_points,
        constant_interpolation=True)

    for target_object in _iter_collection_objects(performer.collection):
        if target_object == controller_root:
            continue
        if target_object.type in {"CAMERA", "LIGHT", "SPEAKER"}:
            continue
        _remove_our_visibility_drivers(
            target_object, controller_root, VISIBILITY_CURVE_PROP)
        for data_path in _VISIBILITY_DATA_PATHS:
            _add_visibility_driver(
                target_object, data_path, controller_root, VISIBILITY_CURVE_PROP)

    bpy.context.view_layer.update()
    print(
        f"活动曲线可见性已写入：{controller_root.name}，"
        f"{len(points)} 个语义点 / {len(visibility_points)} 个可见性点"
    )
    return True


def apply_from_manifest(
    manifest_path: str,
    suffix: str,
    write_activity_curve: bool = True,
    performer=None,
) -> bool:
    """从汇总文件读活动曲线并写入。

    `write_activity_curve=False` 时不读产物里的活动 / 不活动分段，而是写入
    「全程都在活动」的等价曲线：活动曲线全程为 1、人物全程显示。
    """
    if not write_activity_curve:
        return apply_activity_visibility(
            ALWAYS_ACTIVE_POINTS, suffix, performer=performer,
            always_active=True)

    curve_path = activity_curve_path_from_manifest(manifest_path)
    if not curve_path:
        print(f"活动曲线：{manifest_path} 里没有 activity_curve_path，跳过")
        return False

    points = load_activity_curve(curve_path)
    if not points:
        print(f"活动曲线为空或读不出：{curve_path}")
        return False

    return apply_activity_visibility(points, suffix, performer=performer)
