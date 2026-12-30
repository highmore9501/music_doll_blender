---
name: fretdance-left-hand-poses
description: 在 Blender 里补全或修正 FretDance 吉他的左手手型（P1–P4 的 Normal / Outer / Inner / Barre 以及保留的 P0 手型）：正确加载参考（避开 Action 在帧更新时覆盖控制器）、先摆手掌再摆手指、用大关节线与手指控件线对齐来转手掌、按前臂与手掌对齐求解 HP_L 极向量、逐组用 FretDance Set 保存并用 Load 复验。当用户说「补全左手手型」「摆 FretDance 手型」「调手指 / 手掌 / HP_L」「参考手型加载出来还是同一个姿势」时使用。English triggers — complete FretDance left-hand poses, place the palm before the fingers, align the MCP line with the finger controllers, tune HP_L, FretDance Load State hands keep snapping back to one pose.
---

# FretDance 左手手型：先摆手掌，再摆手指

2026-12-31 在 Jeht 上补完 10 个左手手型后总结。用户验收通过的是这一版：
**先根据四指落点确定手掌的位置和朝向，再把手指控件摆到落点；Normal / Outer / Inner 用大关节线与手指控件线约束手掌旋转，Barre 保留 P0 的特殊手型；HP_L 逐手型求解，让前臂尽量朝手掌方向。**

这份技能的重点是顺序和判据，不是一组固定坐标。换角色时，手掌大小、手指长度、控制器名都不一样，必须从目标骨架重新量。

## 0. 先把边界说清楚

这套流程只用于 **FretDance 吉他**的左手手型工作，不适用于随手掰手指、改蒙皮或通用抓握姿势。

Jeht 当时有效的左手组合共 13 个：

| 基准位 | 手型 |
| --- | --- |
| P0 | Normal、Outer、Barre（用户已摆好，**不动**） |
| P1 | Normal、Inner、Barre |
| P2 | Normal、Outer、Barre |
| P3 | Normal、Inner、Barre |
| P4 | Normal |

其中 P4 的存储数据里还有旧的 `BARRE`、`INNER`、`OUTER` 条目，但它们在界面有效集合之外。**这些无效条目要原样留着，不要顺手删除。** 最终 JSON 有 16 条左手臂记录，有效手型仍是 13 个。

用户明确划出的修改范围只有：

- `H_L` 的位置和旋转；
- `HP_L` 的位置（极向量控制）；
- 左手手指控件 `T_L`、`I_L`、`M_L`、`R_L`、`P_L` 的位置/旋转；
- 场景当前选择状态（完成后恢复）。

**不要改人物骨骼、约束、右手、P0 已有手型、P4 的旧无效条目，也不要顺手改 `instruments`、`use_vibrato_bar` 等兄弟字段。** 这些边界要先写进脚本的比对基线里。

## 1. 术语和对象

- **手型状态**：`Normal`（正常）、`Outer`（外侧）、`Inner`（内侧）、`Barre`（横按）。场景属性值用首字母大写的 `Normal` 等；JSON 键常用大写 `NORMAL` 等。两套写法要显式转换。
- **基准位**：P0–P4，沿左手在指板上的位置从上到下排列。每个基准位分别存自己的手型。
- **大关节线（MCP 线）**：食指到小指的第一节指骨根部（掌指关节）连成的线。不是指尖线，也不受手指弯曲影响。
- **手指控件线**：`I_L` 到 `P_L` 的连线。实测时在 `H_L` 的局部坐标系里比较它和大关节线。
- **HP_L**：控制肘部极向的控制器。它决定弯肘时手肘朝哪边，不改变手腕目标和手臂长度。
- **P0 模板**：同一手型在 P0 的用户手型。做 P1–P4 时沿用的手掌-指尖关系、拇指局部位移都来自它。Inner 没有 P0 条目时，用 **P0 Normal** 做模板，不要拿 P0 Barre 顶替。
- **四个手指控件**：`I_L`、`M_L`、`R_L`、`P_L` 负责食指、中指、无名指、小指；`H_L` 是它们的父级。`T_L` 是拇指，不参与四指落点质心。

## 2. 开工前

1. **确认 Blender 版本是 5.0**（Jeht 的实测与最终验证都在 5.0）。4.5 只用于早期探索，不能作为最终验收环境。
2. 在副本上工作，保留原始正式文件和至少一份修改前备份；最终保存前不要覆盖用户还没验收的版本。
3. 读出并留存：
   - 骨架对象自定义属性 `armature["fret_dance_controller_data"]` 的 JSON；
   - 当前 `fret_dance_base_positions`、`fret_dance_left_hand_states`、`fret_dance_right_hand_states`；
   - 活动角色、目标骨架 `scene.md_target_skeleton`、目标乐器、活动角色后缀；
   - JSON 顶层其它字段以及 P0、右手和所有无效旧条目的完整基准。
