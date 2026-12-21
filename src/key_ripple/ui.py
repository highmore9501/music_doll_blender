# key_ripple/ui.py
"""KeyRipple 乐器模块 —— 面板与算子（迁移自 key_ripple_blender/__init__.py）

- 去掉全局缓存实例，改为无状态化：配置从骨骼读取、面板为编辑入口（提交时写回骨骼）；
- 公共演奏者选择/骨骼/乐器/路径改调 common.ui_utils；
- 工具下拉 = 公共工具 + KeyRipple 独有工具。
"""

import os

import bpy  # type: ignore
from bpy.types import Panel, Operator, PropertyGroup  # type: ignore
from bpy.props import (  # type: ignore
    IntProperty,
    StringProperty,
    PointerProperty,
    EnumProperty,
)

from ..common import ui_utils
from ..common import performer_utils
from ..common import activity_visibility
from ..common import i18n
from ..common.tools import COMMON_TOOLS
from .config import KeyRipple, HandType, KeyType, PositionType
from .state import save_state, load_state
from .io import export_avatar, import_avatar
from .animation import make_animation_from_keyripple
from .tools import INSTRUMENT_TOOLS

T = i18n.T
bl_label_set = i18n.bl_label_set


# 该乐器的工具列表 = 公共工具 + 乐器独有工具
TOOLS = COMMON_TOOLS + INSTRUMENT_TOOLS

# 配置存骨骼的自定义属性键
_CONFIG_KEY = "key_ripple_config"

# 正在把骨骼配置回填到面板：此时面板属性的 update 回调不写回骨骼
_IS_SYNCING_CONFIG = False


# ── 配置读取/写回（无状态化） ────────────────────────────────

def _load_config_from_skeleton(skeleton) -> dict:
    """从骨骼读取 KeyRipple 初始化配置（缺省用默认值）"""
    defaults = {
        "one_hand_finger_number": 5,
        "leftest_position": 28,
        "left_position": 40,
        "middle_left_position": 52,
        "middle_right_position": 76,
        "right_position": 88,
        "rightest_position": 100,
        "min_key": 21,
        "max_key": 108,
        "hand_range": 12,
    }
    if skeleton is None:
        return defaults
    data = skeleton.get(_CONFIG_KEY)
    if not data:
        return defaults
    import json
    try:
        stored = json.loads(data)
    except (json.JSONDecodeError, TypeError):
        return defaults
    merged = dict(defaults)
    merged.update({k: v for k, v in stored.items() if k in defaults})
    return merged


def _save_config_to_skeleton(skeleton, config: dict) -> None:
    """把 KeyRipple 初始化配置写回骨骼"""
    if skeleton is None:
        return
    import json
    skeleton[_CONFIG_KEY] = json.dumps(config, ensure_ascii=False)


# 面板上属于「初始化配置」的字段：与骨骼上 `key_ripple_config` 的键一一对应
_CONFIG_FIELDS = (
    "one_hand_finger_number",
    "leftest_position",
    "left_position",
    "middle_left_position",
    "middle_right_position",
    "right_position",
    "rightest_position",
    "min_key",
    "max_key",
    "hand_range",
)


def _config_from_props(props) -> dict:
    """把面板上的初始化配置读成 dict（面板上没有的字段跳过）"""
    return {
        field: getattr(props, field)
        for field in _CONFIG_FIELDS
        if hasattr(props, field)
    }


def _get_key_ripple(props, suffix="", skeleton=None):
    """按初始化配置构造 KeyRipple 实例。

    配置的编辑入口是面板属性、存储处是骨骼上的自定义属性；两者只可能在
    「面板改过、还没写回骨骼」的窗口里不一致，所以这里以面板为准，
    读不到面板（无 UI 上下文的批量调用）时才退回骨骼上那份。
    """
    config = _load_config_from_skeleton(skeleton)
    if props is not None:
        config.update(_config_from_props(props))
    return KeyRipple(
        config["one_hand_finger_number"],
        config["leftest_position"],
        config["left_position"],
        config["middle_left_position"],
        config["middle_right_position"],
        config["right_position"],
        config["rightest_position"],
        config["min_key"],
        config["max_key"],
        config["hand_range"],
        performer_suffix=suffix,
        target_skeleton=skeleton,
    )


