---
name: music-doll-assemble-in-unreal
description: 在 Unreal 的 `BigCollection` 里把一个 MusicDoll 演奏者组装起来，并让它在 Blender 里的基准演奏姿势能复现。开工先拿到这个乐手的 .blend、知道它演奏什么乐器；第 0 步导 fbx 时要把材质贴图一起导进项目（放在网格资产同一目录、加 `T_` 前缀、不自动接材质）；组装靠借鉴同乐器其它乐手的 Control Rig，实例按乐器前缀命名。当用户说「把这套 fbx 导进 UE 拼起来」「在 Unreal 里组装演奏者」「新乐手没控件 / 不会动 / 生不出动画」「抄过来的 IK 不对」「Blender 里摆好的姿势 UE 里复现不出来」「贴图没进项目 / 材质没贴图」时使用。English — "assemble the performer in Unreal", "the new player has no controls / won't animate", "copy another character's rig over", "textures missing in Unreal".
---

# 在 Unreal 里组装 MusicDoll 演奏者

Blender 交出来的是零件，这里把它们拼成一个能被 MusicDoll 插件驱动、能真的生成动画的演奏者。
判「装没装成」只有一条硬标准：**Blender 里定下的基准演奏姿势，在 Unreal 里能复现**（第 4 节）。

## 0. 开工前先确认三件事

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

3. **这个工程里是不是已经组装过这个乐手**。先在 `/Game/BigCollection`（或当前工程）按标签找
   `<前缀>_<角色名>`，看它的 Body / 乐器 / 凳子是不是已经挂在 `players` 下、序列里是不是已经绑了
   Control Rig 轨道。**已经装过就不要再组装一遍**：重跑导入、建 rig、建控件只会多出一套同名演员和
   一套没人绑定的新 rig；序列只认先绑的那一条，后建的那套解析不到 rig，
   现象是「人站在那儿但不会动、B/C Mapping 是空的」——看着像装坏了，其实是装了两份。
   这种情况只做两件事：**报告现状**（序列绑的是哪一个、另一个是谁多出来的、映射和图表缺什么），
   **修已有的那一套**（重建 B/C mapping、按 `rig.json` 补图表节点，见第 7–10 步）。
   要删重复演员先问作者，别自作主张。

## 0.1 贴图：只放进项目，不自动接材质

第 0 步除了导网格，还必须把导出包里的贴图导进项目。这件事经常被漏掉：fbx 里看着有材质，
进 UE 却是一堆纯色，回头还得有人从头找图。

- **图和网格放同一个 Content 目录**（`DEST_FOLDER`），不要建 `Textures` 子目录。作者是在
  `<角色>` 文件夹里打开网格和材质、顺手挑贴图的，图藏在子目录里等于没有。
- **贴图资产统一加 `T_` 前缀**（`衣服.png` → `T_衣服`）。FBX 导入会生成与材质同名的材质资产
  （`衣服`、`颜`、`体`…），贴图直接叫同名会撞名，导入时互相覆盖。
- **不替作者接材质**。MMD toon、PBR 多通道图、单通道粗糙度/金属度、法线是 DirectX 还是 OpenGL，
  各家模型都不一样；自动接十有八九接错，还会把「贴图在不在」这个真问题掩盖掉。脚本只导入、
  只报出材质资产清单，接法留给作者。`import_fbx.py` 里 `APPLY_TEXTURES_TO_MATERIALS = False`
  就是这个约定，不要随手打开。
- **已装好的角色只补图**：把 `TEXTURES_ONLY = True`，脚本不删已有资产、不重导网格，只把
  `textures/*.png` 导进 `DEST_FOLDER`。给老角色修「贴图没进项目」时用这个，别为了补图把 rig 和装配重来。
- **清单是依据**：`manifest.json` 的 `material_textures` 记了每个网格的材质和每张图的角色
  （Base Color / toon / sphere / Normal…），`textures` 记了另存出来的 png、属于哪些材质、
  原始文件在哪。导入脚本按 `textures` 导；清单里没有 `textures` 段但材质上挂着图，说明导出包是旧的，
  回 Blender 重跑 `fbx_export.py`，不要静默跳过。
- **导入后核对**：`DEST_FOLDER` 里的贴图资产数应等于清单 `textures` 的条数；
  `report["steps"]["textures"]["errors"]` 为空；材质资产仍然在（它们由 fbx 导入生成，后面第 5–6 步要用）。

