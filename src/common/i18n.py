# common/i18n.py
"""双语国际化框架 —— 根据 Blender 界面语言自动切换中文/英文。

- get_lang(): 返回 'zh' 或 'en'（缓存，locale 变化时自动失效）
- T(key): 翻译函数，根据当前语言返回对应文本
- reset_lang(): 重置语言缓存（调试用）
- bl_label_set(cls, key): 动态设置 bl_label（用于 register() 中）

界面语言的正确读取方式（Blender 5.0 实测，旧实现两处都读错了）：
- `bpy.context.preferences.system` **没有** `language` 属性（PreferencesSystem
  只放音频/缓存/脚本等设置），界面语言在 `bpy.context.preferences.view.language`；
- `bpy.app.translations_context` **不存在**（实际是 `bpy.app.translations.locale`
  属性和 `bpy.app.translations.context()` 上下文管理器），旧代码的
  `getattr(..., None)` 拿到 None 后短路，于是永远返回 'en'；
- `bpy.app.translations.locale` 是「已解析」的真实语言，能处理界面语言设为
  "Automatic / DEFAULT"（跟随系统）的情况，所以优先读它。
"""

import bpy  # type: ignore


def _read_locale() -> str:
    """读取 Blender 当前界面语言代码（如 'zh_HANS' / 'zh_Hans' / 'en_US'）。

    读不到时返回 ''。
    """
    # 1) 首选：已解析的实际语言（'DEFAULT' /= 跟随系统 时也能给出真实语言）
    try:
        loc = getattr(bpy.app.translations, "locale", "") or ""
    except Exception:
        loc = ""
    if loc and loc.upper() != "DEFAULT":
        return loc
    # 2) 回退：用户首选项里的界面语言（可能是 'DEFAULT' = 跟随系统）
    try:
        loc = getattr(bpy.context.preferences.view, "language", "") or ""
    except Exception:
        loc = ""
    return loc


def _translation_enabled() -> bool:
    """用户首选项 > 界面 > 翻译 > 界面（use_translate_interface）。

    关掉时 Blender 自身界面就是英文，插件也跟着英文，保持一致。
    """
    try:
        return bool(bpy.context.preferences.view.use_translate_interface)
    except Exception:
        return True


def _get_language() -> str:
    """检测 Blender 当前界面语言，返回 'zh' 或 'en'。"""
    if not _translation_enabled():
        return "en"
    loc = _read_locale().lower()
    if not loc or loc == "default":
        return "en"
    return "zh" if loc.startswith("zh") else "en"


# 模块级缓存：记录生成缓存时的 locale，语言一变就重新判定
_lang_cache: str | None = None
_locale_cache: str = ""


def get_lang() -> str:
    """获取当前语言代码（'zh' 或 'en'）。

    带缓存，但 locale 变化时自动失效 —— 所以在 Blender 里改界面语言后，
    面板 draw() 内的 T() 立即生效（register() 中用 bl_label_set 固定的
    bl_label 仍需重载插件/重启 Blender 才会变）。
    """
    global _lang_cache, _locale_cache
    loc = _read_locale()
    if _lang_cache is None or loc != _locale_cache:
        _locale_cache = loc
        _lang_cache = _get_language()
    return _lang_cache


def reset_lang():
    """重置语言缓存（调试用）。"""
    global _lang_cache, _locale_cache
    _lang_cache = None
    _locale_cache = ""


def T(key: str) -> str:
    """翻译函数：根据当前语言返回对应文本。

    :param key: 双语字典中的键（使用中文原文作为主键）
    :return: 当前语言的字符串；如果键不存在则返回原始 key
    """
    entry = _DICT.get(key)
    if entry is None:
        return key
    return entry.get(get_lang(), key)


def bl_label_set(cls, key: str) -> None:
    """设置翻译后的 bl_label —— **必须写在 bpy.utils.register_class(cls) 之前**。

    Blender 在 `register_class()` 那一刻就把 bl_label 拷进算子/面板/菜单的类型里；
    注册之后再改 `cls.bl_label` 只改到 Python 类属性，UI 上显示的仍是注册时的旧文本
    （`bpy.ops.xxx.get_rna_type().name` 可以验证）。

    顺序写反的典型症状：中文 Blender 下看不出问题，切到英文后某些按钮、弹窗标题
    仍然是中文 —— 用的正是类体里写死的中文 bl_label。

    正确用法::

        bl_label_set(MyPanel, "原始标签")   # ← 先设
        bpy.utils.register_class(MyPanel)   # ← 后注册

    另一种等价写法是把 `bl_label = T("原始标签")` 直接写在类体里
    （类体在 import 时求值，早于 register_class），见 key_ripple/ui.py。
    """
    cls.bl_label = T(key)


# ── 双语字典 ────────────────────────────────────────────────────────
# 格式：{中文原文: {"zh": "中文", "en": "English"}}
# 键统一使用中文原文（因为中文出现频率更高），值包含两种语言。