# ── 演奏者/骨骼辅助 ──────────────────────────────────────────

def _get_active_suffix(context):
    """当前角色名字（公共实现：后缀已与名字合并）"""
    return ui_utils.get_active_suffix(context.scene)


def _get_active_skeleton(context):
    """当前目标骨骼：优先公共场景指针，其次选中的 ARMATURE"""
    scene = context.scene
    skel = ui_utils.get_target_skeleton(context)
    if skel:
        return skel
    for obj in context.selected_objects:
        if obj is not None and obj.type == "ARMATURE":
            return obj
    return None


def _get_active_instrument(context):
    """当前目标乐器：优先公共场景指针，其次当前演奏者登记的乐器"""
    scene = context.scene
    inst = ui_utils.get_target_instrument(context)
    if inst:
        return inst
    suffix = _get_active_suffix(context)
    if suffix:
        p = performer_utils.get_performer(suffix)
        if p is not None and p.target_instrument is not None:
            return p.target_instrument
    return None


def _store_config_from_props(props, context) -> None:
    """把面板上的初始化配置写回当前演奏者骨骼（骨骼是配置唯一的存储处）"""
    if props is None or context is None:
        return
    skeleton = _get_active_skeleton(context)
    if skeleton is None:
        return
    _save_config_to_skeleton(skeleton, _config_from_props(props))


def _on_config_edited(self, context) -> None:
    """面板改一个数就立刻写回骨骼：面板是编辑入口，骨骼是存储处，不能等某个按钮才提交"""
    if _IS_SYNCING_CONFIG:
        return
    _store_config_from_props(self, context)


def _sync_config_from_skeleton(context):
    """把骨骼上的配置回填到面板属性。

    切换演奏者时调用：面板显示的是"当前这个角色"的初始化设置。
    回填期间要挡住 `_on_config_edited`，否则每写一个字段都会反过来把面板值写回骨骼
    （值虽然一样，但中途会写出一份"一半新一半旧"的配置）。
    """
    global _IS_SYNCING_CONFIG
    scene = context.scene
    skel = _get_active_skeleton(context)
    props = scene.keyripple_props
    config = _load_config_from_skeleton(skel)
    _IS_SYNCING_CONFIG = True
    try:
        for key, value in config.items():
            if hasattr(props, key):
                setattr(props, key, value)
    finally:
        _IS_SYNCING_CONFIG = False


def _on_performer_switched(context) -> None:
    """切换演奏者后，把新角色骨骼上的初始化设置回填到面板"""
    _sync_config_from_skeleton(context)


# ── 属性组 ────────────────────────────────────────────────────