`import_fbx.py` 的 `report["steps"]["textures"]["assets"]` 每条带 `asset` / `materials` / `base_color_for`，
作者问「这张图是给哪个材质的」时直接查它，不用回 Blender。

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
| 0 | 导入导出包（fbx + manifest / rig.json） | `import_fbx.py` |
| 0.1 | 把 `textures/*.png` 导入到网格同一目录（`T_` 前缀），不接材质 | `import_fbx.py` |
| 1 | 填两个骨骼引用、加载乐器配置 | `assemble_performer.py` |
| 2 | 从两个骨骼网格各生成一套 Control Rig（运行时资产） | `assemble_performer.py` |
| 3 | 把两组骨骼加进序列、绑上 Control Rig 轨道（`assembly.ensure_control_rig_track`） | `bind_in_sequencer.py` |
| 4 | 在插件里选中 `<前缀>_<角色名>` 实例 | 按 label 找 actor |
| 5–6 | 初始化演奏者控件、乐器控件、映射变量 | `setup_control_rig.py` |
| 7–8 | 按 rig.json 填骨骼控件映射表 → 同步 | `fill_bone_mapping.py` |
| 9–10 | 搬演奏者图表 + 乐器图表 | `build_control_rig.py` |
| 11 | 导入演奏者数据（Unreal 坐标那一份） | `import_and_generate.py` |
| 12 | 喂动画数据、生成关键帧 | `import_and_generate.py` |

工程要启用 MusicDoll 插件与 `PythonScriptPlugin`（UE 5.8；5.7 及以前 Control Rig 是老蓝图，
流程一样、类名不同）。前置是硬的：**插件靠「扫当前打开的序列里的 Control Rig 轨道」来找 rig**，
序列没开、rig 没绑，第 5 步之后全报「找不到 rig」。绑轨道不用手工拼 Sequencer API——运行时资产没有生成类，
`find_or_create_control_rig_track` 收不了它，第 3 步只走 `assembly.ensure_control_rig_track(actor, rig_path, 根控件名)`。
顺序也不能换：配置已加载 → 序列已绑 → 初始化控件 → 初始化乐器 → 建映射变量。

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
  [references/stringflow.md](references/stringflow.md)；**当前版钢琴先读**
  [references/keyripple-elbow-controls.md](references/keyripple-elbow-controls.md)
  （pelvis / elbow / ext_elbow、schema v2）；**鼓组（BeatBloom）先读**
  [references/beatbloom-shoulder-controls.md](references/beatbloom-shoulder-controls.md)
  （upper_body / 左右肩部锚点 / ext_shoulder / HP 单次记录）；新增乐器也放 `references/`，
  不往主文件里塞。

### 3.1 人物自己带的约束也要一起搬

要复现的不止是我们后来加的 IK 和控件约束。人物在 Blender 里原本就有、当前还在生效的约束同样是
Control Rig 的一部分，尤其是手这一片——漏了它们，袖子、手腕、手指就会歪：

- `MD_Twist_arm.L/R`：`Copy Rotation`，源是 `左手首` / `右手首`，只取 Y 轴，从 `腕` 经 `腕捩`、`ひじ`、
  `手捩` 一路到手掌，权重逐节递增，把翻转沿整条手臂摊开。每根骨的 `influence` 照 .blend 抄，
  不要自己均分（米提亚是 0.2 / 0.28 / 0.36 / 0.52 / 0.44 / 0.6 / 0.68 / 0.76 / 0.92 / 0.84）。
- `MD_Rot_arm.L/R`：`Copy Rotation`（XYZ），`手首` 跟手部控件走。
- 五根手指的 `MD_IK_*`：三节链 + 极向量，和我们自己搭的 IK 一样要建。
- `mmd_additional_rotation` / `mmd_tools_at_dummy`：`_dummy_*`、`_shadow_*` 与可见骨之间的附加旋转和
  复制变换。这些喂的是袖口、披风、头发这类二次动作。别写成固定角度——它随姿态变。在 Blender 里量出来
  的规律是：**附加旋转 = shadow 骨的世界旋转换算到 owner（未加约束时）的坐标系里**；区间比不是 1 的骨
  （`袖2` 0.8、`ひじ補助` 0.5）再按比例缩放角度。Unreal 里就按这个规律搭：

  `GetTransform(dummy, Global)` → `SetTransform(shadow, Global)`；`GetTransform(owner, Global)` →
  `Quaternion Inverse` → `Quaternion Mul(inv(owner), shadow)` →〔`Quaternion Slerp`(单位→附加旋转, 区间比)〕→
  `Quaternion Mul(该骨初始局部朝向, 附加旋转)` → `SetRotation(owner, LocalSpace)`。
  `GetTransform` / `MathQuaternion*` 都是纯函数节点，没有 ExecutePin；只有 `SetTransform`、`SetRotation`
  参与执行链。米提亚实测：写死角度时袖子差 2.3 cm，照这个结构搭完是 0.4 cm。

开工时先把 .blend 里所有带约束的骨导成一张表（骨名、约束类型、目标骨、轴、权重、是否静音），
再按表逐条落地。只搬我们自己加的那几条，是「结构对账全过、一动就歪」的常见原因。

### 3.2 节点写在图里 ≠ 会执行

参数读回来全对、节点也在，画面却一动不动，先怀疑**那条链根本没接执行入口**：