4. 找到可用的旧参考数据（例如 `fretDance_rust/asset/controller_infos/Jeht.json`）。骨架重绑后，旧局部姿势不能直接用；旧参考里**世界空间的弦/品接触点**仍可能有参考价值。不要把参考当绝对值抄到另一只手上。
5. 先跑一次测量，记录 P0 和右手当前值。之后每次保存都和这份基线比对。

### 测量脚本

本技能带一个可在 Blender 里运行的诊断脚本：

```powershell
& 'D:\Program Files\Blender Foundation\Blender 5.0\blender.exe' -b <文件.blend> `
  --python skills\fretdance-left-hand-poses\scripts\measure_left_hand.py -- `
  --armature Jeht_Jeht --suffix Jeht
```

脚本默认测 13 个有效组合。它通过 FretDance Load State 真正加载每个姿势，再在帧更新后测量：
大关节线与控件线夹角、前臂与手掌夹角、当前肘位与几何最优肘位的偏差。
换角色时控制器名或骨骼名不同，按脚本 `--help` 传入覆盖参数；**不要直接相信它给默认骨骼名套另一套骨架的结果**。

## 3. 先让参考可信，再谈像不像

### 3.1 旧截图和旧记录可能是错的

参考工程里的控制器可能挂有动画。**Load State 写进去的值是真的，但帧更新或渲染时，Action 会把它改回动画帧的姿势。** 表现是：面板参数改了、加载后立刻读控制器值也对，渲染出来却始终是同一只手。用户曾因此指出“手型没加载对”，之前据此做的所有比较图都作废。

记住两条不同的验证：

- 加载后立刻读：只能证明 Load 写进去了。
- 帧更新 / 渲染后再读：才证明这个姿势留下来并被算进了手臂、蒙皮和画面。

### 3.2 正确的 Load State 用法

在 Blender 里：

```python
scene = bpy.context.scene
scene.fret_dance_base_positions = "P1"       # P0–P4，具体有效项读文件确认
scene.fret_dance_left_hand_states = "Inner"  # Normal / Outer / Inner / Barre
scene.fret_dance_right_hand_states = "low"   # 参考单手型时固定一个已有右手状态
result = bpy.ops.music_doll.fret_dance_load_state()
```

要求 `result == {"FINISHED"}`。Load State 读的是这些 **scene 属性**和活动角色/目标骨架/乐器设置，不是算子自己的参数；只设算子参数没用。

随后：

1. 立刻比较七个左手控制器和存储值；
2. `bpy.context.view_layer.update()`；
3. `scene.frame_set(scene.frame_current)`，再 `view_layer.update()`；
4. 再比较一次，渲染一张测试图；
5. 只有第 3–4 步后仍等于存储值，参考或成品才算可信。

### 3.3 遇到动画覆盖时

只在**临时打开、绝不保存**的参考会话里做：

- 找到左手七个控制器的 `animation_data`，记录其 `action`、NLA 轨道和 drivers；
- 将 `animation_data.action = None`，并把 NLA 轨道 mute；
- **保留 drivers**，除非确认它驱动的是控制器变换本身。这次绫华参考工程里的 driver 只控制辅助网格的显隐，删掉会破坏参考界面；
- 重新设场景属性 → Load → `frame_set` → 验证数值 → 渲染；
- 不要关闭或删除参考工程的动画资源本身，不要保存修改。

如果驱动器自己会写 `location/quaternion`，那它也是动画来源，要单独处理并记录。不要为了“能看到手型”而把参考工程改成看不出原样的版本。

如果问题发生在要交付的文件里，不能照搬临时禁用动画的做法。先确认是哪条动画覆盖、是否在用户允许范围；在最终文件中 Load 后做帧更新仍能保持存储值，才算存对。Jeht 的输出文件在每帧都保持 Load 值，所以未改它的 Action。

### 3.4 怎样用参考

- 先用正常、外侧、内侧、横按四个状态各加载一个基准位，确认**它们真的不同**。看不清手型时不要继续量。
- 参考给的是相对关系：手掌朝向、四指落点相对手掌的偏移、肘部弯向。不同角色手长不同，不能直接把绝对坐标或旋转角搬过去。
- 重点看整只手：手腕、手背、手掌厚度和手指根部的朝向。只看指尖是否碰弦，正是第一版做错的地方。