class KeyRippleProperties(PropertyGroup):
    """KeyRipple 面板属性（编辑入口；每次改动立即写回骨骼）"""
    __annotations__ = {
        "one_hand_finger_number": IntProperty(
            name=T("Finger Number"), description=T("Number of fingers per hand"),
            default=5, min=1, max=10, update=_on_config_edited),
        "leftest_position": IntProperty(
            name=T("Leftest Position"), description=T("Leftmost position"),
            default=28, min=0, update=_on_config_edited),
        "left_position": IntProperty(
            name=T("Left Position"), description=T("Left position"),
            default=40, min=0, update=_on_config_edited),
        "middle_left_position": IntProperty(
            name=T("Middle Left Position"), description=T("Middle left position"),
            default=52, min=0, update=_on_config_edited),
        "middle_right_position": IntProperty(
            name=T("Middle Right Position"), description=T("Middle right position"),
            default=76, min=0, update=_on_config_edited),
        "right_position": IntProperty(
            name=T("Right Position"), description=T("Right position"),
            default=88, min=0, update=_on_config_edited),
        "rightest_position": IntProperty(
            name=T("Rightest Position"), description=T("Rightmost position"),
            default=100, min=0, update=_on_config_edited),
        "min_key": IntProperty(
            name=T("Min Key"), description=T("Lowest key on the piano"),
            default=21, min=0, update=_on_config_edited),
        "max_key": IntProperty(
            name=T("Max Key"), description=T("Highest key on the piano"),
            default=108, min=0, update=_on_config_edited),
        "hand_range": IntProperty(
            name=T("Hand Range"), description=T("the range of hand"),
            default=12, min=10, update=_on_config_edited),

        # 左手状态
        "left_hand_key_type": EnumProperty(
            name=T("Left Hand Key Type"), description=T("Key type for left hand"),
            items=[('WHITE', T("White Key"), T("White key")),
                   ('BLACK', T("Black Key"), T("Black key"))],
            default='WHITE'),
        "left_hand_position_type": EnumProperty(
            name=T("Left Hand Position Type"), description=T("Position type for left hand"),
            items=[('HIGH', T("High"), T("High position")),
                   ('LOW', T("Low"), T("Low position")),
                   ('MIDDLE', T("Middle"), T("Middle position"))],
            default='HIGH'),

        # 右手状态
        "right_hand_key_type": EnumProperty(
            name=T("Right Hand Key Type"), description=T("Key type for right hand"),
            items=[('WHITE', T("White Key"), T("White key")),
                   ('BLACK', T("Black Key"), T("Black key"))],
            default='WHITE'),
        "right_hand_position_type": EnumProperty(
            name=T("Right Hand Position Type"), description=T("Position type for right hand"),
            items=[('HIGH', T("High"), T("High position")),
                   ('LOW', T("Low"), T("Low position")),
                   ('MIDDLE', T("Middle"), T("Middle position"))],
            default='HIGH'),

        # .keyripple 动画文件路径
        # （乐器物体/人物信息路径由角色模块「角色操作」面板统一设置，这里不再重复）
        "keyripple_file_path": StringProperty(
            name=T("KeyRipple File"),
            description=T("Path to .keyripple file"),
            default="", subtype='FILE_PATH'),
    }


# ── 算子 ──────────────────────────────────────────────────────

class KEYRIPPLE_OT_check_status(Operator):
    bl_idname = "music_doll.key_ripple_check_status"
    bl_label = T("Check Objects Status")
    bl_description = T("Check the status of all KeyRipple objects")

    def execute(self, context):
        skel = _get_active_skeleton(context)
        key_ripple = _get_key_ripple(
            context.scene.keyripple_props, suffix=_get_active_suffix(context),
            skeleton=skel)
        key_ripple.check_objects_status()
        return {'FINISHED'}


class KEYRIPPLE_OT_setup_objects(Operator):
    bl_idname = "music_doll.key_ripple_setup_objects"
    bl_label = T("Setup All Objects")
    bl_description = T("Create all KeyRipple controllers")

    def execute(self, context):
        scene = context.scene
        skel = _get_active_skeleton(context)
        suffix = _get_active_suffix(context)
        # 无状态化：面板是编辑入口，提交时把配置写回骨骼
        props = scene.keyripple_props
        config = {
            "one_hand_finger_number": props.one_hand_finger_number,
            "leftest_position": props.leftest_position,
            "left_position": props.left_position,
            "middle_left_position": props.middle_left_position,
            "middle_right_position": props.middle_right_position,
            "right_position": props.right_position,
            "rightest_position": props.rightest_position,
            "min_key": props.min_key,
            "max_key": props.max_key,
            "hand_range": props.hand_range,
        }
        _save_config_to_skeleton(skel, config)
        key_ripple = _get_key_ripple(
            props, suffix=suffix, skeleton=skel)
        if not key_ripple.setup_all_objects():
            self.report(
                {'ERROR'}, T("设置失败：未找到角色 addons 目录，请先在「角色选择器」新建角色（初始化角色）"))
            return {'CANCELLED'}
        return {'FINISHED'}


