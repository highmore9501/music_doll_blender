---
name: music-doll-assemble-in-unreal
description: 在 Unreal 的 `BigCollection` 里把一个 MusicDoll 演奏者组装起来，并让它在 Blender 里的基准演奏姿势能复现。开工先拿到这个乐手的 .blend、知道它演奏什么乐器；组装靠借鉴同乐器其它乐手的 Control Rig，实例按乐器前缀命名。当用户说「把这套 fbx 导进 UE 拼起来」「在 Unreal 里组装演奏者」「新乐手没控件 / 不会动 / 生不出动画」「抄过来的 IK 不对」「Blender 里摆好的姿势 UE 里复现不出来」时使用。English — "assemble the performer in Unreal", "the new player has no controls / won't animate", "copy another character's rig over".
---

# 在 Unreal 里组装 MusicDoll 演奏者

Blender 交出来的是零件，这里把它们拼成一个能被 MusicDoll 插件驱动、能真的生成动画的演奏者。
判「装没装成」只有一条硬标准：**Blender 里定下的基准演奏姿势，在 Unreal 里能复现**（第 4 节）。

## 0. 开工前先确认两件事

1. **拿到这个乐手的 `.blend`**。它是基准姿势的唯一来源，也是最后对账的唯一依据；不能用「长得差不多」
   的别的乐手代替，也不要凭样子在 Unreal 里手工摆一个。
2. **知道它演奏什么乐器**。前缀、演员类、模板乐手、数据文件格式，全都由乐器决定：

| 乐器 | 演员类 | 前缀 | 例子 |
| --- | --- | --- | --- |
| BeatBloom 鼓 | `BeatBloomUnreal` | `BB_` | `BB_米娅`、`BB_辛焱` |
| BellowsPulse 手风琴 | `BellowsPulseUnreal` | `BP_` | `BP_瓦列里` |
| KeyRipple 钢琴 | `KeyRippleUnreal` | `KR_` | `KR_芙宁娜` |
| StringFlow 弦乐 | `StringFlowUnreal` | `SF_` | `SF_优菈` |
| FretDance 吉他 | `FretDanceUnreal` | `FD_` | `FD_迪卢克` |
| ZhengDrift 古筝 | `ZhengDriftUnreal` | `ZD_` | `ZD_钟离` |
| HarpGlide 竖琴 | `HarpGlideUnreal` | `HG_` | `HG_云堇` |
| WindRise 吹管 | `WindRiseUnreal` | `WR_` | `WR_凯亚` |
| Singer 歌手 | `SingerUnreal` | `S_` | `S_七七` |

**`BB_` 只属于架子鼓，不是「所有演奏者」的通用前缀。** 实例名 = `<前缀>_<角色名>`，直接子件是
`<角色名>_Body` / `<角色名>_DrumKit` / `<角色名>_Stool`（后缀按乐器换）。名字不合规范，
后面「按前缀找同类乐手」「按 label 找演员」都会失准。

```
BB_<角色名>                    ← 乐器演员（BeatBloomUnreal；手风琴是 BP_、钢琴是 KR_）
├─ <角色名>_Body               ← 人物骨骼网格（形态键 = 表情/口型）
│  ├─ <角色名>_Stick_L         ← 鼓槌，挂在手骨 socket 上
│  └─ <角色名>_Stick_R
├─ <角色名>_DrumKit            ← 鼓组骨骼网格（形态键 = 每个鼓/镲的敲击形变）
└─ <角色名>_Stool              ← 凳子（静态网格）
```

## 1. 在 BigCollection 里组装

- 关卡用 `/Game/BigCollection`（元关卡，所有乐手都在里面）。**不要给新乐手另起关卡**；
  要出片就复制它、只留需要的人。
- Outliner 全部放进 `players` 文件夹，**平铺**（父级演员和 Body / 乐器 / 凳子 / 鼓槌都在这一层）。
- 直接子级的相对变换必须是 0/0/1：摆位靠父级演员自己，不靠子级偏移。判断读 `relative_location`，
  别读 `get_actor_location()`（那是世界坐标，挂在父级下面时一定等于父级）。
- 场景里已经有同乐器的序列（鼓 `/Game/我开始摇滚了`、钢琴 `/Game/双钢琴`…）就直接绑进去，不要新建。
- 资产路径按本工程惯例：人物 `/Game/MyCharacters/<角色>/`、乐器 `/Game/MusicInstructment/<乐器目录>/`；
  换工程就按那边的目录规范改。

## 2. 步骤骨架

| # | 做什么 | 脚本 |
|---|---|---|
| 0 | 导入导出包（fbx + 贴图 + manifest / rig.json） | `import_fbx.py` |
| 1 | 填两个骨骼引用、加载乐器配置 | `assemble_performer.py` |
| 2 | 从两个骨骼网格各生成一套 Control Rig（运行时资产） | `assemble_performer.py` |
| 3 | 把两组骨骼加进序列、绑上 Control Rig 轨道 | `bind_in_sequencer.py` |
| 4 | 在插件里选中 `<前缀>_<角色名>` 实例 | 按 label 找 actor |
| 5–6 | 初始化演奏者控件、乐器控件、映射变量 | `setup_control_rig.py` |
| 7–8 | 按 rig.json 填骨骼控件映射表 → 同步 | `fill_bone_mapping.py` |
| 9–10 | 搬演奏者图表 + 乐器图表 | `build_control_rig.py` |
| 11 | 导入演奏者数据（Unreal 坐标那一份） | `import_and_generate.py` |
| 12 | 喂动画数据、生成关键帧 | `import_and_generate.py` |