## 4. 手型：先手掌，后手指

### 4.1 第一版错在哪

第一版保留了目标落点，手掌位置按 P0 的掌心到指尖距离从指尖反推，手掌旋转照旧用 P0 的朝向，然后把手指控件摆到落点。结果是指尖到了，手掌朝向还停在 P0，手指只是在“够”。

原因很直接：**手指控件是 `H_L` 的子级，手指相对手掌的局部位置才决定手型。** 手掌自己的位置和朝向变了，而四指局部摆法基本沿用同一手型模板时，手才像在按弦。只把世界空间里的指尖推到目标上，无法保证手掌、手背和手指根部对。

### 4.2 操作顺序

以下所有“世界”量都可以换到 `controller_root_offset_<后缀>` 的父空间里算，但要保持一套坐标。下面的公式直接用世界空间。

**准备：**

1. 对每个要做的基准位和手型，准备四个指纹目标点：旧可信参考中的世界坐标，或用户指定的弦/品接触位置。四指是 `I_L`、`M_L`、`R_L`、`P_L`；拇指目标没有可靠落点时，不硬算，沿用模板。
2. 选模板：Normal / Outer / Inner 用同状态 P0；Barre 用 P0 Barre。Inner 没有 P0 条目时用 P0 Normal。**记下模板的手掌世界位置 `palm_template`、世界旋转 `R_template`、四个指尖的模板世界位置及其质心 `centroid_template`。**
3. 从目标骨架量出**大关节线在手掌局部坐标系里的方向**：把食指掌指关节和小指掌指关节的世界位置转进 `H_L` 局部，相减得 `knuckle_local`。它随 `H_L` 刚性转动，不应受手指弯曲影响。

**第一步，定手掌朝向。**

- 对 Normal / Outer / Inner，令 `R_start = R_template`。目标手指控件线方向 `line_target = pinky_target_world - index_target_world`（顺序要和 `knuckle_local` 一致）。
- 求把 `R_start @ knuckle_local` 转到 `line_target` 的最短弧旋转 `align`，令 `R_new = align @ R_start`。
- 在代码里就是 `rotation_difference` 或四元数最短弧；不要用欧拉角硬拼。Barre 不做这一步，`R_new = R_start`，保留 P0 横按的张开形态。

这一步的几何意义是：让 **大关节连线**和 **I_L–P_L 控件线**平行。它替代了“沿用 P0 朝向”这个错误假设。Normal / Outer / Inner 的模板手型局部关系不变；变的是手掌整体朝向。

**第二步，定手掌位置。**

- 模板里手掌到四指落点质心的偏移，表示为手掌自己的局部向量：

  ```text
  palm_offset_local = R_template.inverted() @ (palm_template - centroid_template)
  ```

- 把同一只手掌转到新朝向后，它应停在：

  ```text
  palm_new_world = centroid_target_world + R_new @ palm_offset_local
  ```

  这里 `centroid_target_world` 是四个目标点的质心。

这一步把**手掌绕四指落点组转动**，不是绕掌根或手腕原地转。若绕掌根转，指尖会离开目标；若固定掌心平移，手指相对手掌的局部布局会歪。两种都会让手“不像同一只手”。

**第三步，摆手指。**

对四指控件，保留它们的旧参考世界目标位置 `finger_target_world`（这是落点，不应为了迁就手掌而挪）。把它们换成 `H_L` 的新局部坐标：

```text
finger_local = R_new_local.inverted() @ (finger_target_root - palm_new_root)
```

在 Blender 里就是 `H_L` 局部矩阵的逆变换，或先算 `H_L` 的局部旋转和位置再反解。控件旋转若参考中没有特殊要求，保持单位四元数。实际操作前先把 `rotation_mode` 设成 `'QUATERNION'`。

拇指 `T_L` 没有四指那种可靠落点。用同状态 P0 的拇指局部位置（Inner 用 P0 Normal）。这样拇指随新手掌一起转，保持模板的握法；它的指尖残差会继承 P0，不应要求它和四指一样小。

最后把 `H_L`、五个手指控件的世界量换回场景实际使用的父空间；通常就是 `controller_root_offset_<后缀>` 局部空间。设置完必须更新依赖图和 IK。

### 4.3 判据和预期