class KEYRIPPLE_OT_save_state(Operator):
    bl_idname = "music_doll.key_ripple_save_state"
    bl_label = T("Save State")
    bl_description = T("Save all controller states to performer skeleton custom properties")

    def execute(self, context):
        props = context.scene.keyripple_props
        skel = _get_active_skeleton(context)
        if skel is None:
            self.report({'ERROR'}, T("请先选择目标骨骼"))
            return {'CANCELLED'}
        key_ripple = _get_key_ripple(
            props, suffix=_get_active_suffix(context), skeleton=skel)

        left_key_type = KeyType.WHITE if props.left_hand_key_type == 'WHITE' else KeyType.BLACK
        left_position_type = PositionType.HIGH if props.left_hand_position_type == 'HIGH' else \
            PositionType.LOW if props.left_hand_position_type == 'LOW' else PositionType.MIDDLE
        right_key_type = KeyType.WHITE if props.right_hand_key_type == 'WHITE' else KeyType.BLACK
        right_position_type = PositionType.HIGH if props.right_hand_position_type == 'HIGH' else \
            PositionType.LOW if props.right_hand_position_type == 'LOW' else PositionType.MIDDLE

        save_state(key_ripple, skel, HandType.LEFT,
                   left_key_type, left_position_type)
        save_state(key_ripple, skel, HandType.RIGHT,
                   right_key_type, right_position_type)

        self.report(
            {"INFO"}, T("状态已保存: 左%s/%s 右%s/%s") % (left_position_type.value, left_key_type.value, right_position_type.value, right_key_type.value))
        return {'FINISHED'}


class KEYRIPPLE_OT_load_state(Operator):
    bl_idname = "music_doll.key_ripple_load_state"
    bl_label = T("Load State")
    bl_description = T("Load hand states from performer skeleton custom properties")

    def execute(self, context):
        props = context.scene.keyripple_props
        skel = _get_active_skeleton(context)
        if skel is None:
            self.report({'ERROR'}, T("请先选择目标骨骼"))
            return {'CANCELLED'}
        key_ripple = _get_key_ripple(
            props, suffix=_get_active_suffix(context), skeleton=skel)

        left_key_type = KeyType.WHITE if props.left_hand_key_type == 'WHITE' else KeyType.BLACK
        left_position_type = PositionType.HIGH if props.left_hand_position_type == 'HIGH' else \
            PositionType.LOW if props.left_hand_position_type == 'LOW' else PositionType.MIDDLE
        right_key_type = KeyType.WHITE if props.right_hand_key_type == 'WHITE' else KeyType.BLACK
        right_position_type = PositionType.HIGH if props.right_hand_position_type == 'HIGH' else \
            PositionType.LOW if props.right_hand_position_type == 'LOW' else PositionType.MIDDLE

        try:
            load_state(key_ripple, skel, HandType.LEFT,
                       left_key_type, left_position_type)
            load_state(key_ripple, skel, HandType.RIGHT,
                       right_key_type, right_position_type)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report(
            {"INFO"}, T("状态已保存: 左%s/%s 右%s/%s") % (left_position_type.value, left_key_type.value, right_position_type.value, right_key_type.value))
        return {'FINISHED'}


