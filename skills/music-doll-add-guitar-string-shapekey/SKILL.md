---
name: music-doll-add-guitar-string-shapekey
description: 给 FretDance 吉他（任意弦数）的弦网格添加可叠加的推弦/拉弦 bend shape key，包含界面操作、批量脚本入口、方向选择、几何验收与常见坑。当用户说「给吉他加推拉弦形态键」「给这个电吉他手补 bend shape key」「把现有电吉他的弦都加上 bend」「新建的吉他弦也要推拉键」或让子代理推广到其他弦乐器时使用。English triggers — add bend shape keys to MusicDoll guitars, push/pull string shape keys, any string count.
---

# 给吉他弦添加推拉弦（bend）shape key

## 这技能解决什么

FretDance 的弦网格除了已有的按品振动键 `s{弦号}fret{品号}up/down`，还要有
独立的推拉弦键 `s{弦号}fret{品号}bend`。推拉键与振动键都是相对 `Basis` 的
独立形态键，可以同时取非零值并叠加。

**方向必须由用户显式选择**：勾选「推弦」是向低音弦一侧推；不勾选是向高音弦
一侧拉。不要根据弦号、弦总数的一半或「高音三根 / 低音三根」来推断方向——
乐器可能有任意弦数。代码里的入口也不按弦号推断。

## 开始前先确认

1. **处理哪些 .blend**：用户说“所有现在的电吉他手”时，按实际使用的源文件
   逐个处理。目录是 `E:\BaiduNetdiskDownload\3D Asset\演奏者\电吉它`（注意
   目录名是「电吉它」）。跳过 `.blend1`、`.bak_*`、纯舞台/预览文件；同一
   角色有多个副本时先判断哪个是当前使用的源文件，别批量误改备份。
2. **每把吉他每根弦的方向**：任务里没说就先用普通文字向用户问清楚，不要
   猜，也不要写死六弦的旧规则。用户可以给一把吉他一个总方向，也可以逐弦给
   「第 0 弦推、第 1 弦拉……」。
3. **文件没有被 Blender GUI 以未保存状态占着**：GUI 打开着文件时不要在外面
   直接覆盖磁盘版本，否则用户保存窗口会盖掉更新。让用户关闭文件，或改完
   后明确让用户重新打开；不要在用户不知情时丢弃未保存标注。
4. 先在 `temp` 里留一份原件副本。不要直接改 `.blend1` 或任何 `bak`。

## 当前工具和界面（源文件是准绳）

主要代码在 `H:\music_doll_blender\src\fret_dance\tools\strings.py`：

- `add_bend_shape_keys_for_object(target_object, suffix="", string_indices=None,
  reference_length_ratio=..., bend_is_push=True)`：生成/更新指定网格的推拉键。
- `bend_reach_factor(fret)`：各品可达幅度。
- `make_string_shape_keys(..., bend_is_push=True)` 和
  `create_string_with_shape_keys(..., bend_is_push=True)`：新建弦时自动附带推拉键。

工具界面在 `src\fret_dance\tools\__init__.py`，场景属性在
`src\fret_dance\ui.py`：

- FretDance 工具列表里的「补充推拉弦 shape key」有复选框
  **「推弦（勾选为推，不勾选为拉）」**。
- 同一个复选框也显示在「生成弦（shape key）」工具里；新建弦自动生成的推拉
  键会使用它。
- 复选框对应场景属性 `scene.fret_dance_bend_is_push`（默认 `True`）。
- **一次界面点击会处理活动网格里的全部弦**，统一按该复选框的方向重生成，
  并把所有 bend 键的 value 清零。若同一把吉他需要混合推/拉，不要用一次
  界面点击覆盖全部弦；用下面的 Python 入口逐弦调用。

若修改了 `src/`，按项目规则运行：

```powershell
& 'C:\Users\BigHippo78\AppData\Local\Programs\Python\Python311\python.exe' 'H:\music_doll_blender\scripts\make_zip.py'
```