- Normal / Outer / Inner 的大关节线与控件线夹角，目标是接近平行。Jeht 新做的 7 个非横按手型最后是 **0.05°–0.06°**；第一版是 **约 15.8°–49.3°**（P0 自己未改，其中 P0 Outer 为 13.32°）。
- Barre 本来是大关节扇开的手型，不套这个平行条件。Jeht 新做的 3 个横按保留为 **16.11°–34.06°**，P0 Barre 21.21°；P0 的 Normal / Outer 也有 19.16° / 13.32°，**P0 是用户已验收的原样，不能为了追 0° 去改它**。
- 不要只拿一个角度当全部真理。它帮你把“手掌朝向”定量化；PIP 线、手指曲线、虎口、拇指和整体观感仍要一起看。数字接近不代表用户一定点头，最终以用户看真实加载结果的判断为准。
- 检查手指局部坐标有没有被扭曲。新做的姿势应该和模板接近，而不是靠大幅拉伸手指局部位置去补手掌的问题。

## 5. HP_L：让前臂朝手掌方向

用户给的规律：**HP_L 控制手臂弯曲方向，目标是手掌和前臂骨骼尽量对齐。** 不要沿用 P0 的世界极向，它能对上 P0，不一定对得上换过手掌朝向的手型。

### 5.1 几何解法

在手掌和四指摆好、手腕目标确定以后：

```text
shoulder = MCH_腕.L 的 head
elbow    = MCH_ひじ.L 的 head
wrist    = MCH_ひじ.L 的 tail
```

设 `axis = normalize(wrist - shoulder)`、`distance = |wrist - shoulder|`、`upper_length = |elbow - shoulder|`、`forearm_length = |wrist - elbow|`。

肘关节必须落在以肩-腕为轴的一个圆上：

```text
center_distance = (upper_length² - forearm_length² + distance²) / (2 * distance)
circle_center = shoulder + axis * center_distance
circle_radius = sqrt(max(0, upper_length² - center_distance²))
```

手掌骨方向 `hand = 手首.L` 从 head 到 tail。把它投影到垂直于手臂轴线的平面上：

```text
hand_perpendicular = hand - axis * dot(hand, axis)
```

如果它退化（几乎和手臂轴平行），这个手型没有唯一最优方向，不要静默随便选；按模板/约束处理并报告。

使前臂在圆周上尽量朝手掌方向的肘位方向是：

```text
optimal_direction = -normalize(hand_perpendicular)
optimal_elbow = circle_center + optimal_direction * circle_radius
```

`-` 号是因为我们希望从肘指向腕的前臂方向尽量朝 `hand_perpendicular`，而 `optimal_elbow` 是肘相对圆心的方向；两者在垂直平面内相反。

把 `HP_L` 放到：

```text
pole_world = circle_center + optimal_direction * pole_distance
```

再换回 `HP_L` 的父空间，保留它原来的旋转。Jeht 用 `pole_distance = 80`，`HP_L` 的控制器位置和 IK 实际肘向一致；设完后要更新依赖图，再量实际肘位对不对。

### 5.2 实测和注意

- 每个新姿势都要在**手掌摆好之后**求 HP。先算 HP 再转手掌会白算。
- 先量当前骨架 IK 对 HP 的响应。Jeht 的实测是实际肘方向到 HP 指定方向误差约 0°，所以把目标放在圆心沿最优方向 80 处即可。别的骨架若有 pole angle 或两个 IK 约束，要确认方向对应关系，不能只搬距离。
- Jeht 结果：新做 10 个手型的 MCH 前臂与手掌夹角 **3.9°–22.7°**，可见前臂骨 **1.5°–18.4°**；每个新姿势实际肘位都在几何最优方向（偏差约 0–0.02°）。修 HP 前，P2–P4 的 MCH 前臂可差到 66° 左右。
- P0 的 HP 不动；完成的成品再通过插件 Load，确认经过帧更新后本技能脚本报告的几何关系仍成立。

## 6. 保存：逐组 Set，再立刻读回

先在副本上验证整条链路，确认后才写正式文件。

对每个目标姿势：

1. 设 `scene.fret_dance_base_positions = position`（如 `"P1"`）、`scene.fret_dance_left_hand_states = state`（如 `"Normal"`）、右手设成一个有效值（例如 `"low"`）。
2. 把候选的 `H_L`、`HP_L`、`T_L`、`I_L`、`M_L`、`R_L`、`P_L` 写入控制器；`rotation_mode = 'QUATERNION'`，位置用局部坐标、旋转用局部四元数。
3. 调 `bpy.ops.music_doll.fret_dance_set_state()`，必须返回 `{"FINISHED"}`。
4. 重新从 `armature["fret_dance_controller_data"]` 读 JSON，和候选的七个控制器逐字段比较位置/四元数（至少到 1e-6）。不要只信界面显示。
5. `bpy.ops.wm.save_mainfile(save_version=0)`；记录返回。逐个姿势做完就保存，不攒到最后。
6. 十个姿势都完成后，把场景状态恢复成开工时的值（Jeht 是 `P0 / Barre / low`），再保存一次。
7. 重新打开新进程，先确认保存成功，再做 Load 验收。