class KEYRIPPLE_OT_export_avatar(Operator):
    bl_idname = "music_doll.key_ripple_export_avatar"
    bl_label = T("Export Avatar")
    bl_description = T("Export avatar to .avatar file")

    def execute(self, context):
        props = context.scene.keyripple_props
        skel = _get_active_skeleton(context)
        # 人物信息路径由角色模块「角色操作」面板统一设置
        file_path = getattr(context.scene, ui_utils.SCENE_INFO_PATH, "")
        if not file_path:
            self.report({'ERROR'}, T("请先在「角色操作」面板中设置人物信息路径"))
            return {'CANCELLED'}
        file_path = ui_utils.resolve_info_path(context, file_path)
        if skel is None:
            self.report({'ERROR'}, T("请先选择目标骨骼"))
            return {'CANCELLED'}
        # 导出前先把面板配置落回骨骼：导出内容以面板显示为准
        _store_config_from_props(props, context)
        key_ripple = _get_key_ripple(
            props, suffix=_get_active_suffix(context), skeleton=skel)

        export_avatar(file_path, key_ripple, skel)
        self.report(
            {'INFO'}, T("Avatar exported to %s") % file_path)
        return {'FINISHED'}


class KEYRIPPLE_OT_import_avatar(Operator):
    bl_idname = "music_doll.key_ripple_import_avatar"
    bl_label = T("Import Avatar")
    bl_description = T("Import avatar from .avatar file")

    def execute(self, context):
        props = context.scene.keyripple_props
        skel = _get_active_skeleton(context)
        # 人物信息路径由角色模块「角色操作」面板统一设置
        file_path = getattr(context.scene, ui_utils.SCENE_INFO_PATH, "")
        if not file_path:
            self.report({'ERROR'}, T("请先在「角色操作」面板中设置人物信息路径"))
            return {'CANCELLED'}
        file_path = ui_utils.resolve_info_path_for_import(context, file_path)
        if skel is None:
            self.report({'ERROR'}, T("请先选择目标骨骼"))
            return {'CANCELLED'}
        key_ripple = _get_key_ripple(
            props, suffix=_get_active_suffix(context), skeleton=skel)

        success = import_avatar(file_path, key_ripple, skel)
        if success:
            self.report(
                {'INFO'}, T("Avatar imported from %s") % file_path)
            return {'FINISHED'}
        else:
            self.report(
                {'ERROR'}, f"Failed to import avatar from {file_path}")
            return {'CANCELLED'}


class KEYRIPPLE_OT_generate_animation(Operator):
    bl_idname = "music_doll.key_ripple_generate_animation"
    bl_label = T("Generate Animation")
    bl_description = T("Generate KeyRipple animation from .keyripple file")

    def execute(self, context):
        props = context.scene.keyripple_props
        suffix = _get_active_suffix(context)

        if not props.keyripple_file_path:
            self.report({'ERROR'}, T("Please select .keyripple file"))
            return {'CANCELLED'}

        file_path = props.keyripple_file_path
        if not file_path.endswith('.keyripple'):
            self.report({'ERROR'}, T("Selected file is not a .keyripple file"))
            return {'CANCELLED'}

        if not os.path.exists(file_path):
            self.report({'ERROR'}, f"File not found: {file_path}")
            return {'CANCELLED'}

        # 键盘（乐器）物体由角色模块「角色操作」面板的「目标乐器」统一设置
        inst = _get_active_instrument(context)
        if inst is None:
            self.report({'ERROR'}, T("请先在「角色操作」面板中设置目标乐器"))
            return {'CANCELLED'}
        if inst.type != 'MESH' or not inst.data.shape_keys:
            self.report(
                {'ERROR'}, T("目标乐器 %s 不是带 shape key 的网格") % inst.name)
            return {'CANCELLED'}

        try:
            success = make_animation_from_keyripple(
                file_path, inst.name, suffix=suffix,
                write_activity_curve=ui_utils.write_activity_curve_enabled(context))
        except Exception as e:
            self.report({'ERROR'}, f"Failed to generate animation: {str(e)}")
            return {'CANCELLED'}

        if not success:
            self.report(
                {'ERROR'}, T("生成失败：钢琴键动画未能写入目标乐器 %s，详见控制台") % inst.name)
            return {'CANCELLED'}

        self.report(
            {'INFO'}, T("KeyRipple animation generated from %s") % file_path)
        return {'FINISHED'}