它会把源码同步到 Blender 5.0 addons、重建 zip 并检查 i18n。之后 Blender 里
要重新启用插件或重启才会读到新界面。

## 先盘点，不要盲写

随技能带的只读盘点脚本：

```powershell
& 'D:\Program Files\Blender Foundation\Blender 5.0\blender.exe' -b '<吉他文件.blend>' `
  --python 'H:\music_doll_blender\skills\music-doll-add-guitar-string-shapekey\scripts\audit_guitar_shapekeys.py' `
  -- --json 'H:\music_doll_blender\temp\guitar_audit.json'
```

它只读、不保存，输出每个带 `s{弦号}fret{品号}up/down` 的网格：
`object_name`、顶点数、shape key 数、每根弦的振动键是否 0–20 品齐全、已有
bend 键数量和 value。关键字段：

- `ready_for_bend`：0–20 品的 up/down 振动键齐全；
- `has_full_bend_set`：每根已发现弦是否已经有 21 个 bend 键；
- `strings[].string_index`：实际弦号列表，任意数量、任意编号，不要假设 0–5。

很多 `*.blend` 只是模型或舞台（可能没有弦振动键，也没有 FretDance 控制器）。
`objects` 为空时先查明它是未初始化的工具文件还是舞台/备份，不要硬套推拉键。
本技能只负责给**已有 FretDance 弦振动 shape key 的网格**补推拉键；从零创建
弦、初始化乐器或生成动画不在范围内。

## 几何约定（改代码前必须知道）

1. **键名**：每根弦 `s{弦号}fret{0..20}bend`，0 品和 1 品为恒等（全零位移），
   所以 2 品以上才有实际形变。原有 `s...up/down` 和摇把键不改名、不重算。
2. **顶点/环的来源**：从已有振动键反查每根弦的顶点。原有振动键的移动集合
   是 `琴桥 → 该品`；各品集合的并集（0 品键移动整根弦）包含整根弦。
   顶点不是按环连续排的，不要 `reshape(80, 8)`；用顶点沿弦向投影后聚类成
   环。目标 Mavuika 是 6 根弦 × 80 个环（每环 8 顶点）= 3840 个弦顶点；
   新建弦可能是 81 个环（80 次 loopcut），**环数、顶点数、弦数都别写死**。
3. **方向**：现有振动生成器里 `up` 朝低音弦一侧，`down` 朝高音弦一侧。
   推 = `up` 方向；拉 = `down` 方向。`bend_is_push` 只决定取哪个方向，
   不再看弦号。
4. **12 品参考距离**：在第 12 品，沿实际推/拉方向找**该方向上最近的一根弦**，
   取两弦第 12 品环的截面中心距在本弦方向上的投影。实现用所有已发现弦的
   环中心做几何比较，不按弦号 ±1 假设“相邻”。没有找到（例如最边上的弦
   朝外推/拉，或网格里只有一根弦）就按 `弦长 × 0.015` 回退。
   量测必须取第 12 品的**边界环**，不能把从琴桥到 12 品所有环的平均中心
   当测点（那样弦距会偏大）。
5. **每品峰值**：`f0、f1 = 0`；`2..12` 品线性升到 `1`；`13..20` 品按
   `(24 - f) / 12` 继续线性降到 24 品外推为 0（20 品为 1/3）。这是当前
   设计假设，实测修改它要显式告知用户。参考定义在 `bend_reach_factor()`。
6. **两侧同时变形**：推拉时整根弦都参与。以该品品丝环为最大位移点，
   向琴桥一侧和向琴头一侧都按环位置线性衰减到 0；琴桥端环和琴头端环保持
   `Basis` 坐标不变。**不要重犯只移动「琴桥到品丝」那段、把品丝到琴头留
   在原位的错误**——那看起来像只有弦的一半弯了。原有振动键只移动
   琴桥→该品是另一回事，不要拿振动键的移动集合当 bend 的完整移动集合。
   当前实现用 `ring_positions` 三角剖面：`pos <= peak` 时 `pos / peak`，
   否则 `(1 - pos) / (1 - peak)`。
