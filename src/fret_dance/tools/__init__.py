# fret_dance/tools/__init__.py
"""FretDance 乐器独有工具

- 公共工具在 common/tools/（所有乐器共用，如修正手指骨骼）；
- 本目录只放 FretDance 独有的工具。
"""

import bpy  # type: ignore

from ...common import i18n
T = i18n.T
bl_label_set = i18n.bl_label_set

from ...common.tools import ToolDef

from . import strings
from . import export_to_unreal


def _draw_create_string(layout, scene):
    """生成弦工具的参数区：操作提示 + 参数（弦序号 / 振幅）

    与 create_string_with_shape_keys() 的使用要求一致：
    先选中两个对象（起点 → 终点）定义弦的起止位置，再生成弦与 shape key。
    """
    col = layout.column(align=True)
    col.label(text=T("提示：请先选中两个对象（起点 → 终点）定义弦的位置"),
              icon="INFO")
    col.label(text=T("① 物体模式：选中「起点」和「终点」两个对象（且仅这两个）"))
    col.label(text=T("② 设置下方「弦序号」、「振幅」与推拉方向"))
    col.label(text=T("③ 点击下方按钮，生成弦并创建 0~20 品 shape key"))
    col.separator()
    col.prop(scene, "fret_dance_string_number", text=T("弦序号"))
    col.prop(scene, "fret_dance_string_amplitude", text=T("振幅"))
    col.prop(scene, "fret_dance_bend_is_push",
             text=T("推弦（勾选为推，不勾选为拉）"))


def _draw_add_bend_shape_keys(layout, scene):
    """补充推拉弦 shape key 的说明区。"""
    col = layout.column(align=True)
    col.label(text=T("选中已有弦振动 shape key 的网格后执行；可一次处理网格里的多根弦"),
              icon="INFO")
    col.label(text=T("12 品处取相邻弦的间距作为参考推拉距离，1 品为零并向高把位递减"))
    col.label(text=T("生成 s{弦号}fret{品号}bend，可与已有振动 shape key 同时叠加"))
    col.label(text=T("推拉时品丝两侧的弦段一起变形，琴桥和琴头两端固定"))
    col.separator()
    col.prop(scene, "fret_dance_bend_is_push",
             text=T("推弦（勾选为推，不勾选为拉）"))
    col.label(text=T("勾选：朝低音弦一侧推；不勾选：朝高音弦一侧拉"), icon="INFO")


# 该乐器独有的工具列表（下拉 = 公共工具 + 本列表）
INSTRUMENT_TOOLS: list[ToolDef] = [
    ToolDef(
        id="fret_dance_create_string",
        label=T("生成弦（shape key）"),
        operator="music_doll.tool_fret_dance_create_string",
        icon="MOD_SIMPLEDEFORM",
        draw=_draw_create_string,
    ),
    ToolDef(
        id="fret_dance_add_bend_shape_keys",
        label=T("补充推拉弦 shape key"),
        operator="music_doll.tool_fret_dance_add_bend_shape_keys",
        icon="MOD_SIMPLEDEFORM",
        draw=_draw_add_bend_shape_keys,
    ),
]


def register():
    strings.register()
    export_to_unreal.register()


def unregister():
    export_to_unreal.unregister()
    strings.unregister()