class KEYRIPPLE_OT_duplicate_performer(Operator):
    """复制当前角色，生成一个新角色（输入新名字）"""
    bl_idname = "music_doll.key_ripple_duplicate_performer"
    bl_label = T("复制角色")
    bl_options = {'REGISTER', 'UNDO'}

    new_name: StringProperty(default="", name=T("新名字"))

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "new_name")

    def execute(self, context):
        scene = context.scene
        suffix = _get_active_suffix(context)
        if not suffix:
            self.report({'ERROR'}, T("请先在下拉框选中要复制的角色"))
            return {'CANCELLED'}
        src = performer_utils.get_performer(suffix)
        if src is None:
            self.report(
                {'ERROR'}, T("找不到已登记的角色 %s（请先初始化该角色）") % suffix)
            return {'CANCELLED'}
        new_name = (self.new_name or "").strip()
        if not new_name:
            self.report({'ERROR'}, T("请输入新名字"))
            return {'CANCELLED'}
        if not (new_name.isascii() and new_name.isalnum() and new_name[0].isalpha()):
            self.report(
                {'ERROR'}, T("名字只能使用英文字母和数字（如 Ayaka / Player01），不能包含中文"))
            return {'CANCELLED'}
        if performer_utils.has_performer(new_name):
            self.report({'ERROR'}, T("已存在名字 %s，请换一个") % new_name)
            return {'CANCELLED'}

        try:
            dup = performer_utils.duplicate_collection_tree(src.collection)
        except Exception as e:
            self.report({'ERROR'}, T("复制集合失败: %s") % str(e))
            return {'CANCELLED'}
        if dup is None:
            self.report({'ERROR'}, T("复制集合失败（未能生成副本）"))
            return {'CANCELLED'}

        # 补上源名字/乐器元信息，让 resuffix 知道要替换什么
        from ..common import instrument_base
        instrument_base.set_coll_attr(dup, "name", src.name)
        instrument_base.set_coll_attr(dup, "instrument", src.instrument)

        new_perf = performer_utils.resuffix_performer(
            dup, new_name, new_name=new_name)

        # KeyRipple 收尾：重建 ext driver + 整理演奏者根
        try:
            key_ripple = _get_key_ripple(
                scene.keyripple_props, suffix=new_name,
                skeleton=new_perf.target_skeleton)
            key_ripple.add_ext_drivers()
            key_ripple.add_elbow_controls()
            key_ripple._organize_performer_root()
        except Exception as e:
            self.report(
                {'WARNING'}, f"复制完成，但整理演奏者结构失败: {str(e)}")

        self.report({'INFO'}, T("已复制角色为 %s") % new_name)
        return {'FINISHED'}