7. **独立与叠加**：新键 `from_mix=False`、`use_relative=True`，relative key
   仍是 `Basis`。它们与原有振动键可同时取非零值，结果等于
   `Basis + Σ(各自权重 × 各自 delta)`。不要给新键设置 relative key 为某个
   振动键，也不要把原有振动键清除或合并。
8. **重入**：同名 bend 键已存在时更新坐标，不重复添加；`bend_block.value`
   当前会被置 0。重复运行结果应相同。不要动原有 action 的 fcurve（现有振动
   action 只驱动振动键）；bend 键要驱动时是后续单独的任务。

## 给一把吉他生成（headless 示例）

```python
import bpy
import sys
sys.path.append(r"C:\Users\BigHippo78\AppData\Roaming\Blender Foundation\Blender\5.0\scripts\addons")
from music_doll_blender.fret_dance.tools import strings as fret_strings
from music_doll_blender.common import ui_utils

scene = bpy.context.scene
suffix = ui_utils.get_active_suffix(scene)   # 如 "mavuika"；空则先查真实后缀
obj = bpy.data.objects["Hippo_Guitar_mavuika"]   # 换成盘点结果里的 object_name

# 六根弦全推（或全拉）时可以一次调用：
summary = fret_strings.add_bend_shape_keys_for_object(
    obj, suffix=suffix, bend_is_push=True)
print(summary)

# 混合方向：逐弦调用，string_indices 只控制生成哪些弦，
# 参考距离仍会使用网格里所有弦的几何记录。
directions = {0: True, 1: True, 2: True, 3: False, 4: False, 5: False}
for string_index, bend_is_push in directions.items():
    summary = fret_strings.add_bend_shape_keys_for_object(
        obj, suffix=suffix, string_indices=[string_index],
        bend_is_push=bend_is_push)
    print(string_index, bend_is_push, summary)
```

上面的 `directions` 只是演示语法；具体数值必须来自用户，不是六弦通用规则。
`summary` 含 `strings / bend_keys / added / updated / reference_distances /
bend_is_push`。函数只改当前内存里的数据，**不会保存**；验收后显式
`bpy.ops.wm.save_as_mainfile(filepath=..., check_existing=False)` 或另存路径。
不要把 `bend_is_push` 的默认值当成用户选择——在脚本里显式传入。

## 处理一把吉他的推荐顺序

1. 复制原件到 `temp` 备份，算 SHA256 记下来。
2. 用上面的盘点脚本看网格、弦号、振动键是否齐、是否已有 bend 键。
3. 记录原始数据做对比：原有 255（或随角色不同的数字）个非 bend shape key 的
   坐标哈希、shape_keys action 的 fcurve 指纹/数量、当前帧、动画文件属性。
4. 按用户给的方向，显式逐弦或统一调用 `add_bend_shape_keys_for_object()`。
5. 保存并重新打开最终文件验证，而不是只信刚操作完的内存状态。

## 验收至少覆盖这些

- 每个待处理弦有 21 个 `s{i}fret{f}bend`，总数 = 原形态键数 + 21 × 弦数；
  原有全部形态键的坐标逐字节/哈希一致；`shape_keys.action` 的 fcurve 及
  关键帧指纹一致（Mavuika 的示例是 132 条）。
- 0、1 品 bend 等于 `Basis`；2–20 品的峰值等于
  `reference_peak[string] × bend_reach_factor(fret)`（容差 1e-5 量级），
  位移方向与该弦 `up`（推）或 `down`（拉）一致；逐弦检查用户选择的方向。
- 所有 2–20 品键：除琴桥端环和琴头端环外，**两侧所有环**都有位移；两端环
  坐标严格不变；品丝环是峰值，三角剖面误差在 1e-5 内。Mavuika 参考数据：
  第 12 品峰值环是环 39（从琴桥数，0 起始），两侧 1–39 与 39–78 环都在动，
  环 0 和环 79 为 0。