Set State 写的是插件的控制器存储；`save_mainfile` 才把存储写进文件。两个动作都要检查返回。每次继承旧 JSON 时要保留顶层兄弟字段和未修改的条目，不要拿一个只含左手候选的新 JSON 覆盖整个存储。

## 7. 验收清单

重新开门文件，用 Blender 5.0 的新进程检查：

- 有效组合总数正确（Jeht：13）；每个有效条目的 7 个控制器都有位置和非零/单位四元数。
- P4 的旧 BARRE、INNER、OUTER 条目还在，且未被改动；最终左手臂 JSON 有 16 条记录。
- P0 的 3 条手型和开工基线完全一致；右手 `right_hand`、`instruments`、`use_vibrato_bar` 等兄弟字段一致。
- 手指的可达性：食指到小指的骨骼末端到控件目标的误差；Jeht 最终 ≤0.001。拇指是和 P0 同水平的 0.07 左右，不可假装它和四指一样。
- 手腕位置误差、手臂可达比；Jeht 最终手腕误差 ≤0.005，可达比约 1.686–1.696，未拉直。
- 重新逐个设 base / left / right 并调 Load，**在 `frame_set(current)` 后**检查 13 个有效姿势 × 7 个控制器与存储值的误差，Jeht 最终全部为 0.0。这一步比刚存进去读一次更能发现 Action 覆盖和没保存的问题。
- 实际通过插件 Load 渲染一批姿势（正面 / 俯视 / 侧面 / 宽景），让用户看并给手感反馈。数字只作为证据，不能代替用户验收。
- 工程内保留的 P3 等旧条目是否还在；保存时 `.blend1` 是否被覆盖，备份有没有留好。

`scripts/measure_left_hand.py` 可以先替你跑几何诊断；它不能代替逐字段存储比对和用户目检。

## 8. 常见坑

| 坑 | 后果 | 做法 |
| --- | --- | --- |
| 把 Load 后立刻读到的值当成完成 | Action 一更新就弹回动画姿势，参考全错 | `frame_set` 后再读，再渲染一张验证 |
| 为了看参考，把参考工程保存了 | 破坏别人的动画文件 | 临时会话里禁用 Action，保留 drivers，不保存 |
| 沿用 P0 的手掌朝向 / 固定世界方向 HP | 指尖到了但手型“在够”；手臂扭 | 每个手型重塑手掌朝向，再按手掌重算 HP |
| 绕掌根转手掌 | 指尖飞走，或手指局部位置被拉歪 | 用 `R_new @ palm_offset_local + centroid_target` |
| 拿 P0 Barre 做 Inner 模板 | 横按的扇开形态混进内侧手型 | Inner 没有模板时用 P0 Normal |
| 为了让角度为 0 也套 Barre | 横按变味 | Barre 只沿用 P0 的特殊形态，不套平行线 |
| 为了“对齐”去改 P0 | 破坏用户已验收的手型 | P0 是只读基线，只调新做的姿势 |
| 只挪手指，不改四指控件之外的东西 | 手能碰弦但手腕、手背不对 | 手掌、手指、HP 分别求解，边界内修改 |
| 删除 P4 的旧无效条目 | 破坏旧数据 | 原样保留，只在有效集合上验收 |
| 用固定 HP 方向或把 HP 距离当绝对规则 | 另一套手臂/手掌朝向下手臂扭 | 按手掌朝向与手臂几何求最优方向，并先验证 IK 响应 |
| 只写 `Set` 不保存，或一直开着旧进程 | 磁盘文件没变或状态没恢复 | 每组 Set 后保存，结束恢复场景；新进程重开验收 |
| 把 4.5 的渲染结果当最终依据 | 版本/行为差异 | 最终只在 Blender 5.0 验证；先用副本试验 |
| 从截图/数字宣布“手感通过” | 用户看整体仍可能不对 | 用户看真实的 Load 渲染结果并确认 |

## 9. Jeht 实测档案

具体路径、有效组合、实测数字、保存基线和脚本清单位于
[references/jeht-case-2026-12-31.md](references/jeht-case-2026-12-31.md)；
案例用到的硬编码脚本在 `scripts/jeht_case/`。

这套流程下一步还可以推广到别的 FretDance 演奏者，但每个角色都要重新量手指骨名、控制器名、手掌大小和 IK 设置；不要把 Jeht 的坐标或角度阈值当通用常量。