class KEYRIPPLE_OT_rename_performer(Operator):
    """重命名当前角色：原地修改名字（名字即命名空间后缀），不生成新角色"""
    bl_idname = "music_doll.key_ripple_rename_performer"
    bl_label = T("重命名当前角色")
    bl_options = {'REGISTER', 'UNDO'}

    new_name: StringProperty(default="", name=T("新名字"))

    def invoke(self, context, event):
        src = ui_utils.get_rename_target(context)
        # 旧值非 ASCII（如被 Blender 中文编码问题弄乱）时不预填，让用户重新输入
        if src is not None and src.name and src.name.isascii():
            self.new_name = src.name
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "new_name")

    def execute(self, context):
        scene = context.scene
        src = ui_utils.get_rename_target(context)
        if src is None:
            self.report(
                {'ERROR'}, T("找不到当前角色（请先在下拉框选中，或指定其骨骼/乐器）"))
            return {'CANCELLED'}
        new_name = (self.new_name or "").strip()
        if not new_name:
            self.report({'ERROR'}, T("请输入新名字"))
            return {'CANCELLED'}
        if not (new_name.isascii() and new_name.isalnum() and new_name[0].isalpha()):
            self.report(
                {'ERROR'}, T("名字只能使用英文字母和数字（如 Ayaka / Player01），不能包含中文"))
            return {'CANCELLED'}
        if new_name == src.name:
            self.report({'ERROR'}, T("新名字与当前相同（%s），无需重命名") % new_name)
            return {'CANCELLED'}
        if performer_utils.has_performer(new_name):
            self.report({'ERROR'}, T("已存在名字 %s，请换一个") % new_name)
            return {'CANCELLED'}

        try:
            new_perf = performer_utils.resuffix_performer(
                src.collection, new_name, new_name=new_name)
        except Exception as e:
            self.report({'ERROR'}, f"重命名失败: {str(e)}")
            return {'CANCELLED'}

        # KeyRipple 收尾：重建 ext driver + 整理演奏者根
        try:
            key_ripple = _get_key_ripple(
                scene.keyripple_props, suffix=new_name,
                skeleton=new_perf.target_skeleton)
            key_ripple.add_ext_drivers()
            key_ripple.add_elbow_controls()
            key_ripple._organize_performer_root()
        except Exception as e:
            self.report(
                {'WARNING'}, f"重命名完成，但整理演奏者结构失败: {str(e)}")

        # 更新场景状态：把当前角色切到新名字
        try:
            setattr(scene, ui_utils.SCENE_ACTIVE_PERFORMER, new_name)
        except Exception:
            pass

        self.report({'INFO'}, T("已将角色重命名为 %s") % new_name)
        return {'FINISHED'}


# ── 面板 ──────────────────────────────────────────────────────

class KEYRIPPLE_PT_main_panel(Panel):
    """KeyRipple 乐器子面板（挂在 MusicDoll 统一主面板下，按乐器类型显示）"""
    bl_label = T("KeyRipple")
    bl_idname = "KEYRIPPLE_PT_main_panel"
    bl_parent_id = "MUSICDOLL_PT_main_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "MusicDoll"

    @classmethod
    def poll(cls, context):
        return ui_utils.active_instrument(context) == "key_ripple"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        props = scene.keyripple_props

        # 初始化区
        box = layout.box()
        box.label(text=T("Initialization"), icon='SETTINGS')
        col = box.column(align=True)
        col.prop(props, "one_hand_finger_number")
        col.prop(props, "leftest_position")
        col.prop(props, "left_position")
        col.prop(props, "middle_left_position")
        col.prop(props, "middle_right_position")
        col.prop(props, "right_position")
        col.prop(props, "rightest_position")
        col.prop(props, "min_key")
        col.prop(props, "max_key")
        col.prop(props, "hand_range")

        row = box.row(align=True)
        row.operator("music_doll.key_ripple_check_status")
        row.operator("music_doll.key_ripple_setup_objects")

        # 工具区（公共工具 + KeyRipple 独有工具）
        ui_utils.draw_tools(layout, scene, tools=TOOLS)

        # 左手状态选择区
        box = layout.box()
        box.label(text=T("Left Hand State"), icon='TRIA_LEFT')
        box.prop(props, "left_hand_key_type")
        box.prop(props, "left_hand_position_type")

        # 右手状态选择区
        box = layout.box()
        box.label(text=T("Right Hand State"), icon='TRIA_RIGHT')
        box.prop(props, "right_hand_key_type")
        box.prop(props, "right_hand_position_type")

        # 信息记录/加载区
        box = layout.box()
        box.label(text=T("Hand State Transfer"), icon='FILE_REFRESH')
        row = box.row(align=True)
        row.operator("music_doll.key_ripple_save_state",
                     text=T("Set"), icon='IMPORT')
        row.operator("music_doll.key_ripple_load_state",
                     text=T("Load"), icon='EXPORT')
        box.label(text=T("Middle White = 休息手型"), icon='INFO')
        box.label(text=T("Middle Black = 演奏手型"), icon='INFO')

        # 全部信息导入导出区
        # （人物信息路径由角色模块「角色操作」面板统一设置，这里不再重复）
        box = layout.box()
        box.label(text=T("Avatar I/O"), icon='FILE')
        row = box.row(align=True)
        row.operator("music_doll.key_ripple_export_avatar",
                     text=T("Export"), icon='EXPORT')
        row.operator("music_doll.key_ripple_import_avatar",
                     text=T("Import"), icon='IMPORT')
        box.operator("music_doll.key_ripple_export_to_unreal",
                     text=T("导出到 Unreal"), icon='EXPORT')

        # 动画生成区
        box = layout.box()
        box.label(text=T("Animation Generation"), icon='PLAY')
        box.prop(props, "keyripple_file_path", text="")
        row = box.row(align=True)
        row.operator("music_doll.key_ripple_generate_animation",
                     text=T("Generate Animation"), icon='PLAY')
        ui_utils.draw_activity_curve_toggle(row, context)