工程要启用 MusicDoll 插件与 `PythonScriptPlugin`（UE 5.8；5.7 及以前 Control Rig 是老蓝图，
流程一样、类名不同）。前置是硬的：**插件靠「扫当前打开的序列里的 Control Rig 轨道」来找 rig**，
序列没开、rig 没绑，第 5 步之后全报「找不到 rig」。顺序也不能换：配置已加载 → 序列已绑 →
初始化控件 → 初始化乐器 → 建映射变量。

每一步都有对应脚本（`scripts/`）和工具（MCP 与 Python 两套，同一份实现），参数与判定字段见
[references/workflow.md](references/workflow.md)。

## 3. 靠「抄同类乐手」搭，不要从零拼

同类 = `BigCollection` 里**前缀相同**的演员：打开它的 `Body` 子件，看它绑的 Control Rig。

- 图表整张搬（界面上复制粘贴，脚本里 `export_nodes_to_text` → `import_nodes_from_text`）。
- **只换骨名不够**：链长、极向量、分轴旋转权重会一起抄过来，IK 解出来就是错的。要按导出包的
  `rig.json` 逐条对齐（`ik_chains` 的链骨、`bone_control_mapping` 的条目、`CopyRotation` 的目标与
  权重），目标骨架没有的骨要连节点一起删。
- **不知道某个节点该用哪个、该连到哪，就去各种乐手的 Control Rig 里搜**：同乐器的先看，
  同名节点、同类链在别的乐器里也常能对出做法。实测：MMD 手臂左右必须同构走
  `MCH_腕 → MCH_ひじ → 手首`，一边走机构骨一边不走，那一侧整族骨就停在初始姿态——
  「只偏一侧」就是这个味道。
- 别跨乐器借身体图表：钢琴图表没有腿 IK，坐着弹的古筝抄过去腿就一直是站着。
- 乐器专属差异（钢琴 / 提琴）看 [references/keyripple.md](references/keyripple.md)、
  [references/stringflow.md](references/stringflow.md)；新增乐器也放 `references/`，不往主文件里塞。

## 4. 验收：拿基准姿势对账

结构对账（控件数、映射条数、节点数）只证明「图里的引用都指向存在的骨头」，不证明它动得对。
要证明装成了：

1. 从**同一个 `.blend`** 的演奏者数据里取基准姿势（如 `.accordion` 的 `bellows_pulse_state_data`、
   `reference_hand` / `pivots`），不要在 Unreal 里手工摆一个「差不多」的。
2. 两边各套一遍，比**骨骼关节世界位置 + 骨→子骨方向**（别比原始朝向：轴向约定不同，会造出一大片假偏差）。
3. 脚本：`dump_pose_blender.py` → `verify_pose_ue.py` → `compare_pose.py`。

Unreal 侧两个硬细节：离线求值用 `execute("Forwards Solve")`（`"Update"` 不求解）；写控件
**只写 current、不写 initial**——IK 会读目标/极向量控件的初始变换当参考，一起写会解成另一套构型。

判读：

- 平均 < 0.2 cm、中位数 < 1 mm：成了，剩下的是解算器取舍。
- **整族骨偏**（全部 `袖*`、全部 `手捩*`）：那条驱动链整条漏了，不是精度问题。
- **只偏一侧**：左右两条链的节点参数不同构，去逐字段比。
- `tip` / `_shadow_*` 这类没有顶点权重的辅助骨对不上，不算失败。

归因顺序：先核「输入」（控件摆在哪）→ 再找整族偏的那条链 → 只改被证实错的那个字段。
**别为了把数字压下去成片重摆控件**——控件初值是 IK 的参考，重摆等于把解算结果整体换一个构型。

## 5. 会直接让结果白干的几条

- 子物体用 `SNAP_TO_TARGET` attach 后再把相对变换压成 0/0/1；`KEEP_RELATIVE` 保留的是相对变换，
  新 spawn 的 actor 相对变换等于世界坐标，会用成偏出去一公里。
- **rig 只建运行时资产**：UE 5.8 起用 `ControlRigAssetFactory`（`ControlRigRuntimeAsset`），
  不要用 `ControlRigBlueprintFactory` 建老蓝图；同一个乐手两套 rig 会让人分不清谁在驱动。老蓝图转换见
  [references/workflow.md](references/workflow.md) 第 1–2 节，**换序列里的 rig 要换轨道实例，只改 section 引用存盘会弹回去**。
- 乐器配置属性 ≠ 已加载，要真的调 `Load…Config`，否则后面报「先加载配置」。
- 映射表看 `rig.json`，不看别的乐手；`controller_root` 不进表。
- 绕开工具集入口自己加蓝图变量，要自己补 `compile_blueprint`；控件增删改必须 `save_asset`
  （插件只提交到内存，关掉编辑器就回到旧状态）。
- 每步结束都存盘（`save_asset` / `save_current_level`），中间崩了不至于从头来。
- 装配不需要画面：`-nullrhi` 无头跑，跑完自己按 PID 关掉编辑器（`taskkill /PID … /F`），
  不要留给作者关、也不要按进程名全杀。
- 改过插件 C++：DLL 必须成套拷，只换一部分会把类布局搞错、读出垃圾数字。

## 6. 参考

- [references/workflow.md](references/workflow.md)：每一步的 API、数据文件、无头与作业投递、
  MCP/Python 工具集（27 个工具）与判定字段。
- [references/troubleshooting.md](references/troubleshooting.md)：验收清单、姿态对账实测表、51 条踩坑。
- [references/keyripple.md](references/keyripple.md) / [references/stringflow.md](references/stringflow.md)：
  钢琴 / 提琴专属流程。
- 导出那半边：`music-doll-export-to-fbx`；Blender 里的控件安装：`music-doll-instrument-controls`。