- 从 `RigUnit_BeginExecution` 顺 ExecutePin 往上爬；`RigVMFunction_Sequence` 的 A/B/C… 引脚按字母顺序
  执行，空着的引脚什么都不跑。
- 一行排查：把所有节点的 `<node>.ExecutePin` 收成一个集合，减掉所有链接里的 target，剩下的就是
  「没有任何执行输入」的节点；它若正好是某条链的链头，整条链都不会执行。
- 米提亚的手部链就是这么死的：链头 `CopyRotation_7` 的 ExecutePin 没有上游，14 条扭转复制旋转
  从建起来那天起没执行过；后来给袖子补的 6 条 Set Rotation 又挂在这条死链尾巴上，自然一起不动。

### 3.3 解算顺序：父级先、子级后

Control Rig **照你画的执行链一帧跑一遍**，不按依赖自动求值；Blender 那边按依赖求值，所以同一个结构
在 Blender 里看不出问题。凡是「后面的解算要读前面解算的结果」，就必须真的排在它后面：

- 人物：上半身 IK → 手臂 IK → 手指 IK；手指 IK 的极向量（pole）控件要先算出来，再交给手指 IK。
- 乐器：先解出琴体/风箱 → 用乐器骨骼确定 `left_bone` / `right_bone` → 再解下一级：手掌、皮带、手指。

写反了的症状是**静止帧看着对、一播就漂**：第一帧还没动过所以看不出，从第二帧起子级先算、父级后动，
子级就停在旧位置。米提亚的皮带就栽在这：皮带骨全是 `left_bone` 的子级，而 `BeltSplineIK` 排在把
`left_bone`/`right_bone` 控件写成骨骼变换的两处 `Set Transform` 之前，整条带子飘到手风琴上；把它挪到
两处 `Set Transform` 之后即恢复（不要靠把上游的同步关掉来绕，那只是把引发问题的动作关掉了）。

做法：先把「谁读谁的结果」列成一张表，再照表排执行链；改完**必须播一遍**，静止帧发现不了。

## 4. 验收：拿基准姿势对账

结构对账（控件数、映射条数、节点数）只证明「图里的引用都指向存在的骨头」，不证明它动得对。
要证明装成了：

1. 从**同一个 `.blend`** 的演奏者数据里取基准姿势（如 `.accordion` 的 `bellows_pulse_state_data`、
   `reference_hand` / `pivots`），不要在 Unreal 里手工摆一个「差不多」的。
2. 两边各套一遍，比**骨骼关节世界位置 + 骨→子骨方向**（别比原始朝向：轴向约定不同，会造出一大片假偏差）。
3. 脚本：`dump_pose_blender.py` → `verify_pose_ue.py` → `compare_pose.py`。

Unreal 侧两个硬细节：离线求值用 `execute("Forwards Solve")`（`"Update"` 不求解）；写控件
**只写 current、不写 initial**——IK 会读目标/极向量控件的初始变换当参考，一起写会解成另一套构型。

**运行时资产（ControlRigRuntimeAsset）怎么离线求值**：它没有 `generated_class()`，`verify_pose_ue.py`
那套 `new_object(rig.generated_class())` 用不了。改走组件：

```python
component = unreal.new_object(unreal.ControlRigComponent, actor)     # 不需要 register_component
reference = unreal.ControlRigAssetStrongReference()
reference.import_text('(ControlRigAsset="/Game/.../xxx_CtrlRig_Asset")')   # 字段名就是 ControlRigAsset
component.set_control_rig_asset_reference(reference)
component.initialize()
rig = component.get_control_rig()
rig.execute("Construction"); rig.execute("Forwards Solve")
```

`ControlRigAssetStrongReference` 的字段在 Python 里没有可写的 editor property（`set_editor_property`
会报「找不到属性」），只能靠 `import_text` 塞进去；塞好后 `export_text()` 能看到解析出的对象路径。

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
  [references/workflow.md](references/workflow.md) 第 1–2 节，**换已有轨道里的 rig 要换轨道实例，只改 section 引用存盘会弹回去**；
  从没有轨道到有轨道则用 `assembly.ensure_control_rig_track` 一步建好。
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
  MCP/Python 工具集（28 个工具）与判定字段。
- [references/troubleshooting.md](references/troubleshooting.md)：验收清单、姿态对账实测表、53 条踩坑。
- [references/keyripple.md](references/keyripple.md) / [references/stringflow.md](references/stringflow.md)：
  钢琴 / 提琴专属流程。
- [references/keyripple-elbow-controls.md](references/keyripple-elbow-controls.md)：当前版钢琴的
  pelvis / left_elbow / right_elbow / ext_elbow 控件链、六状态与 `.avatar` v2、UE 图表接线和坑。
- 导出那半边：`music-doll-export-to-fbx`；Blender 里的控件安装：`music-doll-instrument-controls`。