- 参考距离：检查 12 品邻弦**边界环中心距沿所选方向的投影**，例如 Mavuika
  逐弦混合方向时约 0.694–0.748（场景单位；unit scale 0.01 m 时即厘米）。
  不要用全部活动顶点质心距离或所有环平均来充当这个数。
- 至少抽几根弦把 bend 设为 0.7、对应振动键设为 0.6，同时启用后与
  `Basis + 0.7*bend_delta + 0.6*vibration_delta` 比，最大误差应在 2e-5 内
  （Mavuika 实测约 1e-6 的 float32 误差）。
- 重复调用是幂等的：新增 0、更新 126（或对应弦数），键名无重复，已有
  action 不被改。
- 另测：只传 `string_indices=[0]` 时只新增该弦 21 个键，参考距离仍取同向
  几何邻居；只有一根独立弦或没有同向邻弦时才回退 `弦长 × 0.015`。
- 有 GUI 时验收对话框后让用户自己目检；agent 只报告数值断言，不写
  “已目检通过”。

## 常见坑

- **按 index 推断推/拉**：以前为六弦写的 `index < 3`、`len(strings)//2`、
  “低音三根向高音拉”全部不能作为通用逻辑。任意弦数都要由用户选择。
- **只动一侧**：最初版本只改了琴桥→品丝的振动移动集合，漏了品丝→琴头的
  那一半；已被用户指出并修正。bend 顶点要取整根弦的全部环。
- **量距点错**：最初用 f12 活动顶点集合的平均中心，得到约 0.77–0.81 的
  偏大值；正确应取 f12 边界环中心，Mavuika 约为 0.694–0.748。
- **弦长单位/归一化**：投影后原始跨度才是 `string_length`，别把归一化后的
  `0..1` 值当长度；参考回退是 `string_length × BEND_REFERENCE_LENGTH_RATIO`。
- **`string_indices` 的局部报错**：调用前保留所有弦的几何记录用于找同向
  邻弦；只生成部分弦时不要误把未请求的弦也写键。返回值里的 `strings` 是
  本次处理的弦数，不是网格里发现的总弦数。
- **移动/保存冲突**：用户开着同一文件时，外部 headless 保存后用户再保存
  会覆盖；必须让用户关掉或重开。保存 `.blend` 可能生成 `.blend1`，别把
  它当新版本继续处理。
- **无头操作的 loopcut 崩溃**：`create_string_with_shape_keys()` 里的
  `loopcut_slide` 是交互式算子，`blender -b` 下可能崩，不要归因于新逻辑。
  要测自动附加路径可像本仓库 temp 测试那样用合成 648 顶点、81 环的弦直接
  调 `make_string_shape_keys(..., bend_is_push=...)`；实测生成 42 个振动键
  +21 个 bend 键，来回切换推/拉方向余弦为 1.0。
- **不同文件可能没有振动键**：比如某些素材文件只有网格或属于舞台，盘点返回
  `objects: []`。这是「不适用/尚未初始化」，不是可以跳过验收直接硬加键的
  信号。

## 参考文件

- 生成器与几何：`src/fret_dance/tools/strings.py`
- 工具界面：`src/fret_dance/tools/__init__.py`
- 复选框属性：`src/fret_dance/ui.py` 的 `fret_dance_bend_is_push`
- 词条：`src/common/i18n.py` 的 FretDance 工具模块区
- 只读盘点：`scripts/audit_guitar_shapekeys.py`（本技能目录内）
- 历史验收脚本（六弦 Mavuika，仅保留脚本写法参考，备份在本技能 `backup/bend_shapekey/acceptance_check.py`）：
  展示了 92 项检查的写法，但其方向期望写死为旧的「0–2 弦推、3–5 弦拉」，
  **不能直接当通用验收脚本用**；请按本次用户给的方向映射改期望，或参考
  `backup/bend_shapekey/test_checkbox_direction.py` 的复选框方向断言。
  两个脚本原本读取的 Blender 测试文件不随技能保存，脚本里的相对路径只是历史示例。