# ── 注册/注销 ──────────────────────────────────────────────────

def register():
    bpy.utils.register_class(KeyRippleProperties)
    bpy.types.Scene.keyripple_props = PointerProperty(type=KeyRippleProperties)

    bpy.utils.register_class(KEYRIPPLE_OT_check_status)
    bpy.utils.register_class(KEYRIPPLE_OT_setup_objects)
    bpy.utils.register_class(KEYRIPPLE_OT_save_state)
    bpy.utils.register_class(KEYRIPPLE_OT_load_state)
    bpy.utils.register_class(KEYRIPPLE_OT_export_avatar)
    bpy.utils.register_class(KEYRIPPLE_OT_import_avatar)
    bpy.utils.register_class(KEYRIPPLE_OT_generate_animation)
    bpy.utils.register_class(KEYRIPPLE_OT_duplicate_performer)
    bpy.utils.register_class(KEYRIPPLE_OT_rename_performer)
    bpy.utils.register_class(KEYRIPPLE_PT_main_panel)

    # 注册本乐器工具模块（执行算子）
    from .tools import register as register_tools
    register_tools()

    # 登记本乐器 UI（角色生成器下拉 + 角色操作器接入 + 切角色回填面板）
    ui_utils.register_instrument(
        "key_ripple", T("KeyRipple 钢琴"), KEYRIPPLE_PT_main_panel,
        rename_operator="music_doll.key_ripple_rename_performer",
        duplicate_operator="music_doll.key_ripple_duplicate_performer",
        on_performer_switch=_on_performer_switched)


def unregister():
    from .tools import unregister as unregister_tools
    unregister_tools()

    # 注销本乐器 UI 登记
    ui_utils.unregister_instrument("key_ripple")

    bpy.utils.unregister_class(KEYRIPPLE_PT_main_panel)
    bpy.utils.unregister_class(KEYRIPPLE_OT_rename_performer)
    bpy.utils.unregister_class(KEYRIPPLE_OT_duplicate_performer)
    bpy.utils.unregister_class(KEYRIPPLE_OT_generate_animation)
    bpy.utils.unregister_class(KEYRIPPLE_OT_import_avatar)
    bpy.utils.unregister_class(KEYRIPPLE_OT_export_avatar)
    bpy.utils.unregister_class(KEYRIPPLE_OT_load_state)
    bpy.utils.unregister_class(KEYRIPPLE_OT_save_state)
    bpy.utils.unregister_class(KEYRIPPLE_OT_setup_objects)
    bpy.utils.unregister_class(KEYRIPPLE_OT_check_status)

    del bpy.types.Scene.keyripple_props
    bpy.utils.unregister_class(KeyRippleProperties)