_DICT: dict[str, dict[str, str]] = {
    # ═══════════════════════════════════════════════════════════
    # 公共模块 (common/ui_utils.py)
    # ═══════════════════════════════════════════════════════════
    "无": {"zh": "无", "en": "(none)"},
    "活动曲线": {"zh": "活动曲线", "en": "Activity Curve"},
    "生成动画时写入活动曲线与可见性；不勾选时人物全程都在活动": {
        "zh": "生成动画时写入活动曲线与可见性；不勾选时人物全程都在活动",
        "en": "Write activity curve and visibility when generating animation; when unchecked, the performer stays active throughout",
    },
    "官网 · 下载 · 教程": {
        "zh": "官网 · 下载 · 教程",
        "en": "Website · Downloads · Tutorials",
    },
    "（选择乐器）": {"zh": "（选择乐器）", "en": "(Select instrument)"},
    "角色选择器": {"zh": "角色选择器", "en": "Performer Selector"},
    "当前角色": {"zh": "当前角色", "en": "Current Performer"},
    "角色生成器": {"zh": "角色生成器", "en": "Performer Generator"},
    "新建角色": {"zh": "新建角色", "en": "New Performer"},
    "名字": {"zh": "名字", "en": "Name"},
    "乐器": {"zh": "乐器", "en": "Instrument"},
    "角色基础属性": {"zh": "角色基础属性", "en": "Basic Info"},
    "目标骨骼": {"zh": "目标骨骼", "en": "Target Skeleton"},
    "目标乐器": {"zh": "目标乐器", "en": "Target Instrument"},
    "人物信息路径": {"zh": "人物信息路径", "en": "Info Path"},
    "角色操作": {"zh": "角色操作", "en": "Performer Ops"},
    "复制当前角色": {"zh": "复制当前角色", "en": "Duplicate Current Performer"},
    "重命名当前角色": {"zh": "重命名当前角色", "en": "Rename Current Performer"},
    "工具": {"zh": "工具", "en": "Tools"},
    "（无可用工具）": {"zh": "（无可用工具）", "en": "(No tools available)"},
    "显示工具": {"zh": "显示工具", "en": "Show Tools"},
    "展开/折叠工具区": {"zh": "展开/折叠工具区", "en": "Expand/collapse tool area"},
    "当前工具": {"zh": "当前工具", "en": "Active Tool"},
    "当前选中的工具（空 = 未选择）": {
        "zh": "当前选中的工具（空 = 未选择）", "en": "Currently selected tool (empty = none)"},
    "显示角色生成器": {"zh": "显示角色生成器", "en": "Show Performer Generator"},
    "展开/折叠角色生成器区": {"zh": "展开/折叠角色生成器区", "en": "Expand/collapse generator area"},
    "显示角色操作": {"zh": "显示角色操作", "en": "Show Performer Ops"},
    "展开/折叠角色操作区（重命名/复制）": {
        "zh": "展开/折叠角色操作区（重命名/复制）",
        "en": "Expand/collapse ops area (rename/duplicate)"},
    "选择工具": {"zh": "选择工具", "en": "Select Tool"},
    "演奏者骨骼": {"zh": "演奏者骨骼", "en": "Performer Skeleton"},
    "乐器物体": {"zh": "乐器物体", "en": "Instrument Object"},
    "请选择乐器": {"zh": "请选择乐器", "en": "Please select an instrument"},
    "角色所属乐器（只列已注册乐器）": {"zh": "角色所属乐器（只列已注册乐器）", "en": "Instrument of the performer (only registered instruments)"},
    "角色名字（仅英文字母和数字，如 Ayaka / Player01）": {
        "zh": "角色名字（仅英文字母和数字，如 Ayaka / Player01）",
        "en": "Performer name (letters and digits only, e.g. Ayaka / Player01)"},
    "请输入名字": {"zh": "请输入名字", "en": "Please enter a name"},
    "名字只能使用英文字母和数字（如 Ayaka / Player01），不能包含中文": {
        "zh": "名字只能使用英文字母和数字（如 Ayaka / Player01），不能包含中文",
        "en": "Name must use English letters and digits only (e.g. Ayaka / Player01), no Chinese characters allowed"},
    "已存在名字 %s，请换一个": {"zh": "已存在名字 %s，请换一个", "en": "Name %s already exists, please choose another"},
    "已新建角色 %s，乐器=%s": {"zh": "已新建角色 %s，乐器=%s", "en": "Performer %s created, instrument=%s"},
    "当前操作的演奏者（扫描 Performers 根）": {
        "zh": "当前操作的演奏者（扫描 Performers 根）",
        "en": "Currently active performer (scanned from Performers root)"},
    "存储状态数据与演奏者设置的目标角色骨骼（Armature）": {
        "zh": "存储状态数据与演奏者设置的目标角色骨骼（Armature）",
        "en": "Target character skeleton (Armature) for saving state data and performer settings"},
    "当前演奏者的乐器物体（动画作用域）": {
        "zh": "当前演奏者的乐器物体（动画作用域）",
        "en": "Instrument object of current performer (animation scope)"},
    "人物信息保存路径（导入/导出）": {
        "zh": "人物信息保存路径（导入/导出）",
        "en": "Path to save/load performer info (import/export)"},
    "导出文件名：%s": {
        "zh": "导出文件名：%s",
        "en": "Export file name: %s"},

    # ═══════════════════════════════════════════════════════════
    # FretDance UI
    # ═══════════════════════════════════════════════════════════
    "FretDance 吉他": {"zh": "FretDance 吉他", "en": "FretDance Guitar"},
    "FretDance": {"zh": "FretDance", "en": "FretDance"},
    "初始化": {"zh": "初始化", "en": "Initialization"},
    "设置控制器与指板标记": {"zh": "设置控制器与指板标记", "en": "Setup Controllers & Fret Markers"},
    "检查状态": {"zh": "检查状态", "en": "Check Status"},
    "迁移旧场景到当前演奏者": {"zh": "迁移旧场景到当前演奏者", "en": "Migrate Legacy Scene to Current Performer"},
    "选择左手状态": {"zh": "选择左手状态", "en": "Left Hand State"},
    "选择右手状态": {"zh": "选择右手状态", "en": "Right Hand State"},
    "设置与加载": {"zh": "设置与加载", "en": "Set & Load"},
    "导入/导出人物信息": {"zh": "导入/导出人物信息", "en": "Import/Export Performer Info"},
    "导入": {"zh": "导入", "en": "Import"},
    "导出": {"zh": "导出", "en": "Export"},
    "导出到 Unreal": {"zh": "导出到 Unreal", "en": "Export to Unreal"},
    "生成动画": {"zh": "生成动画", "en": "Generate Animation"},
    "左手动画": {"zh": "左手动画", "en": "Left Hand Animation"},
    "右手动画": {"zh": "右手动画", "en": "Right Hand Animation"},
    "弦动画": {"zh": "弦动画", "en": "String Animation"},
    "弦与摇把动画": {"zh": "弦与摇把动画", "en": "String & Vibrato Animation"},
    "Generate String and Vibrato Animation": {
        "zh": "生成弦与摇把动画",
        "en": "Generate String and Vibrato Animation"},
    "吉他偏移": {"zh": "吉他偏移", "en": "Guitar Offset"},
    "一键生成全部动画": {"zh": "一键生成全部动画", "en": "Generate All Animations"},
    "Use Vibrato Bar (颤音摇杆)": {"zh": "使用颤音摇杆", "en": "Use Vibrato Bar"},
    "导出将覆盖「人物信息路径」指向的文件内容，确定继续？": {
        "zh": "导出将覆盖「人物信息路径」指向的文件内容，确定继续？",
        "en": "Export will overwrite the file at 'Info Path'. Continue?"},
    "导入将覆盖场景中的演奏者信息，确定继续？": {
        "zh": "导入将覆盖场景中的演奏者信息，确定继续？",
        "en": "Import will overwrite performer info in scene. Continue?"},
    "请先选择目标骨骼": {"zh": "请先选择目标骨骼", "en": "Please select target skeleton first"},
    "All objects have been setup": {"zh": "All objects have been setup", "en": "All objects have been setup"},
    "Check complete. See console for details.": {"zh": "检查完成，详见控制台", "en": "Check complete. See console for details."},
    "States saved to %s": {"zh": "States saved to %s", "en": "States saved to %s"},
    "States loaded from %s": {"zh": "States loaded from %s", "en": "States loaded from %s"},
    "Invalid right hand state": {"zh": "无效右手状态", "en": "Invalid right hand state"},
    "Controller info exported to %s": {"zh": "Controller info exported to %s", "en": "Controller info exported to %s"},
    "Controller info imported from %s": {"zh": "Controller info imported from %s", "en": "Controller info imported from %s"},
    "请先在「角色操作」面板中设置人物信息路径": {
        "zh": "请先在「角色操作」面板中设置人物信息路径",
        "en": "Please set Info Path in the Performer Ops panel first"},
    "Animation config file loaded successfully": {"zh": "动画配置文件加载成功", "en": "Animation config file loaded successfully"},
    "Missing keys in JSON file: %s": {"zh": "JSON 文件中缺少键：%s", "en": "Missing keys in JSON file: %s"},
    "Following files not found: %s": {"zh": "以下文件未找到：%s", "en": "Following files not found: %s"},
    "Left hand animation generation completed": {"zh": "左手动画生成完成", "en": "Left hand animation generation completed"},
    "Right hand animation generation completed": {"zh": "右手动画生成完成", "en": "Right hand animation generation completed"},
    "String animation generation completed": {"zh": "弦动画生成完成", "en": "String animation generation completed"},
    "No shape key in the target instrument matches the data": {
        "zh": "目标乐器上没有与数据对应的 shape key（请先给乐器生成弦 / 摇把的 shape key）",
        "en": "No shape key on the target instrument matches the data (create string / vibrato shape keys first)"},
    "Controller root animation generation completed": {"zh": "控制器根动画生成完成", "en": "Controller root animation generation completed"},
    "All animations generation completed": {"zh": "全部动画生成完成", "en": "All animations generation completed"},
    "No animation files found or specified": {"zh": "未找到或未指定任何动画文件", "en": "No animation files found or specified"},
    "已复制角色为 %s": {"zh": "已复制角色为 %s", "en": "Performer duplicated as %s"},
    "已存在名字 %s，请换一个": {"zh": "已存在名字 %s，请换一个", "en": "Name %s already exists, please choose another"},
    "找不到已登记的角色 %s（请先初始化该角色）": {
        "zh": "找不到已登记的角色 %s（请先初始化该角色）",
        "en": "Registered performer %s not found (please initialize it first)"},
    "复制集合失败: %s": {"zh": "复制集合失败: %s", "en": "Failed to duplicate collection: %s"},
    "复制集合失败（未能生成副本）": {"zh": "复制集合失败（未能生成副本）", "en": "Failed to duplicate collection (no copy generated)"},
    "重命名完成，但重建驱动失败: %s": {"zh": "重命名完成，但重建驱动失败: %s", "en": "Rename completed but driver rebuild failed: %s"},
    "已将角色重命名为 %s": {"zh": "已将角色重命名为 %s", "en": "Performer renamed to %s"},
    "新名字与当前相同（%s），无需重命名": {"zh": "新名字与当前相同（%s），无需重命名", "en": "New name is same as current (%s), no rename needed"},
    "迁移旧场景到当前演奏者": {"zh": "迁移旧场景到当前演奏者", "en": "Migrate Legacy Scene to Current Performer"},
    "迁移完成：演奏者 %s (%s)，详见控制台": {"zh": "迁移完成：演奏者 %s (%s)，详见控制台", "en": "Migration complete: performer %s (%s), see console for details"},
    "迁移失败，详见控制台": {"zh": "迁移失败，详见控制台", "en": "Migration failed, see console for details"},
    "请先输入演奏者后缀": {"zh": "请先输入演奏者后缀", "en": "Please enter performer suffix first"},
    "已存在后缀 %s 的演奏者，请换一个后缀": {"zh": "已存在后缀 %s 的演奏者，请换一个后缀", "en": "Performer with suffix %s already exists, please use another"},
    "请先选中/指定目标骨骼": {"zh": "请先选中/指定目标骨骼", "en": "Please select/specify target skeleton first"},
    "找不到当前角色（请先在下拉框选中，或指定其骨骼/乐器）": {
        "zh": "找不到当前角色（请先在下拉框选中，或指定其骨骼/乐器）",
        "en": "Cannot find current performer (please select from dropdown or specify its skeleton/instrument)"},
    "请先在下拉框选中要复制的角色": {
        "zh": "请先在下拉框选中要复制的角色",
        "en": "Please select a performer to duplicate from the dropdown first"},
    "请输入新名字": {"zh": "请输入新名字", "en": "Please enter new name"},
    "Finger Style Guitar": {"zh": "指弹吉他", "en": "Finger Style Guitar"},
    "Finger style guitar": {"zh": "指弹吉他", "en": "Finger style guitar"},
    "Electric Guitar": {"zh": "电吉他", "en": "Electric Guitar"},
    "Electric guitar": {"zh": "电吉他", "en": "Electric guitar"},
    "Bass": {"zh": "贝斯", "en": "Bass"},
    "Bass guitar": {"zh": "贝斯吉他", "en": "Bass guitar"},
    "Position 0": {"zh": "位置 0", "en": "Position 0"},
    "Position 1": {"zh": "位置 1", "en": "Position 1"},
    "Position 2": {"zh": "位置 2", "en": "Position 2"},
    "Position 3": {"zh": "位置 3", "en": "Position 3"},
    "Position 4": {"zh": "位置 4", "en": "Position 4"},
    "Normal state": {"zh": "正常状态", "en": "Normal state"},
    "Outer state": {"zh": "外侧状态", "en": "Outer state"},
    "Barre state": {"zh": "横按状态", "en": "Barre state"},
    "Inner state": {"zh": "内侧状态", "en": "Inner state"},
    "Low position": {"zh": "低位", "en": "Low position"},
    "End position": {"zh": "末端位置", "en": "End position"},
    "High position": {"zh": "高位", "en": "High position"},
    "Vibrato bar release": {"zh": "颤音摇杆释放", "en": "Vibrato bar release"},
    "Vibrato bar up": {"zh": "颤音摇杆上推", "en": "Vibrato bar up"},
    "Vibrato bar down": {"zh": "颤音摇杆下压", "en": "Vibrato bar down"},
    "Enable vibrato bar (颤音摇杆) for electric guitar": {
        "zh": "电吉他启用颤音摇杆", "en": "Enable vibrato bar for electric guitar"},
    "Animation Config File": {"zh": "动画配置文件", "en": "Animation Config File"},
    "Path to animation configuration JSON file": {"zh": "动画配置 JSON 文件路径", "en": "Path to animation configuration JSON file"},
    "The index number of the string": {"zh": "弦的索引号", "en": "The index number of the string"},
    "振幅与弦长的千分比": {"zh": "振幅与弦长的千分比", "en": "Amplitude as per mille of string length"},
    "目标Mesh": {"zh": "目标Mesh", "en": "Target Mesh"},
    "存储控制器状态数据的目标角色 Mesh（旧字段，兼容保留）": {
        "zh": "存储控制器状态数据的目标角色 Mesh（旧字段，兼容保留）",
        "en": "Target character Mesh for controller state data (legacy field, kept for compatibility)"},
    "Controller Data": {"zh": "控制器数据", "en": "Controller Data"},
    "JSON: 所有控制器状态数据（左手各位置、右手各位置、指板位置、其他设置）": {
        "zh": "JSON: 所有控制器状态数据（左手各位置、右手各位置、指板位置、其他设置）",
        "en": "JSON: All controller state data (left hand positions, right hand positions, fretboard positions, other settings)"},
    "设置失败：未找到角色 addons 目录，请先在「角色选择器」新建角色（初始化角色）": {
        "zh": "设置失败：未找到角色 addons 目录，请先在「角色选择器」新建角色（初始化角色）",
        "en": "Setup failed: character addons directory not found, please create a new performer in Performer Selector first"},


    "请先选中两个对象（起点→终点）再运行脚本！": {
        "zh": "请先选中两个对象（起点→终点）再运行脚本！",
        "en": "Select two objects (start → end) before running the script!"},
    "Barre": {"zh": "横按", "en": "Barre"},
    "End": {"zh": "末端", "en": "End"},
    "Release": {"zh": "释放", "en": "Release"},
    "Up": {"zh": "上", "en": "Up"},
    "Down": {"zh": "下", "en": "Down"},
    "Please select a valid animation configuration file": {
        "zh": "请选择有效的动画配置文件",
        "en": "Please select a valid animation configuration file"},
    "Left hand animation file not found or specified": {
        "zh": "左手动画文件未找到或未指定",
        "en": "Left hand animation file not found or specified"},
    "Right hand animation file not found or specified": {
        "zh": "右手动画文件未找到或未指定",
        "en": "Right hand animation file not found or specified"},
    "String animation file not found or specified": {
        "zh": "弦动画文件未找到或未指定",
        "en": "String animation file not found or specified"},
    "Controller root animation file not found or specified": {
        "zh": "控制器根动画文件未找到或未指定",
        "en": "Controller root animation file not found or specified"},
    "P0": {"zh": "P0", "en": "P0"},
    "P1": {"zh": "P1", "en": "P1"},
    "P2": {"zh": "P2", "en": "P2"},
    "P3": {"zh": "P3", "en": "P3"},
    "P4": {"zh": "P4", "en": "P4"},
    # ═══════════════════════════════════════════════════════════
    # KeyRipple UI
    # ═══════════════════════════════════════════════════════════
    "KeyRipple": {"zh": "KeyRipple", "en": "KeyRipple"},
    "KeyRipple 钢琴": {"zh": "KeyRipple 钢琴", "en": "KeyRipple Piano"},
    "Finger Number": {"zh": "手指数量", "en": "Finger Number"},
    "Number of fingers per hand": {"zh": "每只手的手指数量", "en": "Number of fingers per hand"},
    "Leftest Position": {"zh": "最左位置", "en": "Leftest Position"},
    "Leftmost position": {"zh": "最左侧位置", "en": "Leftmost position"},
    "Left Position": {"zh": "左位置", "en": "Left Position"},
    "Left position": {"zh": "左侧位置", "en": "Left position"},
    "Middle Left Position": {"zh": "中左位置", "en": "Middle Left Position"},
    "Middle left position": {"zh": "中左侧位置", "en": "Middle left position"},
    "Middle Right Position": {"zh": "中右位置", "en": "Middle Right Position"},
    "Middle right position": {"zh": "中右侧位置", "en": "Middle right position"},
    "Right Position": {"zh": "右位置", "en": "Right Position"},
    "Right position": {"zh": "右侧位置", "en": "Right position"},
    "Rightest Position": {"zh": "最右位置", "en": "Rightest Position"},
    "Rightmost position": {"zh": "最右侧位置", "en": "Rightmost position"},
    "Min Key": {"zh": "最低键位", "en": "Min Key"},
    "Lowest key on the piano": {"zh": "钢琴最低键位", "en": "Lowest key on the piano"},
    "Max Key": {"zh": "最高键位", "en": "Max Key"},
    "Highest key on the piano": {"zh": "钢琴最高键位", "en": "Highest key on the piano"},
    "Hand Range": {"zh": "手范围", "en": "Hand Range"},
    "the range of hand": {"zh": "手的跨度范围", "en": "the range of hand"},
    "Left Hand Key Type": {"zh": "左手键类型", "en": "Left Hand Key Type"},
    "Key type for left hand": {"zh": "左手使用的键类型", "en": "Key type for left hand"},
    "White Key": {"zh": "白键", "en": "White Key"},
    "White key": {"zh": "白键", "en": "White key"},
    "Black Key": {"zh": "黑键", "en": "Black Key"},
    "Black key": {"zh": "黑键", "en": "Black key"},
    "Left Hand Position Type": {"zh": "左手位置类型", "en": "Left Hand Position Type"},
    "Position type for left hand": {"zh": "左手位置类型", "en": "Position type for left hand"},
    "Right Hand Key Type": {"zh": "右手键类型", "en": "Right Hand Key Type"},
    "Key type for right hand": {"zh": "右手使用的键类型", "en": "Key type for right hand"},
    "Right Hand Position Type": {"zh": "右手位置类型", "en": "Right Hand Position Type"},
    "Position type for right hand": {"zh": "右手位置类型", "en": "Position type for right hand"},
    "KeyRipple File": {"zh": "KeyRipple 文件", "en": "KeyRipple File"},
    "Path to .keyripple file": {"zh": ".keyripple 文件路径", "en": "Path to .keyripple file"},
    "Check Objects Status": {"zh": "检查对象状态", "en": "Check Objects Status"},
    "Check the status of all KeyRipple objects": {"zh": "检查所有 KeyRipple 对象的状态", "en": "Check the status of all KeyRipple objects"},
    "Setup All Objects": {"zh": "设置所有对象", "en": "Setup All Objects"},
    "Create all KeyRipple controllers": {"zh": "创建所有 KeyRipple 控制器", "en": "Create all KeyRipple controllers"},
    "Save State": {"zh": "保存状态", "en": "Save State"},
    "Save all controller states to performer skeleton custom properties": {
        "zh": "将所有控制器状态保存到演奏者骨骼自定义属性",
        "en": "Save all controller states to performer skeleton custom properties"},
    "Load State": {"zh": "加载状态", "en": "Load State"},
    "Load hand states from performer skeleton custom properties": {
        "zh": "从演奏者骨骼自定义属性加载手部状态",
        "en": "Load hand states from performer skeleton custom properties"},
    "Export Avatar": {"zh": "导出头像", "en": "Export Avatar"},
    "Export avatar to .avatar file": {"zh": "导出头像到 .avatar 文件", "en": "Export avatar to .avatar file"},
    "Import Avatar": {"zh": "导入头像", "en": "Import Avatar"},
    "Import avatar from .avatar file": {"zh": "从 .avatar 文件导入头像", "en": "Import avatar from .avatar file"},
    "Generate Animation": {"zh": "生成动画", "en": "Generate Animation"},
    "Generate KeyRipple animation from .keyripple file": {
        "zh": "从 .keyripple 文件生成 KeyRipple 动画",
        "en": "Generate KeyRipple animation from .keyripple file"},
    "复制角色": {"zh": "复制角色", "en": "Duplicate Performer"},
    "新名字": {"zh": "新名字", "en": "New Name"},
    "Avatar exported to %s": {"zh": "头像已导出到 %s", "en": "Avatar exported to %s"},
    "Avatar imported from %s": {"zh": "头像已从 %s 导入", "en": "Avatar imported from %s"},
    "KeyRipple animation generated from %s": {"zh": "KeyRipple 动画已从 %s 生成", "en": "KeyRipple animation generated from %s"},
    "请先在「角色操作」面板中设置目标乐器": {
        "zh": "请先在「角色操作」面板中设置目标乐器",
        "en": "Please set the target instrument in the Performer Ops panel first"},
    "目标乐器 %s 不是带 shape key 的网格": {
        "zh": "目标乐器 %s 不是带 shape key 的网格",
        "en": "Target instrument %s is not a mesh with shape keys"},
    "生成失败：钢琴键动画未能写入目标乐器 %s，详见控制台": {
        "zh": "生成失败：钢琴键动画未能写入目标乐器 %s，详见控制台",
        "en": "Generation failed: piano key animation was not written to target instrument %s (see console)"},
    "状态已保存: 左%s/%s 右%s/%s": {"zh": "状态已保存: 左%s/%s 右%s/%s", "en": "State saved: L%s/%s R%s/%s"},
    "Middle White = 休息手型": {
        "zh": "Middle White = 休息手型",
        "en": "Middle White = resting hand shape"},
    "Middle Black = 演奏手型": {
        "zh": "Middle Black = 演奏手型",
        "en": "Middle Black = playing hand shape"},


    "Please select .keyripple file": {
        "zh": "请选择 .keyripple 文件",
        "en": "Please select .keyripple file"},
    "Selected file is not a .keyripple file": {
        "zh": "选中的不是 .keyripple 文件",
        "en": "Selected file is not a .keyripple file"},
    "Middle position": {"zh": "中间位置", "en": "Middle position"},
    # ═══════════════════════════════════════════════════════════
    # StringFlow UI
    # ═══════════════════════════════════════════════════════════
    "StringFlow": {"zh": "StringFlow", "en": "StringFlow"},
    "StringFlow 提琴": {"zh": "StringFlow 提琴", "en": "StringFlow Strings"},
    "乐器类型": {"zh": "乐器类型", "en": "Instrument Type"},
    "Left Hand State": {"zh": "左手状态", "en": "Left Hand State"},
    "Right Hand State": {"zh": "右手状态", "en": "Right Hand State"},
    "Hand State Transfer": {"zh": "手部状态传输", "en": "Hand State Transfer"},
    "Recorder Info I/O": {"zh": "记录器信息 I/O", "en": "Recorder Info I/O"},
    "Recorder Info Export": {"zh": "记录器信息导出", "en": "Recorder Info Export"},
    "Recorder Info Import": {"zh": "记录器信息导入", "en": "Recorder Info Import"},
    "String Flow File": {"zh": "StringFlow 文件", "en": "String Flow File"},
    "Path to .string_flow file（Rust 生成的动画配置文件）": {
        "zh": "Path to .string_flow file（Rust 生成的动画配置文件）",
        "en": "Path to .string_flow file (animation config generated by Rust)"},
    "Finger Number": {"zh": "手指数量", "en": "Finger Number"},
    "Number of fingers per hand（可调，外星人多指预留）": {
        "zh": "Number of fingers per hand (adjustable, reserved for multi-finger aliens)",
        "en": "Number of fingers per hand (adjustable, reserved for multi-finger aliens)"},
    "String Number": {"zh": "弦数量", "en": "String Number"},
    "Number of strings（小提琴固定 4 根）": {
        "zh": "Number of strings (violin fixed at 4)",
        "en": "Number of strings (violin fixed at 4)"},
    "Left Hand Position Type": {"zh": "左手位置类型", "en": "Left Hand Position Type"},
    "Position type for left hand": {"zh": "左手位置类型", "en": "Position type for left hand"},
    "Left Hand String": {"zh": "左手弦", "en": "Left Hand String"},
    "String index for left hand": {"zh": "左手使用的弦索引", "en": "String index for left hand"},
    "Left Hand Fret": {"zh": "左手品格", "en": "Left Hand Fret"},
    "Fret index for left hand": {"zh": "左手使用的品格索引", "en": "Fret index for left hand"},
    "Right Hand Position Type": {"zh": "右手位置类型", "en": "Right Hand Position Type"},
    "Position type for right hand": {"zh": "右手位置类型", "en": "Position type for right hand"},
    "Right Hand String": {"zh": "右手弦", "en": "Right Hand String"},
    "String index for right hand": {"zh": "右手使用的弦索引", "en": "String index for right hand"},
    "已复制角色为 %s": {"zh": "已复制角色为 %s", "en": "Performer duplicated as %s"},
    "已存在名字 %s，请换一个": {"zh": "已存在名字 %s，请换一个", "en": "Name %s already exists, please choose another"},
    "找不到已登记的角色 %s（请先初始化该角色）": {
        "zh": "找不到已登记的角色 %s（请先初始化该角色）",
        "en": "Registered performer %s not found (please initialize it first)"},
    "复制集合失败: %s": {"zh": "复制集合失败: %s", "en": "Failed to duplicate collection: %s"},
    "复制集合失败（未能生成副本）": {"zh": "复制集合失败（未能生成副本）", "en": "Failed to duplicate collection (no copy generated)"},
    "已将角色重命名为 %s": {"zh": "已将角色重命名为 %s", "en": "Performer renamed to %s"},
    "新名字与当前相同（%s），无需重命名": {"zh": "新名字与当前相同（%s），无需重命名", "en": "New name is same as current (%s), no rename needed"},
    # StringFlow instrument items
    "小提琴": {"zh": "小提琴", "en": "Violin"},
    "中提琴": {"zh": "中提琴", "en": "Viola"},
    "大提琴": {"zh": "大提琴", "en": "Cello"},
    "Violin（空弦 E4=76 / A3=69 / D3=62 / G3=55）": {
        "zh": "Violin（空弦 E4=76 / A3=69 / D3=62 / G3=55）",
        "en": "Violin (open strings E4=76 / A3=69 / D3=62 / G3=55)"},
    "Viola（空弦 A3=69 / D3=62 / G3=55 / C3=48）": {
        "zh": "Viola（空弦 A3=69 / D3=62 / G3=55 / C3=48）",
        "en": "Viola (open strings A3=69 / D3=62 / G3=55 / C3=48)"},
    "Cello（空弦 A2=45 / D2=38 / G2=31 / C2=24）": {
        "zh": "Cello（空弦 A2=45 / D2=38 / G2=31 / C2=24）",
        "en": "Cello (open strings A2=45 / D2=38 / G2=31 / C2=24)"},
    # StringFlow enum items (Normal/Inner/Outer)
    "Normal": {"zh": "正常", "en": "Normal"},
    "Normal position": {"zh": "正常位置", "en": "Normal position"},
    "Inner": {"zh": "内侧", "en": "Inner"},
    "Inner position": {"zh": "内侧位置", "en": "Inner position"},
    "Outer": {"zh": "外侧", "en": "Outer"},
    "Outer position": {"zh": "外侧位置", "en": "Outer position"},
    # StringFlow enum items (Near/Far/Pizzicato)
    "Near": {"zh": "近侧", "en": "Near"},
    "Near position": {"zh": "近侧位置", "en": "Near position"},
    "Far": {"zh": "远侧", "en": "Far"},
    "Far position": {"zh": "远侧位置", "en": "Far position"},
    "Pizzicato": {"zh": "拨奏", "en": "Pizzicato"},
    "Pizzicato position": {"zh": "拨奏位置", "en": "Pizzicato position"},
    # StringFlow string/fret enum items
    "String 0": {"zh": "弦 0", "en": "String 0"},
    "String 1": {"zh": "弦 1", "en": "String 1"},
    "String 2": {"zh": "弦 2", "en": "String 2"},
    "String 3": {"zh": "弦 3", "en": "String 3"},
    "Fret 1": {"zh": "品格 1", "en": "Fret 1"},
    "Fret 9": {"zh": "品格 9", "en": "Fret 9"},
    "Fret 12": {"zh": "品格 12", "en": "Fret 12"},
    # StringFlow report messages
    "No animations were generated successfully": {
        "zh": "没有动画生成成功",
        "en": "No animations were generated successfully"},
    # StringFlow section labels used in panel draw
    "初始化": {"zh": "初始化", "en": "Initialization"},
    "Recorder Info I/O": {"zh": "记录器信息 I/O", "en": "Recorder Info I/O"},
    "生成动画": {"zh": "生成动画", "en": "Generate Animation"},
    "左手动画": {"zh": "左手动画", "en": "Left Hand Animation"},
    "右手动画": {"zh": "右手动画", "en": "Right Hand Animation"},
    "弦动画": {"zh": "弦动画", "en": "String Animation"},
    "一键生成全部动画": {"zh": "一键生成全部动画", "en": "Generate All Animations"},
    "导出": {"zh": "导出", "en": "Export"},
    "导入": {"zh": "导入", "en": "Import"},
    "导出到 Unreal": {"zh": "导出到 Unreal", "en": "Export to Unreal"},


    "生成失败: %s": {"zh": "生成失败: %s", "en": "Generation failed: %s"},
    "请选择 .string_flow 文件（且包含 left_hand_animation_file）": {
        "zh": "请选择 .string_flow 文件（且包含 left_hand_animation_file）",
        "en": "Choose a .string_flow file that contains left_hand_animation_file"},
    "请选择 .string_flow 文件（且包含 right_hand_animation_file）": {
        "zh": "请选择 .string_flow 文件（且包含 right_hand_animation_file）",
        "en": "Choose a .string_flow file that contains right_hand_animation_file"},
    "请选择 .string_flow 文件（且包含 string_animation_file）": {
        "zh": "请选择 .string_flow 文件（且包含 string_animation_file）",
        "en": "Choose a .string_flow file that contains string_animation_file"},
    # ═══════════════════════════════════════════════════════════
    # ZhengDrift UI
    # ═══════════════════════════════════════════════════════════
    "ZhengDrift": {"zh": "ZhengDrift", "en": "ZhengDrift"},
    "ZhengDrift 古筝": {"zh": "ZhengDrift 古筝", "en": "ZhengDrift Zheng"},
    "选择左手状态": {"zh": "选择左手状态", "en": "Left Hand State"},
    "选择右手状态": {"zh": "选择右手状态", "en": "Right Hand State"},
    "设置与加载": {"zh": "设置与加载", "en": "Set & Load"},
    "导入/导出标准姿势": {"zh": "导入/导出标准姿势", "en": "Import/Export Standard Pose"},
    "Save Left Hand": {"zh": "保存左手", "en": "Save Left Hand"},
    "Save Right Hand": {"zh": "保存右手", "en": "Save Right Hand"},
    "Load Left Hand": {"zh": "加载左手", "en": "Load Left Hand"},
    "Load Right Hand": {"zh": "加载右手", "en": "Load Right Hand"},
    "导出控制器信息": {"zh": "导出控制器信息", "en": "Export Controller Info"},
    "导入控制器信息": {"zh": "导入控制器信息", "en": "Import Controller Info"},
    "生成左手动画": {"zh": "生成左手动画", "en": "Generate Left Hand Animation"},
    "生成右手动画": {"zh": "生成右手动画", "en": "Generate Right Hand Animation"},
    "生成弦振动动画": {"zh": "生成弦振动动画", "en": "Generate String Vibration Animation"},
    "一键生成全部动画": {"zh": "一键生成全部动画", "en": "Generate All Animations"},
    "复制角色": {"zh": "复制角色", "en": "Duplicate Performer"},
    "重命名当前角色": {"zh": "重命名当前角色", "en": "Rename Current Performer"},
    "新名字": {"zh": "新名字", "en": "New Name"},
    "位置": {"zh": "位置", "en": "Position"},
    "选择左手演奏位置": {"zh": "选择左手演奏位置", "en": "Select left hand playing position"},
    "动作": {"zh": "动作", "en": "Action"},
    "选择左手动作类型": {"zh": "选择左手动作类型", "en": "Select left hand action type"},
    "选择右手演奏位置": {"zh": "选择右手演奏位置", "en": "Select right hand playing position"},
    "选择右手动作类型": {"zh": "选择右手动作类型", "en": "Select right hand action type"},
    "动画文件": {"zh": "动画文件", "en": "Animation File"},
    "动画配置文件路径（.zhengdrift）或手部动画文件路径": {
        "zh": "动画配置文件路径（.zhengdrift）或手部动画文件路径",
        "en": "Animation config path (.zhengdrift) or hand animation file path"},


    "采集头部原点": {"zh": "采集头部原点", "en": "Capture Head Origin"},
    "还原头部原点": {"zh": "还原头部原点", "en": "Restore Head Origin"},
    "Left hand state has been set": {"zh": "左手状态已设置", "en": "Left hand state has been set"},
    "Right hand state has been set": {"zh": "右手状态已设置", "en": "Right hand state has been set"},
    "Left hand state has been loaded": {"zh": "左手状态已加载", "en": "Left hand state has been loaded"},
    "Right hand state has been loaded": {"zh": "右手状态已加载", "en": "Right hand state has been loaded"},
    "已采集头部原点": {"zh": "已采集头部原点", "en": "Head origin captured"},
    "已还原头部原点": {"zh": "已还原头部原点", "en": "Head origin restored"},
    "采集失败：请确认 Head_Control 已创建": {
        "zh": "采集失败：请确认 Head_Control 已创建",
        "en": "Capture failed: make sure Head_Control exists"},
    "骨骼中不存在头部原点，请先采集": {
        "zh": "骨骼中不存在头部原点，请先采集",
        "en": "This armature has no head origin yet; capture one first"},
    "Please select an animation file": {"zh": "请选择动画文件", "en": "Please select an animation file"},
    "Left hand animation generated": {"zh": "左手动画已生成", "en": "Left hand animation generated"},
    "Right hand animation generated": {"zh": "右手动画已生成", "en": "Right hand animation generated"},
    "String vibration animation generated": {
        "zh": "弦振动动画已生成",
        "en": "String vibration animation generated"},
    "头部采样": {"zh": "头部采样", "en": "Head Sampling"},
    "保存 / 加载左右手状态时，会一并采集 / 还原该状态下的头部位置": {
        "zh": "保存 / 加载左右手状态时，会一并采集 / 还原该状态下的头部位置",
        "en": "Saving or loading a hand state also captures or restores the head position for that state"},
    "头部原点 = 默认坐姿下的头部位置（判断哪只手离头更远）": {
        "zh": "头部原点 = 默认坐姿下的头部位置（判断哪只手离头更远）",
        "en": "Head origin = the head position in the default sitting pose (it tells which hand is farther from the head)"},
    "已采集": {"zh": "已采集", "en": "Captured"},
    "未采集": {"zh": "未采集", "en": "Not captured"},
    "No animations were generated": {"zh": "没有生成任何动画", "en": "No animations were generated"},
    "远端（0 弦区域）": {"zh": "远端（0 弦区域）", "en": "Far (0-string zone)"},
    "中间（10 弦区域）": {"zh": "中间（10 弦区域）", "en": "Middle (10-string zone)"},
    "近端（20 弦区域）": {"zh": "近端（20 弦区域）", "en": "Near (20-string zone)"},
    "普通拨弦": {"zh": "普通拨弦", "en": "Normal pluck"},
    "按弦": {"zh": "按弦", "en": "Press"},
    "摇指": {"zh": "摇指", "en": "Tremolo"},
    "Press": {"zh": "按", "en": "Press"},
    "Tremolo": {"zh": "摇指", "en": "Tremolo"},
    "Generated %d animation(s)": {"zh": "已生成 %d 段动画", "en": "Generated %d animation(s)"},
    "头部样本 %d/12，头部原点%s": {"zh": "头部样本 %d/12，头部原点%s", "en": "Head samples %d/12, head origin %s"},
    # ═══════════════════════════════════════════════════════════
    # HarpGlide UI
    # ═══════════════════════════════════════════════════════════
    "Harp Glide": {"zh": "Harp Glide", "en": "Harp Glide"},
    "HarpGlide 竖琴": {"zh": "HarpGlide 竖琴", "en": "HarpGlide Harp"},
    "竖琴设置": {"zh": "竖琴设置", "en": "Harp Settings"},
    "弦数": {"zh": "弦数", "en": "String Count"},
    "左远": {"zh": "左远", "en": "Left Far"},
    "左近": {"zh": "左近", "en": "Left Near"},
    "左中远": {"zh": "左中远", "en": "Left Mid-Far"},
    "左中近": {"zh": "左中近", "en": "Left Mid-Near"},
    "右远": {"zh": "右远", "en": "Right Far"},
    "右近": {"zh": "右近", "en": "Right Near"},
    "双排弦": {"zh": "双排弦", "en": "Double String Row"},
    "双排弦（导出 s0end_L）": {"zh": "双排弦（导出 s0end_L）", "en": "Double String Row (export s0end_L)"},
    "保存配置到骨骼": {"zh": "保存配置到骨骼", "en": "Save Config to Skeleton"},
    "初始化": {"zh": "初始化", "en": "Initialization"},
    "Setup Objects": {"zh": "设置对象", "en": "Setup Objects"},
    "切换双排弦后需重新 Setup Objects": {"zh": "切换双排弦后需重新 Setup Objects", "en": "Re-run Setup Objects after toggling Double String Row"},
    "状态设置": {"zh": "状态设置", "en": "State Settings"},
    "手部 + 头部姿势": {"zh": "手部 + 头部姿势", "en": "Hand + Head Pose"},
    "手": {"zh": "手", "en": "Hand"},
    "状态": {"zh": "状态", "en": "State"},
    "踏板（D/C/B→左脚，E/F/G/A→右脚）": {"zh": "踏板（D/C/B→左脚，E/F/G/A→右脚）", "en": "Pedal (D/C/B → left foot, E/F/G/A → right foot)"},
    "唱名": {"zh": "唱名", "en": "Note Name"},
    "位置": {"zh": "位置", "en": "Position"},
    "竖琴倾斜状态": {"zh": "竖琴倾斜状态", "en": "Harp Tilt State"},
    "脚部休息位置": {"zh": "脚部休息位置", "en": "Foot Rest Position"},
    "数据文件 (.harpist)": {"zh": "数据文件 (.harpist)", "en": "Data File (.harpist)"},
    "Export .harpist": {"zh": "导出 .harpist", "en": "Export .harpist"},
    "Import .harpist": {"zh": "导入 .harpist", "en": "Import .harpist"},
    "生成动画": {"zh": "生成动画", "en": "Generate Animation"},
    "演奏者动画": {"zh": "演奏者动画", "en": "Performer Animation"},
    "乐器动画": {"zh": "乐器动画", "en": "Instrument Animation"},
    "一键生成所有动画": {"zh": "一键生成所有动画", "en": "Generate All Animations"},
    "生成弦 Shape Key": {"zh": "生成弦 Shape Key", "en": "Generate String Shape Key"},
    "批量生成所有弦 Shape Key": {"zh": "批量生成所有弦 Shape Key", "en": "Batch Generate All String Shape Keys"},
    "线性分布弦位置": {"zh": "线性分布弦位置", "en": "Linear String Distribution"},
    "复制角色": {"zh": "复制角色", "en": "Duplicate Performer"},
    "重命名当前角色": {"zh": "重命名当前角色", "en": "Rename Current Performer"},
    "新名字": {"zh": "新名字", "en": "New Name"},
    "选中两端 Empty，中间弦标记将线性分布": {
        "zh": "选中两端 Empty，中间弦标记将线性分布",
        "en": "Select two end Empty objects; intermediate string markers will be distributed linearly"},
    "更名shape key方向": {"zh": "更名shape key方向", "en": "Rename Shape Key Side"},
    "方向": {"zh": "方向", "en": "Side"},
    "左": {"zh": "左", "en": "Left"},
    "右": {"zh": "右", "en": "Right"},
    "补 _L 后缀": {"zh": "补 _L 后缀", "en": "append _L suffix"},
    "补 _R 后缀": {"zh": "补 _R 后缀", "en": "append _R suffix"},
    "string 开头的 Shape Key 将补 _L / _R 后缀": {
        "zh": "string 开头的 Shape Key 将补 _L / _R 后缀",
        "en": "Shape keys starting with \"string\" get an _L / _R suffix"},
    "已带 _L / _R 的会自动跳过": {
        "zh": "已带 _L / _R 的会自动跳过",
        "en": "Keys that already carry _L / _R are skipped"},
    "请先选中至少一个网格物体": {
        "zh": "请先选中至少一个网格物体",
        "en": "Please select at least one mesh object first"},
    "选中的物体没有 Shape Key": {
        "zh": "选中的物体没有 Shape Key",
        "en": "The selected objects have no shape keys"},
    "已更名 %d 个 Shape Key": {
        "zh": "已更名 %d 个 Shape Key",
        "en": "Renamed %d shape key(s)"},
    "已更名 %d 个 Shape Key（跳过：已带方向后缀 %d 个，同名 %d 个）": {
        "zh": "已更名 %d 个 Shape Key（跳过：已带方向后缀 %d 个，同名 %d 个）",
        "en": "Renamed %d shape key(s) (skipped: %d already carrying a side suffix, %d with a duplicate name)"},


    "Harp Glide 竖琴": {"zh": "Harp Glide 竖琴", "en": "Harp Glide Harp"},
    "竖琴配置已保存": {"zh": "竖琴配置已保存", "en": "Harp settings saved"},
    "脚部休息位置已保存": {"zh": "脚部休息位置已保存", "en": "Foot rest position saved"},
    "脚部休息位置已加载": {"zh": "脚部休息位置已加载", "en": "Foot rest position loaded"},
    "已保存手部+头部姿势：%s %s": {"zh": "已保存手部+头部姿势：%s %s", "en": "Hand + head pose saved: %s %s"},
    "已加载手部+头部姿势：%s %s": {"zh": "已加载手部+头部姿势：%s %s", "en": "Hand + head pose loaded: %s %s"},
    "踏板已保存：%s %s": {"zh": "踏板已保存：%s %s", "en": "Pedal saved: %s %s"},
    "踏板已加载：%s %s": {"zh": "踏板已加载：%s %s", "en": "Pedal loaded: %s %s"},
    "竖琴倾斜已保存：%s": {"zh": "竖琴倾斜已保存：%s", "en": "Harp tilt saved: %s"},
    "竖琴倾斜已加载：%s": {"zh": "竖琴倾斜已加载：%s", "en": "Harp tilt loaded: %s"},
    "请先选择有效的 .harpglide 报告文件": {
        "zh": "请先选择有效的 .harpglide 报告文件",
        "en": "Choose a valid .harpglide report file first"},
    "演奏者动画生成完成": {"zh": "演奏者动画生成完成", "en": "Performer animation generated"},
    "乐器动画生成完成": {"zh": "乐器动画生成完成", "en": "Instrument animation generated"},
    "全部动画生成完成": {"zh": "全部动画生成完成", "en": "All animations generated"},
    "批量生成完成": {"zh": "批量生成完成", "en": "Batch generation finished"},
    "线性分布完成": {"zh": "线性分布完成", "en": "Linear distribution finished"},
    "HarpGlide 控件已就绪（弦数：%d）": {
        "zh": "HarpGlide 控件已就绪（弦数：%d）",
        "en": "HarpGlide controllers are ready (strings: %d)"},
    "弦 %d Shape Key 创建完成": {"zh": "弦 %d Shape Key 创建完成", "en": "String %d shape key created"},
    "Left": {"zh": "左手", "en": "Left"},
    "Right": {"zh": "右手", "en": "Right"},
    "生成失败：%s": {"zh": "生成失败：%s", "en": "Generation failed: %s"},
    "失败：%s": {"zh": "失败：%s", "en": "Failed: %s"},
    # ═══════════════════════════════════════════════════════════
    # WindRise UI
    # ═══════════════════════════════════════════════════════════
    "Wind Rise": {"zh": "Wind Rise", "en": "Wind Rise"},
    "WindRise 吹奏": {"zh": "WindRise 吹奏", "en": "WindRise Wind"},
    "初始化": {"zh": "初始化", "en": "Initialization"},
    "Setup Objects": {"zh": "设置对象", "en": "Setup Objects"},
    "对象选择": {"zh": "对象选择", "en": "Object Selection"},
    "人物Mesh": {"zh": "人物Mesh", "en": "Character Mesh"},
    "乐器: （未设置，请在「角色操作」选择目标乐器）": {
        "zh": "乐器: （未设置，请在「角色操作」选择目标乐器）",
        "en": "Instrument: (not set, please select target instrument in Performer Ops)"},
    "人物 Shape Key（嘴唇）": {"zh": "人物 Shape Key（嘴唇）", "en": "Character Shape Key (Lips)"},
    "乐器 Shape Key": {"zh": "乐器 Shape Key", "en": "Instrument Shape Key"},
    "乐器说明": {"zh": "乐器说明", "en": "Instrument Description"},
    "添加": {"zh": "添加", "en": "Add"},
    "（尚未添加 Shape Key）": {"zh": "（尚未添加 Shape Key）", "en": "(No Shape Keys added yet)"},
    "状态管理": {"zh": "状态管理", "en": "State Management"},
    "当前音高": {"zh": "当前音高", "en": "Current Note"},
    "保存状态": {"zh": "保存状态", "en": "Save State"},
    "加载状态": {"zh": "加载状态", "en": "Load State"},
    "数据文件 (.wind)": {"zh": "数据文件 (.wind)", "en": "Data File (.wind)"},
    "乐器类型": {"zh": "乐器类型", "en": "Instrument Type"},
    "自定义类型": {"zh": "自定义类型", "en": "Custom Type"},
    "最小": {"zh": "最小", "en": "Min"},
    "最大": {"zh": "最大", "en": "Max"},
    "导出 .wind": {"zh": "导出 .wind", "en": "Export .wind"},
    "导入 .wind": {"zh": "导入 .wind", "en": "Import .wind"},
    "导出到 Unreal": {"zh": "导出到 Unreal", "en": "Export to Unreal"},
    "生成动画": {"zh": "生成动画", "en": "Generate Animation"},
    "请先选择含 Shape Key 的 Mesh": {"zh": "请先选择含 Shape Key 的 Mesh", "en": "Please select a Mesh with Shape Keys first"},
    # WindRise report messages
    "WindRise 控件已就绪": {"zh": "WindRise 控件已就绪", "en": "WindRise controls ready"},
    "请先在「角色生成器」初始化角色": {
        "zh": "请先在「角色生成器」初始化角色",
        "en": "Please initialize the character in 'Performer Generator' first"},
    "音高 %s 保存完成": {"zh": "音高 %s 保存完成", "en": "Note %s saved"},
    "保存失败: %s": {"zh": "保存失败: %s", "en": "Save failed: %s"},
    "音高 %s 加载完成": {"zh": "音高 %s 加载完成", "en": "Note %s loaded"},
    "加载失败: %s": {"zh": "加载失败: %s", "en": "Load failed: %s"},
    "导出完成: %s": {"zh": "导出完成: %s", "en": "Export complete: %s"},
    "导出失败: %s": {"zh": "导出失败: %s", "en": "Export failed: %s"},
    "文件不存在: %s": {"zh": "文件不存在: %s", "en": "File not found: %s"},
    "导入完成": {"zh": "导入完成", "en": "Import complete"},
    "导入失败: %s": {"zh": "导入失败: %s", "en": "Import failed: %s"},
    "请先选择 .wind_rise 文件": {"zh": "请先选择 .wind_rise 文件", "en": "Please select a .wind_rise file first"},
    "选择的文件不是 .wind_rise 文件": {"zh": "选择的文件不是 .wind_rise 文件", "en": "Selected file is not a .wind_rise file"},
    "动画生成完成": {"zh": "动画生成完成", "en": "Animation generation complete"},
    "动画生成失败: %s": {"zh": "动画生成失败: %s", "en": "Animation generation failed: %s"},
    "请从下拉菜单选择一个 Shape Key": {
        "zh": "请从下拉菜单选择一个 Shape Key",
        "en": "Please select a Shape Key from the dropdown menu"},
    "找不到当前角色": {"zh": "找不到当前角色", "en": "Cannot find current performer"},
    "名字只能用英文字母和数字": {"zh": "名字只能用英文字母和数字", "en": "Name can only use English letters and digits"},
    "新名字与当前相同": {"zh": "新名字与当前相同", "en": "New name is same as current"},
    "已存在名字 %s": {"zh": "已存在名字 %s", "en": "Name %s already exists"},
    "重命名失败：%s": {"zh": "重命名失败：%s", "en": "Rename failed: %s"},
    "已重命名为 %s": {"zh": "已重命名为 %s", "en": "Renamed to %s"},
    "请先选中要复制的角色": {"zh": "请先选中要复制的角色", "en": "Please select the performer to duplicate first"},
    "找不到角色 %s": {"zh": "找不到角色 %s", "en": "Performer %s not found"},
    "复制失败：%s": {"zh": "复制失败：%s", "en": "Duplicate failed: %s"},
    "复制集合失败": {"zh": "复制集合失败", "en": "Failed to duplicate collection"},
    "已复制为 %s": {"zh": "已复制为 %s", "en": "Duplicated as %s"},
    # WindRise PropertyGroup properties
    "新人物 SK": {"zh": "新人物 SK", "en": "New Character SK"},
    "从人物 Mesh 选择要添加的 Shape Key": {
        "zh": "从人物 Mesh 选择要添加的 Shape Key",
        "en": "Select a Shape Key to add from character Mesh"},
    "新乐器 SK": {"zh": "新乐器 SK", "en": "New Instrument SK"},
    "从乐器 Mesh 选择要添加的 Shape Key": {
        "zh": "从乐器 Mesh 选择要添加的 Shape Key",
        "en": "Select a Shape Key to add from instrument Mesh"},
    "自定义乐器类型": {"zh": "自定义乐器类型", "en": "Custom Instrument Type"},
    "自定义乐器类型名称": {"zh": "自定义乐器类型名称", "en": "Custom instrument type name"},
    "最小音高": {"zh": "最小音高", "en": "Min Note"},
    "最大音高": {"zh": "最大音高", "en": "Max Note"},
    ".wind_rise 文件": {"zh": ".wind_rise 文件", "en": ".wind_rise File"},
    "动画汇总 .wind_rise 文件路径": {
        "zh": "动画汇总 .wind_rise 文件路径",
        "en": "Path to animation summary .wind_rise file"},
    "包含嘴唇 Shape Key 的角色网格": {
        "zh": "包含嘴唇 Shape Key 的角色网格",
        "en": "Character mesh containing lip Shape Keys"},
    "指法说明 / 乐器描述（自由文本）": {
        "zh": "指法说明 / 乐器描述（自由文本）",
        "en": "Fingering instructions / instrument description (free text)"},
    "当前正在编辑的 MIDI 音符号": {
        "zh": "当前正在编辑的 MIDI 音符号",
        "en": "MIDI note currently being edited"},
    "导出到 .wind 的 instrument_type": {
        "zh": "导出到 .wind 的 instrument_type",
        "en": "instrument_type for .wind export"},
    "显示初始化": {"zh": "显示初始化", "en": "Show Initialization"},
    "展开/折叠初始化区（Setup / 对象选择 / Shape Key / 乐器说明）": {
        "zh": "展开/折叠初始化区（Setup / 对象选择 / Shape Key / 乐器说明）",
        "en": "Expand/collapse initialization area (Setup / object selection / Shape Key / description)"},
    "显示人物 Shape Key": {"zh": "显示人物 Shape Key", "en": "Show Character Shape Key"},
    "显示乐器 Shape Key": {"zh": "显示乐器 Shape Key", "en": "Show Instrument Shape Key"},
    "展开/折叠 Shape Key 区": {"zh": "展开/折叠 Shape Key 区", "en": "Expand/collapse Shape Key area"},
    # WindRise MIDI note items
    "MIDI 音高 %s": {"zh": "MIDI 音高 %s", "en": "MIDI note %s"},


    "已捕获 controller_root_offset 到 rest_offset": {
        "zh": "已捕获 controller_root_offset 到 rest_offset",
        "en": "Captured controller_root_offset into rest_offset"},
    "未找到 controller_root_offset，请先 Setup Objects": {
        "zh": "未找到 controller_root_offset，请先 Setup Objects",
        "en": "controller_root_offset not found; run Setup Objects first"},
    # ═══════════════════════════════════════════════════════════
    # BeatBloom UI
    # ═══════════════════════════════════════════════════════════
    "BeatBloom": {"zh": "BeatBloom", "en": "BeatBloom"},
    "BeatBloom 打击乐": {"zh": "BeatBloom 打击乐", "en": "BeatBloom Percussion"},
    "DrumKit Config": {"zh": "鼓组配置", "en": "DrumKit Config"},
    "Load DrumKit Config": {"zh": "加载鼓组配置", "en": "Load DrumKit Config"},
    "Initialization": {"zh": "初始化", "en": "Initialization"},
    "Setup Objects": {"zh": "设置对象", "en": "Setup Objects"},
    "Set / Load State": {"zh": "设置/加载状态", "en": "Set / Load State"},
    "Component": {"zh": "组件", "en": "Component"},
    "State": {"zh": "状态", "en": "State"},
    "Hit state": {"zh": "击打状态", "en": "Hit state"},
    "肢体": {"zh": "肢体", "en": "Limb"},
    "打法": {"zh": "打法", "en": "Technique"},
    "默认打法": {"zh": "默认打法", "en": "Default technique"},
    "用哪条肢体打这颗鼓": {
        "zh": "用哪条肢体打这颗鼓",
        "en": "Which limb hits this drum"},
    "这颗鼓这条肢体的哪种打法": {
        "zh": "这颗鼓这条肢体的哪种打法",
        "en": "Which technique this limb uses for this drum"},
    "（无可驱动肢体）": {"zh": "（无可驱动肢体）", "en": "(no drivable limb)"},
    "已保存 %s / %s / %s": {
        "zh": "已保存 %s / %s / %s",
        "en": "Saved %s / %s / %s"},
    "Mapping Helpers": {"zh": "映射辅助", "en": "Mapping Helpers"},
    "Slot": {"zh": "槽位", "en": "Slot"},
    "Mapping State": {"zh": "映射状态", "en": "Mapping State"},
    "Mapping helper slot (A/B/C/D)": {"zh": "Mapping helper 槽位 (A/B/C/D)", "en": "Mapping helper slot (A/B/C/D)"},
    "Save Mapping": {"zh": "保存映射", "en": "Save Mapping"},
    "Load Mapping": {"zh": "加载映射", "en": "Load Mapping"},
    "已保存 Mapping %s": {"zh": "已保存 Mapping %s", "en": "Saved Mapping %s"},
    "已采集 Mapping %s": {"zh": "已采集 Mapping %s", "en": "Collected Mapping %s"},
    "已加载 Mapping %s": {"zh": "已加载 Mapping %s", "en": "Loaded Mapping %s"},
    "骨骼中不存在 Mapping %s，请先 Save": {
        "zh": "骨骼中不存在 Mapping %s，请先 Save",
        "en": "Mapping %s not found on the skeleton, please Save first"},
    "采集四个槽位的手部中点与头部位置": {
        "zh": "采集四个槽位的手部中点与头部位置",
        "en": "Collect the hand midpoint and head position for the four slots"},
    "采集四个槽位的手部中点、头部位置与左右手位置+旋转": {
        "zh": "采集四个槽位的手部中点、头部位置与左右手位置+旋转",
        "en": "Collect the hand midpoint, head position, and left/right hand "
              "location + rotation for the four slots"},
    "槽位 A 为默认坐姿（头部原点），B/C/D 请分别采集三个极端坐姿": {
        "zh": "槽位 A 为默认坐姿（头部原点），B/C/D 请分别采集三个极端坐姿",
        "en": "Slot A is the default sitting pose (head origin); collect the "
              "other three slots as three extreme sitting poses"},
    "采集失败：请确认 Middle_Hand / Head_Control / H_L / H_R 已创建": {
        "zh": "采集失败：请确认 Middle_Hand / Head_Control / H_L / H_R 已创建",
        "en": "Capture failed: make sure Middle_Hand / Head_Control / H_L / H_R exist"},
    "已采集槽位：%s": {"zh": "已采集槽位：%s", "en": "Collected slots: %s"},
    "（无）": {"zh": "（无）", "en": "(none)"},
    "Export / Import": {"zh": "导出/导入", "en": "Export / Import"},
    "Export .drummer": {"zh": "导出 .drummer", "en": "Export .drummer"},
    "Import .drummer": {"zh": "导入 .drummer", "en": "Import .drummer"},
    "Animation": {"zh": "动画", "en": "Animation"},
    "Execute Animation": {"zh": "执行动画", "en": "Execute Animation"},
    "复制角色": {"zh": "复制角色", "en": "Duplicate Performer"},
    "重命名当前角色": {"zh": "重命名当前角色", "en": "Rename Current Performer"},
    "新名字": {"zh": "新名字", "en": "New Name"},


    "请先选中目标骨骼": {"zh": "请先选中目标骨骼", "en": "Select a target armature first"},
    "骨骼中没有残留的旧 state 键": {
        "zh": "骨骼中没有残留的旧 state 键",
        "en": "No legacy state keys left on this armature"},
    "已清理 %d 个旧版残留 state 键": {"zh": "已清理 %d 个旧版残留 state 键", "en": "Cleared %d legacy state keys"},
    "BeatBloom 控件已就绪": {"zh": "BeatBloom 控件已就绪", "en": "BeatBloom controllers are ready"},
    "请选择 .drumkit 文件": {"zh": "请选择 .drumkit 文件", "en": "Choose a .drumkit file"},
    "请先加载 Drumkit 配置": {"zh": "请先加载 Drumkit 配置", "en": "Load a drumkit config first"},
    "已保存 rest 状态": {"zh": "已保存 rest 状态", "en": "Rest state saved"},
    "请先选择有效的 .beatbloom 文件": {
        "zh": "请先选择有效的 .beatbloom 文件",
        "en": "Choose a valid .beatbloom file first"},
    "已加载 drumkit：%s": {"zh": "已加载 drumkit：%s", "en": "Drumkit loaded: %s"},
    "已加载 %s": {"zh": "已加载 %s", "en": "Loaded %s"},
    "骨骼中不存在 %s 状态数据，请先 Set": {
        "zh": "骨骼中不存在 %s 状态数据，请先 Set",
        "en": "This armature has no %s state data yet; use Set first"},
    "动画已生成：%s": {"zh": "动画已生成：%s", "en": "Animation generated: %s"},
    "加载失败：%s": {"zh": "加载失败：%s", "en": "Load failed: %s"},
    "找不到动画文件：%s": {"zh": "找不到动画文件：%s", "en": "Animation file not found: %s"},
    "找不到 shape key 动画文件：%s": {
        "zh": "找不到 shape key 动画文件：%s",
        "en": "Shape key animation file not found: %s"},
    "执行动画时出错：%s": {"zh": "执行动画时出错：%s", "en": "Failed while running the animation: %s"},
    "复制集合失败：%s": {"zh": "复制集合失败：%s", "en": "Copying the collection failed: %s"},
    "Limbs": {"zh": "肢体", "en": "Limbs"},
    # ═══════════════════════════════════════════════════════════
    # 公共工具 (common/tools/)
    # ═══════════════════════════════════════════════════════════
    "修正手指骨骼": {"zh": "修正手指骨骼", "en": "Fix Finger Bones"},
    "提示：请先选择一个参照物体，再选中一段手指骨骼链": {
        "zh": "提示：请先选择一个参照物体，再选中一段手指骨骼链",
        "en": "Tip: First select a reference object, then select a finger bone chain"},
    "① 物体模式：先选「参照物」，再选「骨架」为活动对象": {
        "zh": "① 物体模式：先选「参照物」，再选「骨架」为活动对象",
        "en": "① Object Mode: Select 'Reference' first, then select 'Skeleton' as active object"},
    "② 进入编辑模式，选中手指骨骼链的「根骨骼」": {
        "zh": "② 进入编辑模式，选中手指骨骼链的「根骨骼」",
        "en": "② Enter Edit Mode, select the 'root bone' of the finger bone chain"},
    "③ 点击下方按钮执行": {
        "zh": "③ 点击下方按钮执行",
        "en": "③ Click the button below to execute"},
    "骨骼/控制器映射": {"zh": "骨骼/控制器映射", "en": "Bone/Controller Mapping"},
    "提示：自动使用当前演奏者的目标骨骼；添加映射（骨骼 → 控制器）后同步/导出": {
        "zh": "提示：自动使用当前演奏者的目标骨骼；添加映射（骨骼 → 控制器）后同步/导出",
        "en": "Tip: Automatically uses the current performer's target skeleton; sync/export after adding mappings (bone → controller)"},
    "警告：请先在「角色选择器」中选中演奏者并设置目标骨骼": {
        "zh": "警告：请先在「角色选择器」中选中演奏者并设置目标骨骼",
        "en": "Warning: Please select a performer in Performer Selector and set target skeleton first"},
    "添加": {"zh": "添加", "en": "Add"},
    "同步": {"zh": "同步", "en": "Sync"},
    "导出": {"zh": "导出", "en": "Export"},
    "导入": {"zh": "导入", "en": "Import"},
    "未初始化映射集合": {"zh": "未初始化映射集合", "en": "Uninitialized mapping collection"},
    "骨骼": {"zh": "骨骼", "en": "Bone"},
    "控制器": {"zh": "控制器", "en": "Controller"},
    "删除映射项": {"zh": "删除映射项", "en": "Delete Mapping Item"},
    "浏览文件": {"zh": "浏览文件", "en": "Browse File"},
    "骨骼控制器映射": {"zh": "骨骼控制器映射", "en": "Bone Controller Mapping"},
    "映射文件的保存/加载路径": {"zh": "映射文件的保存/加载路径", "en": "Save/load path for mapping file"},
    "显示骨骼映射": {"zh": "显示骨骼映射", "en": "Show Bone Mapping"},
    "展开/折叠骨骼控制器映射模块": {"zh": "展开/折叠骨骼控制器映射模块", "en": "Expand/collapse bone controller mapping module"},
    "轴旋转工具": {"zh": "轴旋转工具", "en": "Axis Rotation Tool"},
    "轴移动工具": {"zh": "轴移动工具", "en": "Axis Translation Tool"},
    "重置旋转": {"zh": "重置旋转", "en": "Reset Rotation"},
    "重置移动": {"zh": "重置移动", "en": "Reset Translation"},
    "物体1": {"zh": "物体1", "en": "Object 1"},
    "物体2": {"zh": "物体2", "en": "Object 2"},
    "角度": {"zh": "角度", "en": "Angle"},
    "距离": {"zh": "距离", "en": "Distance"},
    "物体2（旋转轴终点）": {"zh": "物体2（旋转轴终点）", "en": "Object 2 (rotation axis endpoint)"},
    "物体2（移动方向终点）": {"zh": "物体2（移动方向终点）", "en": "Object 2 (translation direction endpoint)"},
    "未初始化轴旋转参数": {"zh": "未初始化轴旋转参数", "en": "Axis rotation settings not initialized"},
    "未初始化轴移动参数": {"zh": "未初始化轴移动参数", "en": "Axis translation settings not initialized"},


    "请先在路径框中填写或浏览选择文件路径": {
        "zh": "请先在路径框中填写或浏览选择文件路径",
        "en": "Fill in the path box or browse to a file first"},
    "控制器同步完成": {"zh": "控制器同步完成", "en": "Controllers synced"},
    "映射已导出：": {"zh": "映射已导出：", "en": "Mapping exported: "},
    "映射已导入：": {"zh": "映射已导入：", "en": "Mapping imported: "},
    "手指骨骼修正完成": {"zh": "手指骨骼修正完成", "en": "Finger bones fixed"},
    "修正失败: ": {"zh": "修正失败: ", "en": "Fix failed: "},
    # ═══════════════════════════════════════════════════════════
    # 工具模块提示文本
    # ═══════════════════════════════════════════════════════════
    "提示：请先选中两个对象（起点 → 终点）定义弦的位置": {
        "zh": "提示：请先选中两个对象（起点 → 终点）定义弦的位置",
        "en": "Tip: First select two objects (start → end) to define string position"},
    "① 物体模式：选中「起点」和「终点」两个对象（且仅这两个）": {
        "zh": "① 物体模式：选中「起点」和「终点」两个对象（且仅这两个）",
        "en": "① Object Mode: Select 'Start' and 'End' objects (and only these two)"},
    "② 设置下方「弦序号」、「振幅」与推拉方向": {
        "zh": "② 设置下方「弦序号」、「振幅」与推拉方向",
        "en": "② Set 'String Index', 'Amplitude' and push/pull direction below"},
    "③ 点击下方按钮，生成弦并创建 0~20 品 shape key": {
        "zh": "③ 点击下方按钮，生成弦并创建 0~20 品 shape key",
        "en": "③ Click the button below to generate strings and create fret 0~20 shape keys"},
    "弦序号": {"zh": "弦序号", "en": "String Index"},
    "振幅": {"zh": "振幅", "en": "Amplitude"},
    "为选中钢琴键创建 Basis + pressed shape keys": {
        "zh": "为选中钢琴键创建 Basis + pressed shape keys",
        "en": "Create Basis + pressed shape keys for selected piano key"},
    "提示：先选中两个端点对象（start / end），再执行": {
        "zh": "提示：先选中两个端点对象（start / end），再执行",
        "en": "Tip: Select two endpoint objects (start / end) first, then execute"},
    "提示：先选中已细分好的琴弦对象，再执行": {
        "zh": "提示：先选中已细分好的琴弦对象，再执行",
        "en": "Tip: Select an already-subdivided string object first, then execute"},
    "法线取反": {"zh": "法线取反", "en": "Flip Normal"},
    "是否将琴弦偏移（弯曲）方向取反（向指板平面另一侧弯，等价于法线方向取反）": {
        "zh": "是否将琴弦偏移（弯曲）方向取反（向指板平面另一侧弯，等价于法线方向取反）",
        "en": "Whether to reverse the string offset (bend) direction (bend to the other side of the fretboard plane, equivalent to flipping normal direction)"},
    "弦号": {"zh": "弦号", "en": "String Number"},
    "先选中弦（或用弦序号），再执行；需先 Setup 并定位弦记录器": {
        "zh": "先选中弦（或用弦序号），再执行；需先 Setup 并定位弦记录器",
        "en": "Select a string (or use string index) first, then execute; requires Setup and string recorder positioning first"},
    "提示：先选中两个端点记录器（如 s0head / s20head），再执行": {
        "zh": "提示：先选中两个端点记录器（如 s0head / s20head），再执行",
        "en": "Tip: Select two endpoint recorders (e.g. s0head / s20head) first, then execute"},
    "将把该序号范围内的所有记录器线性分布在两端点之间": {
        "zh": "将把该序号范围内的所有记录器线性分布在两端点之间",
        "en": "Will linearly distribute all recorders within this index range between the two endpoints"},
    "一键创建琴弦": {"zh": "一键创建琴弦", "en": "Create Strings (One Click)"},
    "生成ShapeKey": {"zh": "生成ShapeKey", "en": "Generate ShapeKey"},
    "生成弦 Shape Key": {"zh": "生成弦 Shape Key", "en": "Generate String Shape Key"},
    "生成所有弦 Shape Key": {"zh": "生成所有弦 Shape Key", "en": "Generate All String Shape Keys"},
    "线性分布记录器": {"zh": "线性分布记录器", "en": "Linear Distribute Recorders"},
    "弦的索引（0-20）": {"zh": "弦的索引（0-20）", "en": "String index (0-20)"},
    "弦振动的偏移比例（实际偏移 = 弦长 * 比例）": {
        "zh": "弦振动的偏移比例（实际偏移 = 弦长 * 比例）",
        "en": "String vibration offset ratio (actual offset = string length * ratio)"},
    "振幅比例": {"zh": "振幅比例", "en": "Amplitude Ratio"},

    # ═══════════════════════════════════════════════════════════
    # KeyRipple 工具模块 (key_ripple/tools/)
    # ═══════════════════════════════════════════════════════════
    "为钢琴键创建 Shape Keys": {"zh": "为钢琴键创建 Shape Keys", "en": "Create Shape Keys for Piano Keys"},
    "为钢琴键创建 shape keys": {"zh": "为钢琴键创建 shape keys", "en": "Create shape keys for piano keys"},
    "创建钢琴键 Shape Keys": {"zh": "创建钢琴键 Shape Keys", "en": "Create Piano Key Shape Keys"},
    "为所有选中钢琴键创建 Basis 与 pressed shape keys": {
        "zh": "为所有选中钢琴键创建 Basis 与 pressed shape keys",
        "en": "Create Basis and pressed shape keys for all selected piano keys"},
    "钢琴键 shape keys 创建完成": {"zh": "钢琴键 shape keys 创建完成", "en": "Piano key shape keys creation completed"},
    "创建失败: %s": {"zh": "创建失败: %s", "en": "Creation failed: %s"},
    "为选中物体的每个按键创建 Basis + pressed shape key": {
        "zh": "为选中物体的每个按键创建 Basis + pressed shape key",
        "en": "Create Basis + pressed shape key for each key of selected object"},
    "没有选中任何物体": {"zh": "没有选中任何物体", "en": "No objects selected"},
    "请在3D视图中运行此脚本": {"zh": "请在3D视图中运行此脚本", "en": "Please run this script in the 3D Viewport"},
    "跳过非网格物体: %s": {"zh": "跳过非网格物体: %s", "en": "Skipping non-mesh object: %s"},
    "已为 %s 创建形状键: Basis 和 %s": {"zh": "已为 %s 创建形状键: Basis 和 %s", "en": "Created shape keys for %s: Basis and %s"},
    "导出 .avatar（Unreal 引擎格式：坐标 ×100，Y 轴取反，旋转取共轭）": {
        "zh": "导出 .avatar（Unreal 引擎格式：坐标 ×100，Y 轴取反，旋转取共轭）",
        "en": "Export .avatar (Unreal engine format: coordinates ×100, Y axis flipped, rotation conjugated)"},
    "已导出 Unreal 格式 → %s": {"zh": "已导出 Unreal 格式 → %s", "en": "Exported Unreal format → %s"},
    "导出失败：%s": {"zh": "导出失败：%s", "en": "Export failed: %s"},

    # ═══════════════════════════════════════════════════════════
    # FretDance 工具模块 (fret_dance/tools/)
    # ═══════════════════════════════════════════════════════════
    "生成弦（shape key）": {"zh": "生成弦（shape key）", "en": "Create String (shape key)"},
    "已成功创建弦 %s": {"zh": "已成功创建弦 %s", "en": "String %s created successfully"},
    "补充推拉弦 shape key": {"zh": "补充推拉弦 shape key", "en": "Add Bend Shape Keys"},
    "选中已有弦振动 shape key 的网格后执行；可一次处理网格里的多根弦": {
        "zh": "选中已有弦振动 shape key 的网格后执行；可一次处理网格里的多根弦",
        "en": "Select a mesh that already has string vibration shape keys; multiple strings in the mesh are processed at once"},
    "12 品处取相邻弦的间距作为参考推拉距离，1 品为零并向高把位递减": {
        "zh": "12 品处取相邻弦的间距作为参考推拉距离，1 品为零并向高把位递减",
        "en": "Use adjacent-string spacing at fret 12 as the reference bend distance; it is zero at fret 1 and decreases toward higher frets"},
    "生成 s{弦号}fret{品号}bend，可与已有振动 shape key 同时叠加": {
        "zh": "生成 s{弦号}fret{品号}bend，可与已有振动 shape key 同时叠加",
        "en": "Creates s{string}fret{fret}bend, which can be layered with existing vibration shape keys"},
    "推拉时品丝两侧的弦段一起变形，琴桥和琴头两端固定": {
        "zh": "推拉时品丝两侧的弦段一起变形，琴桥和琴头两端固定",
        "en": "Both string segments around the fret deform together, with the bridge and nut ends fixed"},
    "推弦（勾选为推，不勾选为拉）": {
        "zh": "推弦（勾选为推，不勾选为拉）",
        "en": "Push String (checked = push, unchecked = pull)"},
    "勾选：朝低音弦一侧推；不勾选：朝高音弦一侧拉": {
        "zh": "勾选：朝低音弦一侧推；不勾选：朝高音弦一侧拉",
        "en": "Checked: push toward the lower-pitched strings; unchecked: pull toward the higher-pitched strings"},
    "勾选：朝低音弦一侧推；不勾选：朝高音弦一侧拉。只影响推拉弦 shape key，不影响振动方向。": {
        "zh": "勾选：朝低音弦一侧推；不勾选：朝高音弦一侧拉。只影响推拉弦 shape key，不影响振动方向。",
        "en": "Checked: push toward the lower-pitched strings; unchecked: pull toward the higher-pitched strings. Affects bend shape keys only, not vibration directions."},
    "已补充推拉弦 shape key：%d 根弦，新增 %d 个，更新 %d 个": {
        "zh": "已补充推拉弦 shape key：%d 根弦，新增 %d 个，更新 %d 个",
        "en": "Added bend shape keys: %d strings, %d new, %d updated"},

    # ═══════════════════════════════════════════════════════════
    # 通用报告消息
    # ═══════════════════════════════════════════════════════════
    "设置失败：未找到角色 addons 目录，请先在「角色选择器」新建角色（初始化角色）": {
        "zh": "设置失败：未找到角色 addons 目录，请先在「角色选择器」新建角色（初始化角色）",
        "en": "Setup failed: character addons directory not found, please create a new performer in Performer Selector first"},

    # ═══════════════════════════════════════════════════════════
    # 补漏（2026-08）：界面上看得见的标签/按钮
    # ───────────────────────────────────────────────────────────
    # 这些键原先漏在字典外，T() 会原样返回 key —— 于是"中文键"在英文界面下
    # 显示中文、"英文键"在中文界面下显示英文。凡界面控件（bl_label /
    # bl_label_set / text=）都必须在这里有对应条目。
    # 命名沿用已有词条：Recorder Info → 记录器信息、人物信息 → Performer Info。
    "当前演奏者": {"zh": "当前演奏者", "en": "Current Performer"},
    "添加映射项": {"zh": "添加映射项", "en": "Add Mapping Entry"},
    "导出映射": {"zh": "导出映射", "en": "Export Mapping"},
    "导入映射": {"zh": "导入映射", "en": "Import Mapping"},
    "同步控制器": {"zh": "同步控制器", "en": "Sync Controllers"},
    "清理残留 state": {"zh": "清理残留 state", "en": "Clean Legacy State"},
    "导出人物信息": {"zh": "导出人物信息", "en": "Export Performer Info"},
    "导入人物信息": {"zh": "导入人物信息", "en": "Import Performer Info"},
    "生成弦": {"zh": "生成弦", "en": "Create String"},

    "Set": {"zh": "设置", "en": "Set"},
    "Load": {"zh": "加载", "en": "Load"},
    "Save": {"zh": "保存", "en": "Save"},
    "Load Foot Rest": {"zh": "加载脚部休息位置", "en": "Load Foot Rest"},
    "Execute BeatBloom Animation": {"zh": "执行 BeatBloom 动画", "en": "Execute BeatBloom Animation"},
    "Export Recorder Info": {"zh": "导出记录器信息", "en": "Export Recorder Info"},
    "Import Recorder Info": {"zh": "导入记录器信息", "en": "Import Recorder Info"},
    "Select Animation Config": {"zh": "选择动画配置", "en": "Select Animation Config"},
    "Generate Left Hand Animation": {"zh": "生成左手动画", "en": "Generate Left Hand Animation"},
    "Generate Right Hand Animation": {"zh": "生成右手动画", "en": "Generate Right Hand Animation"},
    "Generate String Animation": {"zh": "生成弦动画", "en": "Generate String Animation"},
    "Generate Controller Root Animation": {
        "zh": "生成控制器根动画", "en": "Generate Controller Root Animation"},
    "Generate All Animations": {"zh": "一键生成全部动画", "en": "Generate All Animations"},
    "capture rest offset": {"zh": "捕获 rest 偏移", "en": "capture rest offset"},

    # ── 补漏：面板小标题 / 属性名 / 说明文字 ──
    "倾斜状态": {"zh": "倾斜状态", "en": "Tilt State"},
    "姿势": {"zh": "姿势", "en": "Pose"},
    "动画报告": {"zh": "动画报告", "en": "Animation Report"},
    "弦振动动画": {"zh": "弦振动动画", "en": "String Vibration Animation"},
    "映射文件路径": {"zh": "映射文件路径", "en": "Mapping File Path"},
    "选中的骨骼名称": {"zh": "选中的骨骼名称", "en": "Selected bone name"},
    "对应的控制器物体名称": {"zh": "对应的控制器物体名称", "en": "Corresponding controller object name"},
    "骨骼与控制器的映射关系列表": {
        "zh": "骨骼与控制器的映射关系列表",
        "en": "List of bone-to-controller mappings"},
    "说明：清理旧版 H_rotation_* / F_rotation_* 与旧 HP 状态记录": {
        "zh": "说明：清理旧版 H_rotation_* / F_rotation_* 与旧 HP 状态记录",
        "en": "Note: cleans up legacy H_rotation_* / F_rotation_* keys and old per-state HP records"},
    "只保留新格式：H_L / H_R / F_L / F_R（HP 只随导出导入记录一次）": {
        "zh": "只保留新格式：H_L / H_R / F_L / F_R（HP 只随导出导入记录一次）",
        "en": "Keeps only the new format: H_L / H_R / F_L / F_R (HP is recorded once on export/import)"},
    "这个操作不会修改当前的新状态结构": {
        "zh": "这个操作不会修改当前的新状态结构",
        "en": "This operation does not modify the current state structure"},

    "Animation Generation": {"zh": "动画生成", "en": "Animation Generation"},
    "Avatar I/O": {"zh": "头像 I/O", "en": "Avatar I/O"},
    "Drum component": {"zh": "鼓组件", "en": "Drum component"},
    "Export": {"zh": "导出", "en": "Export"},
    "Import": {"zh": "导入", "en": "Import"},
    "Instrument": {"zh": "乐器", "en": "Instrument"},
    "Position": {"zh": "位置", "en": "Position"},
    "Select base position": {"zh": "选择基准位置", "en": "Select base position"},
    "Select instrument type": {"zh": "选择乐器类型", "en": "Select instrument type"},
    "Select left hand state": {"zh": "选择左手状态", "en": "Select left hand state"},
    "Select right hand state": {"zh": "选择右手状态", "en": "Select right hand state"},
    "String Amplitude": {"zh": "弦振幅", "en": "String Amplitude"},
    "Use Vibrato Bar": {"zh": "使用颤音摇杆", "en": "Use Vibrato Bar"},
    "MusicDoll": {"zh": "MusicDoll", "en": "MusicDoll"},

    # ═══════════════════════════════════════════════════════════
    # BellowsPulse（手风琴）UI
    # ═══════════════════════════════════════════════════════════
    "BellowsPulse": {"zh": "BellowsPulse", "en": "BellowsPulse"},
    "BellowsPulse 手风琴": {"zh": "BellowsPulse 手风琴", "en": "BellowsPulse Accordion"},

    # ── 面板：基础设置区（可折叠）──
    "basic_setting": {"zh": "basic_setting", "en": "basic_setting"},
    "显示手风琴基础设置": {
        "zh": "显示手风琴基础设置",
        "en": "Show Accordion Basic Settings"},
    "展开/折叠手风琴基础设置（①~⑤）": {
        "zh": "展开/折叠手风琴基础设置（①~⑤）",
        "en": "Expand/collapse accordion basic settings (①~⑤)"},

    # ── 面板：分步标题 ──
    "① 右手键区类型": {"zh": "① 右手键区类型", "en": "① Right Hand Layout"},
    "② 右键区范围": {"zh": "② 右键区范围", "en": "② Right Key Zone Range"},
    "③ 左键区范围": {"zh": "③ 左键区范围", "en": "③ Left Key Zone Range"},
    "④ 键区物体": {"zh": "④ 键区物体", "en": "④ Key Zone Objects"},
    "⑤ 保存": {"zh": "⑤ 保存", "en": "⑤ Save"},

    # ── 右手键区类型 ──
    "右手键区类型": {"zh": "右手键区类型", "en": "Right Hand Layout"},
    "手风琴右手是键盘还是按钮": {
        "zh": "手风琴右手是键盘还是按钮",
        "en": "Whether the right hand uses a keyboard or buttons"},
    "键盘": {"zh": "键盘", "en": "Keyboard"},
    "钢琴式半音键盘": {"zh": "钢琴式半音键盘", "en": "Piano-style chromatic keyboard"},
    "按钮": {"zh": "按钮", "en": "Buttons"},
    "巴扬按钮键区（固定 5 排）": {
        "zh": "巴扬按钮键区（固定 5 排）",
        "en": "Bayan button board (fixed 5 rows)"},

    # ── 右键区字段 ──
    "最低音": {"zh": "最低音", "en": "Lowest Note"},
    "右手键盘最低音的 midi 音高": {
        "zh": "右手键盘最低音的 midi 音高",
        "en": "Midi pitch of the lowest key on the right keyboard"},
    "最高音": {"zh": "最高音", "en": "Highest Note"},
    "右手键盘最高音的 midi 音高": {
        "zh": "右手键盘最高音的 midi 音高",
        "en": "Midi pitch of the highest key on the right keyboard"},
    "第 3 排最低音": {"zh": "第 3 排最低音", "en": "Lowest Note of Row 3"},
    "右手按钮第 3 排（中间排）最低音的 midi 音高": {
        "zh": "右手按钮第 3 排（中间排）最低音的 midi 音高",
        "en": "Midi pitch of the lowest button on row 3 (middle row)"},
    "第 1/3/5 排按钮数": {"zh": "第 1/3/5 排按钮数", "en": "Buttons per Row (1/3/5)"},
    "第 2/4 排比这个数少一颗": {
        "zh": "第 2/4 排比这个数少一颗",
        "en": "Rows 2 and 4 have one button less"},
    "错排量": {"zh": "错排量", "en": "Row Stagger"},
    "相邻两排的横向错开量（钮距；带符号，左右手可能相反）": {
        "zh": "相邻两排的横向错开量（钮距；带符号，左右手可能相反）",
        "en": "Lateral offset per row (in button pitches; signed, left/right may differ)"},

    # ── 左键区字段 ──
    "排数": {"zh": "排数", "en": "Row Count"},
    "左手按钮排数（3~6）": {"zh": "左手按钮排数（3~6）", "en": "Left hand row count (3-6)"},
    "第 2 排最低音": {"zh": "第 2 排最低音", "en": "Lowest Note of Row 2"},
    "左手第 2 排（主低音排）最低那颗按钮的 midi 音高": {
        "zh": "左手第 2 排（主低音排）最低那颗按钮的 midi 音高",
        "en": "Midi pitch of the lowest button on row 2 (main bass row)"},
    "每排按钮数": {"zh": "每排按钮数", "en": "Buttons per Row"},
    "左手每一排的按钮数量": {
        "zh": "左手每一排的按钮数量",
        "en": "Number of buttons on each left hand row"},

    # ── 键区物体 ──
    "左键区网格": {"zh": "左键区网格", "en": "Left Key Zone Mesh"},
    "左键区（低音按钮区）的网格对象": {
        "zh": "左键区（低音按钮区）的网格对象",
        "en": "Mesh object of the left key zone (bass buttons)"},
    "右键区（= 目标乐器）": {
        "zh": "右键区（= 目标乐器）",
        "en": "Right Key Zone (= Instrument)"},
    "（未设置）": {"zh": "（未设置）", "en": "(not set)"},

    # ── 摘要行 ──
    "→ %d 个键，%s": {"zh": "→ %d 个键，%s", "en": "→ %d keys, %s"},
    "→ 每排 %s，共 %d 颗": {
        "zh": "→ 每排 %s，共 %d 颗",
        "en": "→ per row %s, %d buttons in total"},
    "→ 音域 %s（第 1 排最低音到第 3 排最高音）": {
        "zh": "→ 音域 %s（第 1 排最低音到第 3 排最高音）",
        "en": "→ range %s (lowest of row 1 to highest of row 3)"},
    "→ %d 颗按钮；每排：%s": {
        "zh": "→ %d 颗按钮；每排：%s",
        "en": "→ %d buttons; rows: %s"},

    # ── 左手每排功能 ──
    "对位低音": {"zh": "对位低音", "en": "Counter Bass"},
    "主低音": {"zh": "主低音", "en": "Main Bass"},
    "大三和弦": {"zh": "大三和弦", "en": "Major Chord"},
    "小三和弦": {"zh": "小三和弦", "en": "Minor Chord"},
    "属七和弦": {"zh": "属七和弦", "en": "Dominant Seventh"},
    "减七和弦": {"zh": "减七和弦", "en": "Diminished Seventh"},

    # ── 保存乐器属性 ──
    "保存乐器属性到骨骼": {
        "zh": "保存乐器属性到骨骼",
        "en": "Save Instrument Settings to Skeleton"},
    "从骨骼重新读取": {"zh": "从骨骼重新读取", "en": "Reload from Skeleton"},
    "乐器属性已保存到骨骼 %s": {
        "zh": "乐器属性已保存到骨骼 %s",
        "en": "Instrument settings saved to skeleton %s"},
    "已从骨骼重新读取乐器属性": {
        "zh": "已从骨骼重新读取乐器属性",
        "en": "Instrument settings reloaded from skeleton"},
    "状态：骨骼上还没有保存过设置": {
        "zh": "状态：骨骼上还没有保存过设置",
        "en": "Status: no settings saved on this skeleton yet"},
    "状态：有未保存的修改": {
        "zh": "状态：有未保存的修改",
        "en": "Status: unsaved changes"},
    "状态：已保存": {"zh": "状态：已保存", "en": "Status: saved"},

    # ── 校验提示 ──
    "右手键区类型无效：%s": {
        "zh": "右手键区类型无效：%s",
        "en": "Invalid right hand layout: %s"},
    "右键区最低音不能大于最高音": {
        "zh": "右键区最低音不能大于最高音",
        "en": "Lowest note cannot be higher than highest note"},
    "右键区最低音超出 midi 范围（0~127）：%d": {
        "zh": "右键区最低音超出 midi 范围（0~127）：%d",
        "en": "Right lowest note is outside the midi range (0-127): %d"},
    "右键区最高音超出 midi 范围（0~127）：%d": {
        "zh": "右键区最高音超出 midi 范围（0~127）：%d",
        "en": "Right highest note is outside the midi range (0-127): %d"},
    "右键区键数至少为 1": {"zh": "右键区键数至少为 1", "en": "Right key zone needs at least 1 key"},
    "右手第 3 排最低音超出 midi 范围（0~127）：%d": {
        "zh": "右手第 3 排最低音超出 midi 范围（0~127）：%d",
        "en": "Right row 3 lowest note is outside the midi range (0-127): %d"},
    "右手第 1/3/5 排按钮数至少为 2": {
        "zh": "右手第 1/3/5 排按钮数至少为 2",
        "en": "Rows 1/3/5 need at least 2 buttons"},
    "左手排数必须在 3~6 之间：%d": {
        "zh": "左手排数必须在 3~6 之间：%d",
        "en": "Left hand row count must be 3-6: %d"},
    "左手每排按钮数至少为 1": {
        "zh": "左手每排按钮数至少为 1",
        "en": "Left hand needs at least 1 button per row"},
    "左手第 2 排最低音超出 midi 范围（0~127）：%d": {
        "zh": "左手第 2 排最低音超出 midi 范围（0~127）：%d",
        "en": "Left row 2 lowest note is outside the midi range (0-127): %d"},

    # ── 控件与记录器 ──
    "控件与记录器": {"zh": "控件与记录器", "en": "Controllers & Recorders"},
    "设置所有对象": {"zh": "设置所有对象", "en": "Setup All Objects"},
    "控件已就绪，详见控制台": {
        "zh": "控件已就绪，详见控制台",
        "en": "Controllers are ready, see console for details"},
    "记录器按已保存的右手类型创建：键盘 4 + 左 3，或按钮 6 + 左 3 + 一对按下 / 未按下位置": {
        "zh": "记录器按已保存的右手类型创建：键盘 4 + 左 3，或按钮 6 + 左 3 + 一对按下 / 未按下位置",
        "en": "Recorders follow the saved right hand layout: 4 + 3 (keyboard) or 6 + 3 + a pressed / unpressed pair (buttons)",
    },
    "切换右手类型后请重新「设置所有对象」，另一套记录器会被删除": {
        "zh": "切换右手类型后请重新「设置所有对象」，另一套记录器会被删除",
        "en": "After switching the right hand layout, run Setup All Objects again; the other recorder set is deleted"},

    # ── 基准手型（动画用，每只手两套：低位演奏 / 高位休息）──
    "基准手型": {"zh": "基准手型", "en": "Reference Hand"},
    "基准手型（两套：演奏 / 休息）": {
        "zh": "基准手型（两套：演奏 / 休息）",
        "en": "Reference Hand (two sets: playing / resting)"},
    "低位": {"zh": "低位", "en": "Low"},
    "高位": {"zh": "高位", "en": "High"},
    "手指按在按钮上的演奏姿态": {
        "zh": "手指按在按钮上的演奏姿态",
        "en": "Playing pose with the fingers on the buttons"},
    "手指放松的休息姿态": {
        "zh": "手指放松的休息姿态",
        "en": "Resting pose with the fingers relaxed"},
    "要保存或加载哪一端的基准手型": {
        "zh": "要保存或加载哪一端的基准手型",
        "en": "Which end of the reference hand to save or load"},
    "要保存或加载哪只手的基准手型": {
        "zh": "要保存或加载哪只手的基准手型",
        "en": "Which hand's reference hand to save or load"},
    "低位那份管按下的手指，高位那份管闲置与离键的手指": {
        "zh": "低位那份管按下的手指，高位那份管闲置与离键的手指",
        "en": "The low set shapes pressed fingers; the high set shapes idle and lifted fingers"},
    "两端都要采，两次的手腕朝向也要真的不同（只平移整只手的话位置插值看不出效果）": {
        "zh": "两端都要采，两次的手腕朝向也要真的不同（只平移整只手的话位置插值看不出效果）",
        "en": "Capture both ends, and make the wrist orientations really differ (moving the whole hand alone shows no effect in the position blend)"},
    "左手": {"zh": "左手", "en": "Left Hand"},
    "右手": {"zh": "右手", "en": "Right Hand"},
    "保存": {"zh": "保存", "en": "Save"},
    "加载": {"zh": "加载", "en": "Load"},
    "保存基准手型": {"zh": "保存基准手型", "en": "Save Reference Hand"},
    "加载基准手型": {"zh": "加载基准手型", "en": "Load Reference Hand"},
    "已保存": {"zh": "已保存", "en": "Saved"},
    "未保存": {"zh": "未保存", "en": "Not Saved"},
    "基准手型已保存：%s（%s，%d 个控制器）": {
        "zh": "基准手型已保存：%s（%s，%d 个控制器）",
        "en": "Reference hand saved: %s (%s, %d controllers)"},
    "基准手型已加载：%s（%s，%d 个控制器）": {
        "zh": "基准手型已加载：%s（%s，%d 个控制器）",
        "en": "Reference hand loaded: %s (%s, %d controllers)"},
    "没有找到这只手的控制器，请先「设置所有对象」": {
        "zh": "没有找到这只手的控制器，请先「设置所有对象」",
        "en": "No controllers found for this hand; run Setup All Objects first"},
    "骨骼上还没有这只手的该端手型，请先保存": {
        "zh": "骨骼上还没有这只手的该端手型，请先保存",
        "en": "This hand has no saved reference hand for the selected end yet, please save it first"},

    # ── 导入 / 导出（.accordion）──
    "导入 / 导出（.accordion）": {
        "zh": "导入 / 导出（.accordion）",
        "en": "Import / Export (.accordion)"},
    "目标文件：%s": {"zh": "目标文件：%s", "en": "Target file: %s"},
    "骨骼上还没有保存乐器属性，导出前请先保存": {
        "zh": "骨骼上还没有保存乐器属性，导出前请先保存",
        "en": "No instrument settings saved on this skeleton yet; save them before exporting"},
    "导出 .accordion": {"zh": "导出 .accordion", "en": "Export .accordion"},
    "导入 .accordion": {"zh": "导入 .accordion", "en": "Import .accordion"},
    "已导出 .accordion → %s": {
        "zh": "已导出 .accordion → %s",
        "en": "Exported .accordion → %s"},
    "已导入 .accordion ← %s": {
        "zh": "已导入 .accordion ← %s",
        "en": "Imported .accordion ← %s"},
    "骨骼上还没有保存乐器属性，请先在面板里点「保存乐器属性到骨骼」": {
        "zh": "骨骼上还没有保存乐器属性，请先在面板里点「保存乐器属性到骨骼」",
        "en": "No instrument settings saved on this skeleton yet; click Save Instrument Settings to Skeleton first"},
    "文件不存在：%s": {"zh": "文件不存在：%s", "en": "File not found: %s"},
    "%s 不是有效的 JSON 文件": {
        "zh": "%s 不是有效的 JSON 文件",
        "en": "%s is not a valid JSON file"},
    "文件格式不正确：顶层不是 JSON 对象": {
        "zh": "文件格式不正确：顶层不是 JSON 对象",
        "en": "Invalid file: the top level is not a JSON object"},
    "文件格式不正确：缺少 right / left 段": {
        "zh": "文件格式不正确：缺少 right / left 段",
        "en": "Invalid file: missing the right / left sections"},
    "文件里的乐器属性不合法：%s": {
        "zh": "文件里的乐器属性不合法：%s",
        "en": "The instrument settings in the file are invalid: %s"},

    # ── 枢轴姿态（风箱开合）──
    "枢轴姿态（风箱开合）": {
        "zh": "枢轴姿态（风箱开合）",
        "en": "Pivot Poses (Bellows Open / Closed)"},
    "风箱状态": {"zh": "风箱状态", "en": "Bellows State"},
    "打开": {"zh": "打开", "en": "Open"},
    "合拢": {"zh": "合拢", "en": "Closed"},
    "风箱打开时的枢轴姿态": {
        "zh": "风箱打开时的枢轴姿态",
        "en": "Pivot pose with the bellows open"},
    "风箱合拢时的枢轴姿态": {
        "zh": "风箱合拢时的枢轴姿态",
        "en": "Pivot pose with the bellows closed"},
    "要保存或加载哪一格枢轴姿态": {
        "zh": "要保存或加载哪一格枢轴姿态",
        "en": "Which pivot pose to save or load"},
    "保存当前姿态": {"zh": "保存当前姿态", "en": "Save Current Pose"},
    "加载该状态": {"zh": "加载该状态", "en": "Load This State"},
    "保存枢轴姿态": {"zh": "保存枢轴姿态", "en": "Save Pivot Pose"},
    "加载枢轴姿态": {"zh": "加载枢轴姿态", "en": "Load Pivot Pose"},
    "枢轴姿态已保存：%s（%d 个枢轴）": {
        "zh": "枢轴姿态已保存：%s（%d 个枢轴）",
        "en": "Pivot pose saved: %s (%d pivots)"},
    "枢轴姿态已加载：%s（%d 个枢轴）": {
        "zh": "枢轴姿态已加载：%s（%d 个枢轴）",
        "en": "Pivot pose loaded: %s (%d pivots)"},
    "骨骼上还没有这个状态的枢轴姿态，请先保存": {
        "zh": "骨骼上还没有这个状态的枢轴姿态，请先保存",
        "en": "This bellows state has no saved pivot pose yet, please save one first"},
    "没有找到键区枢轴，请先「设置所有对象」": {
        "zh": "没有找到键区枢轴，请先「设置所有对象」",
        "en": "Key-zone pivots not found; run Setup All Objects first"},
    "记录 pivot_left / pivot_right 的位置 + 旋转；accordion_pivot 是静态极向，不采样": {
        "zh": "记录 pivot_left / pivot_right 的位置 + 旋转；accordion_pivot 是静态极向，不采样",
        "en": "Records location + rotation of pivot_left / pivot_right; accordion_pivot is a static pole target and is not sampled"},


    # ── 动画（读 Rust 产物）──
    "动画产物清单": {"zh": "动画产物清单", "en": "Animation Manifest"},
    "Rust 侧写出的 .bellows 产物清单，动画按它写进场景": {
        "zh": "Rust 侧写出的 .bellows 产物清单，动画按它写进场景",
        "en": "The .bellows manifest written by the app; the animation is written into the scene from it"},
    "请先选择 .bellows 动画产物清单": {
        "zh": "请先选择 .bellows 动画产物清单",
        "en": "Choose the .bellows animation manifest first"},
    "动画已写入：手部 %d 个控制器 / 枢轴 %d 个 / 按键 %d 条曲线": {
        "zh": "动画已写入：手部 %d 个控制器 / 枢轴 %d 个 / 按键 %d 条曲线",
        "en": "Animation written: %d hand controllers / %d pivots / %d key curves"},
    "动画（读 Rust 产物）": {"zh": "动画（读 Rust 产物）", "en": "Animation (Reads the App's Output)"},
    "产物清单 (.bellows)": {"zh": "产物清单 (.bellows)", "en": "Manifest (.bellows)"},
    "读清单里的手部 / 枢轴 / 按键形变三份文件；写入前先清掉上一次的关键帧与 shape key 曲线": {
        "zh": "读清单里的手部 / 枢轴 / 按键形变三份文件；写入前先清掉上一次的关键帧与 shape key 曲线",
        "en": "Reads the three files the manifest points at — hands, pivots and key deformation — and clears the previous keyframes and shape-key curves before writing"},
    "控制器与键区网格要已就位（先「设置所有对象」并加载基准手型）": {
        "zh": "控制器与键区网格要已就位（先「设置所有对象」并加载基准手型）",
        "en": "Controllers and both key-zone meshes must be in place first (run Setup All Objects and load the reference hand)"},

    # 动画写入时的校验与报错
    "请先选择 .bellows 产物清单": {"zh": "请先选择 .bellows 产物清单", "en": "Choose a .bellows manifest first"},
    "产物清单格式不正确：顶层不是 JSON 对象": {
        "zh": "产物清单格式不正确：顶层不是 JSON 对象",
        "en": "Invalid manifest: the top level is not a JSON object"},
    "这份清单只做到指法阶段，还没有动画文件；请跑完整的 gen": {
        "zh": "这份清单只做到指法阶段，还没有动画文件；请跑完整的 gen",
        "en": "This manifest only covers the fingering stage and has no animation files yet; run a full generate"},
    "按键形变文件里没有可写入的曲线": {
        "zh": "按键形变文件里没有可写入的曲线",
        "en": "The key deformation file has no curves to write"},
    "手部 / 枢轴动画文件格式不正确：顶层不是数组": {
        "zh": "手部 / 枢轴动画文件格式不正确：顶层不是数组",
        "en": "Invalid hand / pivot animation file: the top level is not an array"},
    "按键形变文件格式不正确：顶层不是数组": {
        "zh": "按键形变文件格式不正确：顶层不是数组",
        "en": "Invalid key deformation file: the top level is not an array"},
    "手部动画里的控制器在场景里一个都找不到：请检查当前角色是否选对、以及有没有跑过「设置所有对象」": {
        "zh": "手部动画里的控制器在场景里一个都找不到：请检查当前角色是否选对、以及有没有跑过「设置所有对象」",
        "en": "None of the controllers named in the hand animation exist in the scene: check that the right performer is selected and that Setup All Objects has been run"},
    "产物清单不存在：%s": {"zh": "产物清单不存在：%s", "en": "Manifest not found: %s"},
    "这不是 BellowsPulse 的产物清单（format = %s）": {
        "zh": "这不是 BellowsPulse 的产物清单（format = %s）",
        "en": "This is not a BellowsPulse manifest (format = %s)"},
    "产物清单里缺少：%s": {"zh": "产物清单里缺少：%s", "en": "Missing from the manifest: %s"},
    "场景里找不到控制器 %s：请先点「设置所有对象」": {
        "zh": "场景里找不到控制器 %s：请先点「设置所有对象」",
        "en": "Controller %s not found in the scene; click Setup All Objects first"},
    "清单里的产物找不到：%s（清单里只记文件名，已在清单旁边与附近子目录里找过；请确认产物没有被挪走）": {
        "zh": "清单里的产物找不到：%s（清单里只记文件名，已在清单旁边与附近子目录里找过；请确认产物没有被挪走）",
        "en": "Output listed in the manifest not found: %s (the manifest stores file names only; it was looked for next to the manifest and in nearby subfolders — check that the output has not been moved)"},
    "%s 找不到对应的键区网格：请在面板④里设置左键区网格，并确认右键区（目标乐器）已经指定": {
        "zh": "%s 找不到对应的键区网格：请在面板④里设置左键区网格，并确认右键区（目标乐器）已经指定",
        "en": "%s has no matching key-zone mesh: set the Left Key Zone Mesh under ④ and make sure the right key zone (= instrument) is assigned"},
    "键区网格 %s 上没有任何与按键形变对得上的 shape key（排号或网格选错了）": {
        "zh": "键区网格 %s 上没有任何与按键形变对得上的 shape key（排号或网格选错了）",
        "en": "Key-zone mesh %s has no shape key matching the key deformation (wrong row number or wrong mesh)"},
    "键区网格 %s 上没有 shape key，无法写按键形变": {
        "zh": "键区网格 %s 上没有 shape key，无法写按键形变",
        "en": "Key-zone mesh %s has no shape keys, so the key deformation cannot be written"},
    "%s 文件不是有效的 JSON：%s": {"zh": "%s 文件不是有效的 JSON：%s", "en": "%s is not valid JSON: %s"},
    "选中的不是 .bellows 产物清单：%s": {
        "zh": "选中的不是 .bellows 产物清单：%s",
        "en": "The selected file is not a .bellows manifest: %s"},
    "生成动画失败: %s": {"zh": "生成动画失败: %s", "en": "Generating the animation failed: %s"},

    # ── 复制 / 重命名 ──
    "复制完成，但重建驱动与约束失败: %s": {
        "zh": "复制完成，但重建驱动与约束失败: %s",
        "en": "Duplicated, but rebuilding drivers and constraints failed: %s"},
    "重命名失败: %s": {"zh": "重命名失败: %s", "en": "Rename failed: %s"},

    # ═══════════════════════════════════════════════════════════
    # 跨模块共用的提示与短标签（多个乐器模块都会用到，只写一份）
    # ═══════════════════════════════════════════════════════════
    "Low": {"zh": "低", "en": "Low"},
    "High": {"zh": "高", "en": "High"},
    "Middle": {"zh": "中", "en": "Middle"},
    "已导出 → %s": {"zh": "已导出 → %s", "en": "Exported → %s"},
    "已导入 ← %s": {"zh": "已导入 ← %s", "en": "Imported ← %s"},
    "导入失败：%s": {"zh": "导入失败：%s", "en": "Import failed: %s"},
    "请先在「角色操作」面板设置人物信息路径": {
        "zh": "请先在「角色操作」面板设置人物信息路径",
        "en": "Set the performer info path in the Performer panel first"},
    "请先在「角色操作」设置人物信息路径": {
        "zh": "请先在「角色操作」设置人物信息路径",
        "en": "Set the performer info path in the Performer panel first"},
}
