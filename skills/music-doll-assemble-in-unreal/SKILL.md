---
name: music-doll-assemble-in-unreal
description: 在 Unreal 里组装一个能被 MusicDoll 插件驱动、并且真的能出动画的演奏者：把导出的 fbx 拼成 <乐器前缀>_ 层级（人物/乐器/鼓槌/凳子、材质接 mmd 母材质），从骨骼网格生成两套 Control Rig、绑进 Sequencer、初始化控件与骨骼控件映射，再把调好的乐手的图表搬过来、**按导出包里的 rig.json 逐条复现这个人物自己的约束**（IK 链长与链骨、分轴复制旋转的权重、目标里没有的骨要删节点），最后导入演奏者数据、生成一遍动画并逐条对账验收。钢琴（KeyRipple，KR_ 前缀）同样适用，差异见 13b。装配属于纯资产/序列操作，优先在 `-nullrhi` 无头模式下做，只有需要作者目检时才切到有渲染的模式。工具集在 MCP 与 Python 两侧是同一套实现，只有 MCP 通道时也能完成换数据文件与生成（见第 14 节）。当用户说「把这套 fbx 导进 UE 拼起来」「在 Unreal 里组装演奏者」「给某个角色接上 MusicDoll 的控制体系」「新乐手没控件 / 不会动 / 生不出动画」「把辛焱（或夜兰）那套 rig 抄给新角色」「为什么抄过来的 IK 不对」「在 Blender 里摆好姿势 UE 里复现不出来」时使用。装完怎么判断「真的装对了」见 15b：用演奏者数据里的基准姿势在 Blender 与 Unreal 各套一遍，比骨骼关节（脚本已带）；MMD 双手臂必须走同一条机构骨链（第 39 条坑）。English trigger phrases — "assemble the performer in Unreal", "build the performer hierarchy (KR_ / SF_ / BP_ / BB_ by instrument)", "create the Control Rigs and bind the sequence", "the new player has no controls / won't animate", "copy another character's rig over", "the Blender pose doesn't reproduce in Unreal".
---

# 在 Unreal 里组装 MusicDoll 演奏者

## 前置条件

- Unreal Engine 5.8（5.7 及以前 Control Rig 是老蓝图，流程一样，类名不同）。
- 工程已启用 MusicDoll 插件（`BeatBloomUnreal` / `KeyRippleUnreal` … 各乐器一个模块），
  并启用 `PythonScriptPlugin`（本工程的 `Content/Python/init_unreal.py` 会挂一个任务轮询器，见第 13 节）。
- 手上有 `music-doll-export-to-fbx` 导出的一批 fbx + `manifest.json`，以及该乐器的数据文件
  （鼓手是 `.drumkit` + `.drummer`，动画是 `.beatbloom` + 两个 `.animation`，见第 11 节）。
- 下文路径按本工程写（`/Game/MyCharacters/<角色>/`、`/Game/MusicInstructment/<乐器目录>/`），换工程按自己的目录规范改。

## 这套东西解决什么

Blender 导出的是一堆零件，UE 这边要做三件事：

1. **拼成一组**：`<乐器前缀>_<角色名>` 是乐器演员（`AInstrumentBase` 的派生类），下面挂人物骨骼网格、乐器骨骼网格、凳子、鼓槌；
2. **接上控制体系**：人物与乐器各一套 Control Rig，在 Sequencer 里绑好，初始化控件、填骨骼控件映射，
   再把已调好的同类乐手的图表搬过来——这样插件才能往里写动画；
3. **跑通一次生成**：导入演奏者数据、喂动画数据、生成关键帧，确认这套控制体系是真的能用。

### 命名前缀 = 乐器缩写（不是通用的「演奏者」前缀）

演员标签的前缀说明**它演奏的是哪种乐器**，同一个乐器下所有乐手共用同一个前缀。按 `BigCollection` 里的
实际情况：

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

**`BB_` 只属于架子鼓（Beat Bloom）**，别把它当成「所有演奏者」的通用前缀——手风琴要用 `BP_`
（Bellow Pulse）。新建演员时先按乐器定前缀：`PREFIX_BY_CLASS` 这类映射由演员类推导，不要写死 `BB_`。

层级结构（以鼓手为例）：

```
BB_<角色名>                    ← BeatBloomUnreal（乐器演员；手风琴是 BP_、钢琴是 KR_）
├─ <角色名>_Body               ← 人物骨骼网格（形态键 = 表情/口型）
│  ├─ <角色名>_Stick_L         ← 鼓槌，挂在手骨 socket 上
│  └─ <角色名>_Stick_R
├─ <角色名>_DrumKit            ← 鼓组骨骼网格（形态键 = 每个鼓/镲的敲击形变）
└─ <角色名>_Stool              ← 凳子（静态网格）
```

**直接子级（Body / DrumKit / Stool）的相对变换必须是单位变换**：位置 0、旋转 0、缩放 1。
摆位靠这个父级演员自己（`BB_`/`BP_`/`KR_` 那一层），不要靠子级偏移。判断时读**相对变换**（`root_component` 的 `relative_location`），
不要读 `get_actor_location()`——那是世界坐标，子级挂在父级下面时它一定等于父级位置。

**新乐手一律组装在 `/Game/BigCollection` 里**。它是「元关卡」，保管所有乐手；要渲染时复制这个关卡、
只留需要的乐手，不要给每个新乐手单开一个关卡。

**Outliner 里所有乐手都放在一个叫 `players` 的目录下，而且是平铺的**（父级 `<前缀>_<角色>` 和它的子物体、
以及鼓槌，全都在 `players` 这一层，不再分子目录）。装完记得归位：

```python
for actor in (beat_bloom, body_actor, kit_actor, stool_actor, stick_l, stick_r):
    actor.set_folder_path("players")
```

## 流程总表

| # | 做什么 | 界面位置 | 脚本 / 函数 |
|---|---|---|---|
| 0 | 把导出包（fbx + 贴图 + manifest/rig.json）导进来 | Content Browser → Import | `import_fbx.py` |
| 1 | 填演奏者骨骼、乐器骨骼、乐器配置文件 | Properties 页的 Details | `assemble_performer.py` |
| 2 | 从两个骨骼网格生成 Control Rig 资产 | 右键网格 → Create Control Rig | `assemble_performer.py` |
| 3 | 把两组骨骼加进对应 Sequencer 并绑 Control Rig 轨道 | Sequencer「+ Track → Actor to Sequencer」+ 拖 rig | `bind_in_sequencer.py` |
| 4 | 在插件主界面选中这个乐器演员实例（`BB_`/`BP_`/`KR_`…） | 插件面板顶部 | 按 label 找 actor（脚本里就是这么做的） |
| 5 | 初始化演奏者控件；初始化乐器控件 | Properties「Setup Drummer Control Rig」；Operations「Initialize DrumKit」 | `setup_control_rig.py` |
| 6 | B/C Mapping：初始化变量（会自动编译）、保存 | B/C Mapping「Initialize」 | `setup_control_rig.py` |
| 7 | 填骨骼控件映射表（按 rig.json，15 条，不含 controller_root） | B/C Mapping 的表格（或直接写变量） | `fill_bone_mapping.py` |
| 8 | 同步控件位置 | B/C Mapping「Sync Bone Control Pairs」 | `fill_bone_mapping.py` |
| 9 | 搭演奏者控制系统（搬图表 + **按 rig.json 逐条复现约束**） | Control Rig 编辑器里复制节点 | `build_control_rig.py` |
| 10 | 搭乐器形变驱动（搬图表 + 换通道清单） | 同上 | `build_control_rig.py` |
| 11 | 导入演奏者数据（Unreal 坐标的 `.drummer`） | 插件面板 Import Drummer Info | `import_and_generate.py` |
| 12 | 喂动画数据、生成关键帧 | 插件面板 Generate All Animation | `import_and_generate.py` |

Blender 侧还有一个前置活：**导出 Unreal 坐标的演奏者数据**（第 11 节），脚本 `export_drummer_unreal.py`。

上表是「脚本 / 面板」视角。**通过 MCP 驱动编辑器的 agent 没有 Python 通道时，每一步都有对应的工具**，
名字与判定字段见第 14 节；不确定从哪一步开始，先 `ListPerformers` + `GetSequencerState` 看一眼。

插件里的入口多数是 `BlueprintCallable`，Python 能直接调：
`BeatBloomControlRigProcessor.setup_all_objects()`、`BeatBloomDrumKitProcessor.initialize_drum_kit()`、
`BeatBloomAnimationProcessor.generate_all_animation()`。
骨骼控件映射、导入导出这几套（`FBoneControlMappingUtility`、`A…::ImportRecorderInfo`）不是 UFUNCTION，
Python 调不到，所以 `MusicDollToolset` 模块里有一层 `MusicDollAssemblyTools`（13 个函数）。
这一层和 `MusicDollTools` 都标了 `AICallable`，MCP 客户端连上编辑器就能直接看见——两条路的对照见第 14 节。

## 1–2. 零件拼装与两套 rig 资产

`scripts/assemble_performer.py` 做完全部：清掉同名旧 actor → 生成乐器演员（按乐器取前缀）与子物体 → 填引用 → 加载乐器配置
→ 从两个骨骼网格各生成一套 Control Rig 资产。

要点：

- **子物体一律 `SNAP_TO_TARGET`，再把相对变换压成 0/0/1**：`attach_to_actor` 的 `KEEP_RELATIVE` 保留的是
  **相对变换**，而刚 spawn 出来的 actor 相对变换就是它的世界坐标——挂上去以后世界位置变成「父级坐标 + 自己原坐标」，
  三个子物体就都飞到父级两三公里外去了。它们的顶点已经烘焙成父级/骨空间坐标，正确做法是相对归零。
  脚本对 body / DrumKit / Stool / 两根鼓槌都在 attach 之后显式 `zero_relative()`，并在末尾**断言**每个子级的
  相对位置/旋转/缩放都是 0/0/1，不是就报错并且不保存关卡（不要只把数值打进报告就当真——上一版就是打出来 1570
  却没当回事，位置翻倍了才发现）。
- **鼓槌挂骨头，不一定要 socket**：`attach_to_actor(body, "左手首", SNAP_TO_TARGET, ...)` 直接用骨名，
  相对变换 0（导出时已经把那根骨的世界矩阵的逆乘进顶点坐标了）。Python 建不了 `SkeletalMeshSocket`，
  能挂骨头就不用绕 MCP；静态网格组件先 `set_mobility(MOVABLE)` 再 attach，否则静默失败。
- **乐器配置要真的加载**：`DrumKitConfigPath` 只是属性，配置内容得调 `LoadDrumKitConfig`；
  加载不到时 `DrumKitConfig.Components` 是 0，第 5 步会直接报「先加载配置」。
- **路径惯例**：作者机器上数据文件在 `H:/beat_bloom_rust/asset/...`。换一台没有同样盘符的机器时，
  先把文件拷过去、用本机绝对路径加载，加载完再把属性改回惯例路径——数据已经在 Actor 里序列化了，
  属性只当注释用。
- **rig 资产命名**：跟已有个乐手对齐，人物 `..._Drummer_CtrlRig`、乐器 `..._DrumKit_CtrlRig`。
  生成方式：`unreal.ControlRigBlueprintFactory.create_control_rig_from_skeletal_mesh_or_skeleton(mesh)`，
  再 `rename_asset` 到目标路径。
- 5.8 的工厂产出的是老的 `ControlRigBlueprint`（不是新的 runtime asset），与工程里现有乐手一致，图表复制才走得通。

## 3. Sequencer：一切初始化都从这里反查 rig

**插件的 rig 定位方式是「扫当前打开的序列里的 Control Rig 轨道，看绑的是哪个 Actor」**——
没有打开的序列、没有绑轨道，第 5 步之后全部报「找不到 rig」。所以这一步是硬前置。

```python
binding = unreal.MovieSceneSequenceExtensions.add_possessable(sequence, actor)
track = unreal.ControlRigSequencerLibrary.find_or_create_control_rig_track(
    world, sequence, rig.get_control_rig_class(), binding)     # 注意参数顺序
```

- 一个绑定对应一个演员；鼓手要加两条：人物骨骼（rig 根控件 `controller_root`）、鼓组（rig 根控件 `drumkit_control`）。
- 打开哪个序列：鼓手用 `/Game/我开始摇滚了`，钢琴 `/Game/双钢琴`，其余同理——用同乐器已经在演戏的那个序列，
  这样第 9 步能直接抄图，不用的绑定留着不影响。
- 保存后重开一次核对：绑定的名字应与骨骼 Actor 的 label 一致（`米娅_Body` / `米娅_DrumKit`）。

## 4–6. 初始化控件与映射变量

顺序不能换：**配置已加载 → 序列已绑 rig → 初始化控件 → 初始化乐器 → 建映射变量**。

- 演奏者控件：`assembly.setup_performer_control_rig(actor)`（内部走 `SetupAllObjects`），
  建 `base_root`→`controller_root` 一套控件，并在 rig 上加 `BoneControlPairMapping` 变量。
- 乐器控件：`assembly.initialize_instrument_control_rig(actor)`（鼓手走 `InitializeDrumKit`），
  给鼓组 rig 建每个鼓件的 `*_beat` 控件和同名 float 通道（形态键驱动就靠这些通道）。
- 映射变量：`assembly.init_bone_control_mapping(actor)`。**变量布局变化会顺带同步编译一次蓝图**
  （`FControlRigAssetHandle::CommitVariableChange` 里对老蓝图调了 `FKismetEditorUtilities::CompileBlueprint`），
  所以建完就能直接写值。手工在编辑器里做时对应「Initialize → 打开 Control Rig 编辑器 Compile → 保存」。
  如果绕开这个入口直接改蓝图变量（比如用 `BlueprintEditorLibrary` 自己加变量），记得自己补一次
  `unreal.BlueprintEditorLibrary.compile_blueprint(rig_asset)`，否则变量名在 `NewVariables` 里有、
  生成类上却找不到属性，写值会一直失败。

初始化完可以 `assembly.inspect_assembly(actor)` 看一眼：控件数（鼓手 46 个）、映射条目数、两套 rig 是否都解析到。

## 7–8. 骨骼控件映射表

映射表决定「哪个控件摆在哪个骨头的位置上」，是 IK 的前提。**不用逐行点界面，直接写变量**：

```python
pair = unreal.MusicDollBoneControlPairInfo()      # 注意不是 BoneControlPair（那是插件内部的）
pair.set_editor_property("bone_name", "左手首")
pair.set_editor_property("control_name", "H_L")
assembly.set_bone_control_mapping(actor, pairs)
assembly.sync_bone_control_mapping(actor)         # 同步 15/15 才算成
```

- 表**不看别的乐手**，看导出包里的 `rig.json` 的 `bone_control_mapping`：那是从 Blender 的约束算出来的。
  米娅这份是 15 条：`H_L,R` / `I_L,R` / `M_L,R` / `R_L,R` / `P_L,R` / `T_L,R` / `F_L,R` / `Head_Control`。
- 为什么是 15 而不是 16/14：手指 IK 的目标控件落在**末端骨的尾端**，插件只能填骨名，所以落到下一根骨的骨头
  （`左人指３_tip`）；`controller_root` 只挂在原点、不受任何约束——**它不进映射表**。
  以前把它绑到 `全ての親` 是错的：那个位置不是它的位置，同步过去整个控件体系会偏。
- 极向量、`ext_*`、`Look_At`、`Middle_Hand` 也不在表里：它们由插件摆位、或由 `.drummer` 里的记录器数据驱动。
- 同步成功的判据是**控件全局坐标 == 对应骨头的全局坐标**；脚本同步完直接读回条数，失败会报出骨名。

## 9–10. 搬图表 + 按 rig.json 复现约束

**先选对源图表：去工程里找同一种乐器的其它演奏者，别借别种乐器的图。**

同乐器的图表已经把这个乐器需要的链路都搭好了（古筝：手/手指/头 + 腿 IK + 弦控件；鼓：鼓槌骨），
控件命名也是这套乐器的命名，抄过来只需要按 `rig.json` 校正链骨与权重。借别种乐器的图（例如拿钢琴的
身体图给古筝用）会缺该乐器特有的链路——钢琴图表没有腿 IK，而古筝是坐着弹的，腿就会一直站着。

找法：**在 `/Game/BigCollection` 里按演员标签的乐器前缀认人**——同名乐器共用同一个前缀
（`KR_` 钢琴、`SF_` 提琴、`BP_` 手风琴、`BB_` 鼓、`ZD_` 古筝…，完整对照表见开头），前缀相同的演员就是同乐器演奏者；点开它的
`Body` 子物体，找到它绑定的 Control Rig。逐个看 `get_default_model().get_nodes()` 里有没有该乐器应有的节点：
腿的 `BlenderStyleIK` / `IKTwoBone`、手指与上半身的 `ArcDistributedIK`、乐器件的 `SetTransform`；
再和 `rig.json` 的 `ik_chains` 数量对账。工程里有多个同乐器 rig 时，选骨架骨名集合与目标最接近的那份
（同是 MMD 骨架的直接可用）。

界面上是「选中源 rig 的所有节点 → 复制 → 粘到新 rig → 逐个改骨骼名」。脚本走同一条路的文本形态：

```python
text = source.get_controller().export_nodes_to_text(node_names, True)     # 整张图导出
target.get_controller().import_nodes_from_text(text, True)                # 整段导入
```

**只换名字是不够的**——源乐手的链长、极向量、旋转权重会跟着抄过来，IK 解出来就是错的。
`build_control_rig.py` 把过程拆成两步，第二步的判据全部来自 `rig.json`：

1. `MODE="copy"`：导进来 + 翻译骨骼名（`手首_L → 左手首`、`人指先_L → 左人指３_tip` 这类）。
   翻译不出来的（目标没有这根骨）留着，下一步处理。
2. `MODE="reconcile"`：逐类节点按 rig.json 改：

   | 节点 | 按 rig.json 改什么 | 米娅实测 |
   |---|---|---|
   | `ArcDistributedIK`（手指 / 上半身） | `Items` 引脚 = Blender 链 + 末端骨的下一根 | 手指 `指１,指２,指３,指３_tip`（4 根）；上半身 `上半身,上半身2,首,頭`（4 根，去掉模板里的 `腰`、`上半身3`） |
   | `BlenderStyleIK`（手臂） | `EndBone` = 手腕、`ChainLength` = 3（手首 + MCH_ひじ + MCH_腕） | `左手首` / 3 |
   | `IKTwoBone`（腿） | 骨骼 A/B/C = `足D/ひざD/足首D`、`End Ctrl` = F_L/R、极向量 = F_pole | 保持模板，本来就对 |
   | `CopyRotation`（分轴扭转） | 目标骨、源骨、轴、权重、空间全按 Blender 的 20 条 | 20 个节点，权重逐个对上（0.069 ~ 1.000） |

   三个坑，都在这一轮踩过：

   - **折叠节点里的清单改不动**：`Items` 从 `CollapseNode.Value` 连过来，写折叠节点的引脚默认值不会生效。
     正确做法是 `break_link` 断开，再把数组直接写在 `Items` 引脚上；断开后折叠节点成了孤儿，删掉（连同内部图）。
   - **删折叠节点会把它的内部常量内联回主图**，名字撞上原来喂 `Apply Float Channels To Curves` 的那个
     `ItemArray`，通道清单被骨骼清单顶掉（表情/眨眼就不动了）。删完必须把通道清单重置回
     `((Type=Control,Name="なごみ"))`。
   - **`add_link` 会顶掉同一根引脚的旧出边**：补第 13–20 个 CopyRotation 时把原来那段接断了，
     12 个节点变成孤儿。补完要**按语义重排整段**：`序列.E → 腿 IK → 20 个 CopyRotation`，再逐个确认
     每个节点都有入边。
3. 删掉目标没有的骨对应的节点：源乐手有 `stick_L/R` 骨头（鼓槌挂骨头），米娅的鼓槌是独立 Actor，
   模板里两个 `SetTransform` 会把**手腕**当鼓槌骨写——必须删掉这两个节点和喂它的 `GetTransform`，
   否则 IK 解完又被覆盖。

鼓组（第 10 步）结构很小（3 个节点）：`向前解析` → `Apply Float Channels To Curves`，
通道清单在 `常量 RigElementKey` 节点的 `Value` 引脚里，换成新鼓组自己的 `_beat` 控件（米娅 11 个）：

```python
value = "(" + ",".join('(Type=Control,Name="%s")' % name for name in beat_channels) + ")"
```

最后两个 rig 都 `compile_blueprint` + `save_asset`；`MODE="verify"` 只读对账，不写任何东西。

## 11. 数据文件

| 文件 | 内容 | 注意 |
|---|---|---|
| `<角色>_blender.drumkit` | 鼓件定义（name/components/limbs/special_actions） | 鼓件配置**可共享**：米娅和辛焱用同一套鼓组，文件里 `name` 写着「辛焱」是正常的，不要改 |
| `<角色>_unreal.drummer` | 各鼓件/状态下的记录器位姿（UE 坐标） | 由 Blender 侧 `export_drummer(..., for_unreal=True)` 生成；插件导入时**不做坐标换算**，给错版本位姿会整个歪掉 |
| `<角色>_<曲子>.beatbloom` | 动画数据的索引 | 只有两个字段：`animation_path`、`shape_key_animation_path`，都是**绝对路径** |
| `*.animation` | 真正的关键帧数据（人物 + 形态键） | 换机器时这两个文件要一起拷，否则生成动画时读不到数据、序列里一个键都不会有 |

**生成 Unreal 版的演奏者数据（Blender 侧）**：

```python
from music_doll_blender.beat_bloom.io import export_drummer
export_drummer(out_path, skeleton_object, drumkit_dict, for_unreal=True)
```

界面上对应「MusicDoll 面板 → 导出到 Unreal」那个按钮；`.blend` 里骨架的 `beat_bloom_state_data`
就是被导出的状态数据，所以只要那个模型装好了鼓组控件并记过状态，就能直接现导（`scripts/export_drummer_unreal.py`）。

`is_unreal` 的含义：位置 Y 取反、旋转取反射共轭。Rust 侧生成动画时也靠这个标志判断左右关系。

## 12. 生成动画（第 11–12 步的落地）

```python
assembly.import_performer_data(actor, drummer_path)          # 导入记录器位姿
actor.set_editor_property("animation_file_path", beatbloom)  # 动画数据索引
unreal.BeatBloomAnimationProcessor.generate_all_animation(actor)
```

走 MCP 时对应的工具是 `MusicDollTools.GenerateAllAnimation`（按演奏者类型自动分派，并把生成期间的
插件日志挑过之后一起带回）；Python 里直接调 processor 更省事，不用解返回结构体。两者是同一份实现。

判成功的办法：Control Rig 段落里的参数/通道/键数。米娅实测（猪猪侠那首，27 700 帧）：

| 绑定 | 参数 | 通道 | 键 |
|---|---|---|---|
| 米娅_Body | 46 | 406 | 62 490 |
| 米娅_DrumKit | 12 | 20 | 5 258 |
| 夜兰_drummer（对照） | 50 | 406 | 80 797 |

数键用 `section.get_parameter_names()` / `section.get_all_channels()` + `channel.get_num_keys()`
（`get_all_keyed_channels` 在 Python 里没有暴露）。

## 13. 无头工作流（装配不需要看画面时优先走这条）

装配、建 rig、绑序列、搬图表、生成动画都不需要视口。编辑器有三种跑法，按需要选：

| 跑法 | 什么时候用 | 代价 |
|---|---|---|
| `-nullrhi` | 纯资产 / 序列 / 图表 / 生成动画 | 没有画面、没有截图；对人不可用 |
| `-RenderOffScreen` | 需要截图或 MRQ，但不想占桌面 | 仍然用显卡，资源占用与普通窗口接近 |
| 普通窗口 | 作者本人目检、调手感 | 占桌面，要人盯着 |

原则：

1. 装配阶段一律 `-nullrhi`，快、省显存。**无头模式对人不可用：无头工作一结束，agent 自己按 PID 关掉编辑器**
   （`taskkill /PID <pid> /F`），确认进程列表里没有 `UnrealEditor.exe`，再让作者用普通窗口打开。
   不要留给作者关，也不要问——他登录的会话和编辑器不是同一个进程，看不到也关不掉。
2. 同一个工程同时只能开一个编辑器；换模式先关旧的。两个编辑器抢同一份资产和日志，排查时全是噪声。
3. 停编辑器只按 PID 杀，不要按进程名全杀——作者可能自己开着一份。
4. 从没有交互桌面的会话（SSH、服务会话）启动时，图形模式可能看不见甚至起不来，无头模式不受影响；
   但无头进程也要**脱离启动它的 shell**（计划任务、WMI `Win32_Process::Create` 等），
   否则 shell 退出会把编辑器一起带走。
5. 这套流程不要求编辑器在另一台机器上：同一台机器、同一个工程也能这样跑。
   脚本里的盘符和路径按实际工程改，不要写死。

作业投递（可选，但强烈建议）：编辑器启动时跑一个很小的轮询器，盯任务目录里的 `*.py`，
执行完把结果写成 `out/<脚本名>.json`；客户端把脚本传进去、等结果。脚本最后必须写 `result = {...}`，
轮询器只回这一个变量。没有投递器时，同样的脚本在编辑器 Python 控制台或 `-ExecutePythonScript=` 里一样能跑。

**每步都要保存**：导入、改材质、建 rig、绑序列、生成动画，每一步结束都 `save_asset` / `save_current_level`。
中间崩了不至于从头再来。

### 插件二进制的部署（只有改过 C++ 才需要）

改过插件源码后，在本机编译，把 `UnrealEditor-MusicDoll*.dll` 与 `UnrealEditor-KeyRipple.dll` 成套拷到
运行环境同名目录（编辑器必须先关，否则 DLL 被占用）。**DLL 必须成套**：只换一部分会让类布局不一致，
读出来的数字会变成垃圾（踩过：只换一半，`RecorderTransforms.Num()` 读出 -257）。动手前先比对两边
关键头文件的哈希，确认同版；不同版就把整套插件 DLL 一起拷。

编译时注意内存：UE 编辑器 5~6 GB + UBT 3.5 GB 在 16 GB 的机器上就会触发内存杀进程。
编译前把 Blender、浏览器、达芬奇这类吃内存的进程关掉；失败先看日志里有没有
`Low on memory ... Kill threshold`。

## 13b. 乐器专属装配流程

通用步骤（导入、建 rig、绑序列、映射、生成）都在本文件；每种乐器自己的差异单独成文，按乐器查：

| 乐器 | 文档 | 说明 |
|---|---|---|
| KeyRipple（钢琴） | [references/keyripple.md](references/keyripple.md) | 琴键形态键、三节点琴键图表、身体图表跨骨架搬用、`MAT_Key_n` 共享材质 |
| StringFlow（小提琴） | [references/stringflow.md](references/stringflow.md) | 琴弓骨 `bow` 与 AimConstraint、17 条扭转、无腿 IK 的复制旋转入口、`.violinist`/`.string_flow` 数据与生成 |

以后新增乐器（StringFlow / ZhengDrift / BeatBloom / FretDance / BellowsPulse / HarpGlide …）同样在
`references/` 下落一份，不往本文件里塞。

## 14. 工具集：MCP 与 Python 两条路

插件里有一个独立的 Editor 模块 `MusicDollToolset`，把界面上点的事包成两套工具集。
**同一份实现、两种调法**：MCP 客户端从工具清单里直接看见并调用，Python 里当静态类调。
两条路返回的结构体一样，判据也一样。

| 工具集 | 工具数 | 管什么 |
|---|---|---|
| `MusicDollToolset.MusicDollTools` | 14 | 查演奏者、换数据文件、生成动画 |
| `MusicDollToolset.MusicDollAssemblyTools` | 13 | 装配：引用、配置、两套 rig、映射表、导入导出、体检 |

### 怎么发现（MCP 侧）

工具不是写在哪份清单文件里，是 `UFUNCTION(meta = (AICallable))` 被引擎抽出来的，**不需要事先读文档**：

1. 编辑器起 MCP 服务（工程配置 `ModelContextProtocolSettings`：`bAutoStartServer=True`、
   `ServerPortNumber=8000`、`ServerUrlPath=/mcp`）；
2. 客户端连 `http://127.0.0.1:8000/mcp`，列工具集（DSH 里是 `list_toolsets` / `describe_toolset`）；
3. 工具全名 = 工具集名 + 函数名，如 `MusicDollToolset.MusicDollTools.GenerateAllAnimation`。
   引擎自带的工具集是另一种风格（`editor_toolset.toolsets.skeletal_mesh.SkeletalMeshTools`），
   名字由注册时决定，**以 `list_toolsets` 实际返回的为准**，别照抄另一种风格去拼；
4. 函数上方的 `/** */` 注释就是工具描述，`describe_toolset` 给的参数表来自函数签名。

同一台机器上的 MCP 调用长什么样，可以看 `scripts/add_sockets.mjs`（`ue.call(工具集, 工具名, 参数)`）。

服务只在编辑器进程里，编辑器没开就连不上；**改 C++ 加了新工具要重启编辑器**（新 UFUNCTION 不走 Live Coding）。

引擎有个小毛病：带默认值的参数也会被列进 `required`，所以 `generateAllAnimation` 的 `sequencePath`
要显式传，不用就给空字符串。

### 怎么调（Python 侧）

```python
assembly = unreal.MusicDollAssemblyTools       # 或 unreal.MusicDollTools
state = assembly.inspect_assembly(performer)
```

结构体字段在 Python 里去掉 `b` 前缀（`bSuccess` → `success`、`bSequencerOpen` → `sequencer_open`），
函数名是 snake_case。`unreal.MusicDollAssemblyTools` 报 `AttributeError` 时先排除拼写，再按
「模块没加载」查——见第 17 节第 37 条。

### 各步用哪个

下表省略 `MusicDollToolset.` 前缀，`AssemblyTools.` = `MusicDollAssemblyTools.`：

| 步骤 | 工具 | 说明 |
|---|---|---|
| 开干前 | `MusicDollTools.ListPerformers`、`GetPerformerInfo` | 列出所有演奏者、数据文件、能不能生成；`RefPath` 就是后面 Performer 参数，`GetPerformerInfo` 用来写后核对 |
| 第 3 步 | `MusicDollTools.GetSequencerState` | 确认目标序列开着；没开后面全失败 |
| 第 1–2 步 | `AssemblyTools.SetPerformerReferences`、`LoadPerformerConfig` | 两个骨骼引用、乐器配置（配置入口目前只接鼓手） |
| 第 5–6 步 | `AssemblyTools.SetupPerformerControlRig`、`InitializeInstrumentControlRig`、`InitBoneControlMapping` | 与脚本里的 snake_case 同名 |
| 第 7–8 步 | `AssemblyTools.GetBoneControlMapping`、`SetBoneControlMapping`、`SyncBoneControlMapping` | 整表读写；同步 15/15 才算成 |
| 每步之后 | `AssemblyTools.InspectAssembly` | 引用、配置数、两套 rig、映射条数一次看全 |
| 第 11 步（导入位姿） | `AssemblyTools.ImportPerformerData` | 只接鼓手；提琴用 Actor 自己的 `import_recorder_info()`，**那个不是 AICallable，MCP 侧没有入口** |
| 第 12 步（换数据文件） | `MusicDollTools.SetAnimationFile` | 写入后读回、查文件在不在、字段认不认、子文件缺哪些 |
| 第 12 步（生成） | `MusicDollTools.GenerateAllAnimation` | 按乐器自动分派；不确定演奏者是什么乐器就用它 |
| 导出位姿 | `AssemblyTools.ExportPerformerData` | 写文件，`bToBlender` 选坐标系 |
| 出问题 | `AssemblyTools.ScanRigElementScales`、`RepairRigControlScales` | 控件局部缩放含 0 会把子控件压成线、映射落不到骨骼；先扫再修 |

按乐器的生成入口：`GenerateKeyRippleAnimation` / `GenerateStringFlowAnimation` /
`GenerateFretDanceAnimation` / `GenerateBeatBloomAnimation` / `GenerateZhengDriftAnimation` /
`GenerateHarpGlideAnimation` / `GenerateWindRiseAnimation` / `GenerateBellowsPulseAnimation` /
`GenerateSingerAnimation`。吹管与手风琴的入口要显式收产物清单路径，歌手收口型文件。

### 成没成看哪几个字段

- `FMusicDollGenerateResult`：`success`（入口调过且没有 Error 日志）、`entryPoint`、`tracksBefore/After`、
  `errorCount`、`messages`、`log`。**失败先看 `log`**——插件把原因都打在里面，并已挑过（Error 全带、过程日志只留首尾）。
- `FMusicDollAssemblyResult`：`success` / `affectedCount` / `failedCount` / `messages`。
- `FMusicDollPerformerInfo`：`instrumentKind`、`animationFile`、`animationFileExists`、`refPath`。

> 逐个工具的说明见插件里的 `Documentation/AI控制Unreal_MusicDoll工具集.md`；名字与参数以
> `MusicDollTools.h` / `MusicDollAssemblyTools.h` 为准——那份文档和 `Saved/MusicDollToolsSchema.json`
> 都是某次导出的快照，会落后于源码。

## 15. 验收清单

`scripts/verify_performer.py` 一次读全，并把 `rig.json` 里的每条约束和图里的节点对账：

| 检查 | 期望（米娅实测） |
|---|---|
| 关卡树 | `BB_米娅`（鼓手；别的乐器换成 `BP_` / `KR_` 等）下挂 Body / DrumKit / Stool；**每个子级的相对位置/旋转/缩放都是 0/0/1**（不是"看起来在父级旁边"）；两根鼓槌挂在 `左手首/右手首` 骨上、相对变换 0/0/0；这一组全在 Outliner 的 `players` 目录下 |
| 引用 | `SkeletalMeshActor` = 米娅_Body，`DrumKit` = 米娅_DrumKit，配置 10 个鼓件、165 个记录器 |
| 网格 | body 30 个形态键、32 个材质；鼓组 11 个形态键、5 个材质；鼓槌/凳子静态网格 |
| 演奏者 rig | 651 骨头 / 46 控件 / 30 曲线 / 77 节点；变量 `BoneControlPairMapping` 存在 |
| 控件缩放 | `AssemblyTools.ScanRigElementScales` 扫不出「局部缩放含 0 分量」的控件（若报出来，先 `RepairRigControlScales` 修再重做映射） |
| 映射表 | **15 条**（不含 `controller_root`）；同步 15/15、失败 0；`H_L` 控件全局坐标 == `左手首` 骨头全局坐标 |
| IK 链 | 15 条全对上：10 条手指/上半身（`Items` 逐骨相同）、2 条手臂（`EndBone=手首` / `ChainLength=3`）、2 条腿（`足D/ひざD/足首D` + `End Ctrl=F`） |
| 分轴扭转 | 20 个 `CopyRotation` 节点，目标骨与权重逐条等于 Blender 的 `MD_Twist_*`（±0.0001），**全部在执行链上** |
| 通道清单 | `Apply Float Channels To Curves` 的输入是 `((Type=Control,Name="なごみ"))`，不是骨骼清单 |
| 鼓组 rig | 2 骨头 / 12 控件 / 11 `_beat` 曲线 / 3 节点；常量节点清单是米娅自己的 11 个通道 |
| 序列 | `我开始摇滚了` 里有 `米娅_Body`、`米娅_DrumKit` 两个绑定，各有一条 Control Rig 轨道 |
| 图表骨骼引用 | 没有任何指向不存在骨头的引用（只剩 `None` 占位） |
| 生成结果 | 米娅_Body 62 490 键、米娅_DrumKit 5 258 键（量级与夜兰同曲对照） |

**能读到的都只是「结构对了」**：控件摆没摆对、手指 IK 好不好用、鼓组形变是否跟着敲、动画好不好看，
要进编辑器看、要播一遍——这一步由作者本人做。

> 结构对账过了、进编辑器一看还是不动的，别再猜：往下走 15b，用数值把缺口找出来。

## 15b. 姿态对账：两边同一份控件数据，比骨骼

结构对账只能证明「图里的引用都指向存在的骨头」。判断「到底组装成没成」只有一个硬标准：
**把同一条基准姿势在 Blender 与 Unreal 里各套一遍，再比骨骼关节落在哪**。
控件是中间产物，不要求两边一致；要求的是同一份控件数据喂进去之后，骨骼落到同一个位置。

### 基准姿势从哪来

演奏者数据里本来就存着它（`.accordion` 的 `bellows_pulse_state_data`：`reference_hand` 的 low/high、
`pivots` 的 closed/open）。两边都从**同一个 `.blend`** 读，不要在 Unreal 里手工摆一个「差不多」的姿势。

### Blender 侧（`scripts/dump_pose_blender.py`）

1. 把记录里的局部变换写到对应控件上（`reference_hand`、`pivots`），只动这些控件，其余保持文件里的状态；
2. 导出每根骨的「世界头部位置 + 到每个子骨的方向单位向量」；
3. 导出**每个控件**的局部变换与世界变换（已换算成 Unreal 坐标：位置 `[x,−y,z]`、四元数 `(−x,y,−z,w)`）。

只比「关节位置 + 骨→子骨方向」是为了绕开轴向约定：Blender 的骨骼 Y 轴沿骨，Unreal 导入时换过轴，
比原始朝向会凭空多出一大片假偏差，把真正的问题淹掉。

### Unreal 侧（`scripts/verify_pose_ue.py`）

不要走 Sequencer——无头模式下 `open_level_sequence` 读不回时间轴，`set_current_time` 一直是 0。
直接离线求值：

```python
instance = unreal.new_object(rig.generated_class(), outer=body)  # rig 是演奏者 rig 的蓝图类
hierarchy = instance.get_hierarchy()
instance.execute("Construction")      # 建骨架 + 控件 + 初始变换
# ...把同一份控件局部变换写进 hierarchy...
instance.execute("Forwards Solve")    # ← 事件名带空格，不是 "Update"
```

**事件名必须是 `"Forwards Solve"`**。`"Update"` 不会求解，读完还是初始姿态——现象是「Unreal 完全不响应控件」，
很容易误判成节点没连上。可用的名字问 `instance.get_supported_events()`，别猜。

写控件用 `set_local_transform(key, transform, bInitial, bAffectChildren, bSetupUndo, bForce)` 六参形式，
局部变换按「父控件当前世界变换的逆」算，父级不存在时用 `get_parent_transform`。

**只写 current（`bInitial=False`），不要顺手把初始变换一起写。** 手臂的 `IKTwoBone` 之类的节点会读
目标/极向量控件的初始变换当参考；把基准姿势同时写进初始值，解算出来的就是另一套手臂构型
（这次实测：一起写，手指偏 43 cm；只写 current，全部回到 1 cm 内）。

### 比对（`scripts/compare_pose.py`）

一次给四组数：位置误差的最大/平均/中位数、方向误差（度）、按骨族分组的清单、关键骨对照表。

判读经验：

| 现象 | 结论 |
|---|---|
| 平均 < 0.2 cm、中位数 < 1 mm | 装配正确，剩下的是解算器取舍 |
| 某一**骨族整族**偏 10 cm 以上（如全部 `袖*`、全部 `手捩*`） | 那一族的驱动链整条漏了，不是权重或精度问题 |
| 只偏一侧（左对右错） | 左右两条链的节点参数不同构，去逐字段对比 |
| 中位数很小、平均被少数几根拉高 | 看那几根是不是 `tip`、`_shadow_*` 这类无蒙皮的辅助骨，是就可以不算 |

顺手把「蒙皮权重」当优先级：同一根骨偏 28 cm，如果它带 1537 个顶点就是画面问题，如果 0 个顶点可以放后面。

### 一次实测（米提亚 / 手风琴，831 骨，风箱闭合 + 双手低位）

| 阶段 | 平均 | 中位数 | 最差（有意义的） |
|---|---|---|---|
| 修前（照抄瓦列里的 rig） | 4.24 cm | 0.001 cm | 右手捩 14 cm、右袖 28.7 cm、手指 40 cm 以上 |
| 换掉风箱轴点极性 + 修映射 + 修极向量初值 | 0.348 cm | 0.001 cm | 右袖 28.7 cm（还在） |
| 把右臂 IK 的链改成 `MCH_右腕/MCH_右ひじ/右手首` | **0.160 cm** | 0.001 cm | 绑带 3.56 cm、手指 2.94 cm |
| 带子加 4 控制（采样曲线） | 0.165 cm | 0.001 cm | 绑带 3.81 cm（闭合）／4.14 cm（打开） |
| 4 控制，第 3 个换成 `hand_back` | 0.160 cm | 0.001 cm | 绑带 3.70 cm（闭合）／5.10 cm（打开） |
| 5 控制（`00/03/06/hand_back/18`） | **0.156 / 0.150 cm** | 0.001 cm | 绑带 **3.43 cm（闭合）／3.55 cm（打开）** |

最后一行是交付状态：带子跟着手走（`hand_back`），同时两端的平段由 `left_belt_03_ctrl` 压住，
所以闭合、打开两个极端都比「不做」更接近 Blender。

带子那一族剩下的 3.4 cm 是解算器差异不是接线问题（见第 48 条）：Blender 的 Spline IK 本身
只"大致顺着"曲线（静止 3.5 cm、闭合 5.9 cm 偏差），换哪种贴曲线的实现都不会更接近。

`tip` 偏 33 cm 一直不变：它没有顶点权重，不算失败。

**遇到「某族骨整族偏」先去看同类演奏者的 rig**，不要先怀疑精度：这次右袖偏 28.7 cm 而左袖只偏 1.35 cm，
一查就发现左臂的 `IKTwoBone` 用的是 `MCH_左腕/MCH_左ひじ/左手首`、右臂却用了 `右腕/右ひじ/右手首`。
`/Game` 下 75 个 Control Rig 里，同类 MMD 模型（米娅钢琴、芙宁娜）的手臂链都是走 `MCH_*` 的，
把它们当参照物比盯着代码猜快得多。

**归因顺序也值得记**：先把「输入」（控件摆在哪）核完，再动图形。这次顺序是
① 看控件位置差多少（54 个里只有 10 个极向量控件超 0.5 cm）→ ② 看是哪一族骨整族偏 →
③ 只改被证实错的那一个字段。中途有一次为了压数字把控件整体按 Blender 重摆，反而把右手翻到背后，
回退成「映射到骨头」的布局才恢复——**控件初值不是装饰，IK 节点会读它**。

## 16. 脚本

| 脚本 | 对应步骤 | 说明 |
|---|---|---|
| `import_fbx.py` | 0 | 读 `manifest.json` 导网格（骨骼/静态按清单）、导贴图、把材质接到 `M_mmd` 并设 `diffuse` |
| `assemble_performer.py` | 1–2 | 生成/重建乐器演员一组、填引用、按 `performer` 段找数据文件、加载配置、生成两套 rig |
| `bind_in_sequencer.py` | 3 | 加绑定 + 建 Control Rig 轨道 |
| `setup_control_rig.py` | 5–6 | 初始化演奏者控件、乐器控件、映射变量（含自动编译） |
| `fill_bone_mapping.py` | 7–8 | 按 `rig.json` 写表 → 同步；`controller_root` 不在表里 |
| `build_control_rig.py` | 9–10 | `MODE=copy` 搬图表 → `MODE=reconcile` 按 rig.json 复现约束（链/权重/删多余节点/通道清单） → `MODE=verify` 只读对账 |
| `import_and_generate.py` | 11–12 | 导入演奏者数据 → 生成动画 → 量键数 |
| `export_drummer_unreal.py` | 前置（Blender） | 从 `.blend` 导出 `is_unreal=true` 的 `.drummer` |
| `verify_performer.py` | 验收 | 一次读全上面那张表，逐条对账 |
| `dump_pose_blender.py` | 验收（15b） | Blender 侧：把基准姿势写到控件上，导出骨骼关节、骨→子骨方向、全部控件的局部/世界变换（Unreal 坐标） |
| `verify_pose_ue.py` | 验收（15b） | Unreal 侧：离线造 rig 实例 → `Construction` → 写同一份控件局部变换 → `Forwards Solve` → 导出同样结构的数据 |
| `compare_pose.py` | 验收（15b） | 两个 dump 一对比：位置/方向误差、按骨族分组、控件输入差异 |
| `ue_job.ps1` | 运行 | 投递到常驻编辑器（本机或另一台机器都行）并取回结果 JSON |
| `launch_editor_visible.ps1` | 运行 | 用计划任务 `/it` 把编辑器起在作者的交互会话里（这样他才看得见） |
| （钢琴） | — | 没有钢琴一键脚本；按 [references/keyripple.md](references/keyripple.md) 的步骤，用 `import_fbx`、`bind_in_sequencer` 和自定义小脚本组合，每步保存 |
| `copy_control_rig_graphs.py` / `build_player.py` / `add_sockets.mjs` | 旧脚本 | 被 `build_control_rig.py` / `assemble_performer.py` 取代，留作对照 |

所有脚本顶部都有 `CONFIG`，角色名、资产路径、序列路径、模板乐手都在那里改。

## 17. 踩过的坑

1. **没有打开的序列 → 所有初始化都失败**：插件的 rig 定位靠扫描当前序列的 Control Rig 轨道，报错只会说「找不到 rig」。
2. **初始化后不编译就写映射变量 → 写不进去**：变量在蓝图上是「加了但没编译成属性」。工具集的 `InitBoneControlMapping`
   现在会同步编译；绕开它自己加变量时要自己补 `compile_blueprint`。
3. **结构体字段名在 Python 里是去掉 `b` 前缀的**：`bSuccess` → `success`、`bSequencerOpen` → `sequencer_open`。
   按 UE 里的原名取会抛 `has no attribute`，用 `getattr` 兜两种写法再判。
4. **改骨骼名要在导入前的图表文本里做**：导入后按引脚改，折叠图里的 `Return` 节点路径在控制器里找不到
   （报 `Cannot find pin`）；文本替换能覆盖全部节点，替换完再导入。
5. **`BoneControlPair`（插件内部结构）≠ `MusicDollBoneControlPairInfo`（工具集入参）**：传错类型报 `Cannot nativize`。
6. **鼓组的通道清单是「源乐手」的**：只抄节点不改清单，形变静默不动。
7. **辛焱的 rig 不在「我开始摇滚了」里**（只有夜兰在）：想抄模板先确认目标序列里到底绑着谁。
8. **数据文件路径跨机器失效**（没有同样的盘符）：拷过去加载完再把属性改回惯例路径；
   `.beatbloom` 里的两个 `.animation` 路径也要一并处理，否则生成动画静默产出 0 个键。
9. **DLL 不能跨源码版本混装**：只换部分插件 DLL，类布局不一致会长出垃圾数字（-257 条记录器）。成套拷。
10. **子级变换要按相对变换判断**：`get_actor_location()` 是世界坐标，挂在父级下面时一定等于父级，
    看起来"没归零"其实是读错了对象。
11. **形态键 fbx 被当静态网格导**：没有蒙皮数据时形态键静默丢失，导入后一定要数 `morph_targets`。
12. **socket 会随重导人物网格一起消失**：重导后要重建 socket，否则鼓槌挂在空名字上（attach 仍返回 True）。
13. **`StaticMesh.materials` 在 Python 里 protected**：读材质槽要从 SkeletalMesh 读。
14. **编辑器必须 `-nullrhi` 才能在无桌面会话里跑**：否则初始化 D3D 交换链直接 Fatal；代价是没有视口截图。
15. **折叠节点里的数组改不动**：`Items` 是从 `CollapseNode.Value` 连进来的，写折叠节点的引脚默认值不生效；
    要 `break_link` 之后把数组写回 `Items` 引脚本身。
16. **删折叠节点会把内部常量内联回主图**：名字撞上喂 `Apply Float Channels To Curves` 的 `ItemArray`，
    通道清单被骨骼清单顶掉——表情/眨眼静默不动。删完必须重置通道清单。
17. **`add_link` 会顶掉同一根引脚的旧出边**：补节点时把原来那一段接断，节点还在但永远不执行。
    补完要按语义重排整段并逐个确认「每个节点都有入边」。
18. **给 `AssetImportTask` 设 `FbxImportUI` 会丢形态键**：实测同一份 fbx，默认 task 导进来 30 个形态键，
    设了 `import_as_skeletal/mesh_type_to_import` 之后变成 0 个。默认 task 先试，数不够再强制骨骼网格。
19. **`KEEP_RELATIVE` 不是"保持世界位置"**：它保持的是相对变换，而新 spawn 的 actor 相对变换等于世界坐标，
    挂到父级后会再叠一次父级位置（米娅那次三个子物体都偏了 1570）。挂子物体用 `SNAP_TO_TARGET`，
    然后断言相对变换是 0/0/1。
20. **清理只删演奏者自己的目录**：被多个演奏者共用的公共资产目录（公共材质等），删掉会让其它演奏者一起坏。
    误删后的恢复：从另一份同版本工程的同一路径把原始 `.uasset` 拷回，重载关卡即可——运行时材质实例的
    父级会随关卡重载重新解析，不用手动重连。具体到钢琴的 `MAT_Key_*` 见
    [references/keyripple.md](references/keyripple.md)。
21. **逐个资产保存会生成缩略图**：在带渲染的编辑器里连续保存几十个材质，缩略图渲染会把显存吃满，
    12 GB 卡上实测触发 D3D `E_OUTOFMEMORY` 卡死。无头模式没有这个问题；有渲染时改成最后统一保存，
    或分小批。
22. **静态网格子物体 attach 前要先 `set_mobility(MOVABLE)`**：否则 `attach_to_actor` 静默返回 False，
    相对位置也归不了零（骨骼网格子物体不受影响）。
23. **跨骨架搬图表，骨名替换要全局**：只替换 `Name=\"...\"` 形式会漏掉裸的 `DefaultValue=\"骨名\"`，
    链里的骨仍然指向旧骨架。按旧名在整个文本里替换，再导入。
24. **无头编辑器进程要脱离启动会话**：从 shell 直接 `Start-Process` 起的编辑器，可能随父进程退出被一起杀掉；
    用计划任务或 WMI `Win32_Process::Create` 起，确认 PID 后再说它活着。
25. **`ImportPerformerData` 只接了鼓手**：对 StringFlow 调用会返回「只有鼓手接了这个入口」。
    提琴用 Actor 自己的 `import_recorder_info(path)`（同样是 `is_unreal=true` 的那份）。
26. **形态键导入开关在 `skeletal_mesh_import_data` 上**：`FbxImportUI` 没有
    `import_morph_targets` 字段；不设它，形态键 fbx 导进来 `morph_targets = 0`，不报错。
27. **图表重试会撞事件名**：目标 rig 已有图时再 `import_nodes_from_text` 报
    `An event named Forwards Solve already exists`，`remove_node` 清不掉事件。要重来就删 rig 重建，
    别在原图上清节点（半途失败会留下半张图）。
28. **覆盖 `PACKAGE_DIR` 后要重拼 `RIG_SPEC_PATH`**：脚本顶部的 `RIG_SPEC_PATH` 是导入时算的，
    不重拼就还在读上一个乐器（鼓手）的 `rig.json`——手指 IK 全按错的控制名跳过，扭转也会多算。
29. **没有腿 IK 的图表，复制旋转入口不是 `Sequence.E`**：提琴图里入口是 `Sequence.H`。
    照鼓手的 `E → 腿 → CopyRotation` 重排会把入口留空，第一条 CopyRotation 变孤儿。
30. **源图会比 `rig.json` 多几条 CopyRotation**：琴有 `左手捩3/2`，米娅没有。不按
    `rig.json` 删掉就是留着别人的扭转权重；删完要重排整段并确认每条都有入边。
31. **`InspectAssembly` 对 StringFlow 的 instrument rig 是假信息**：它会报成演奏者 rig（60 控件），
    工具集内部是按鼓手的属性反查的。真正的乐器初始化看 strings 绑定上的轨道（84 控件）。
32. **生成完要把播放范围扩到段落末尾**：Control Rig 段落的 `end` 是显示帧（60 fps），
    提琴数据到 22757，而序列原来只有 9600；不扩就只播前 160 秒。没有 `has_end_frame()` 的段落跳过。
33. **提琴动画数据有 `_blender` / `_unreal` 两份，不能混用**：`_blender` 是给 Blender 骨架算的
    局部值（首帧 `H_L` 约 `(0.19, 0.02, 0.33)`），`_unreal` 是 UE 坐标的绝对值
    （约 `(17.18, 35.28, 137.36)`）。拿 Blender 版喂 UE，手会缩在脚边。没有 Unreal 版就用
    Unreal 角色重跑 CLI（`--avatar ..._unreal.violinist --mode all`），生成后抽查第一帧数值量级。
34. **父级修复后的 `.blend` 可能把单位改成 0.1**：导出闸门要 0.01，否则整只模型放大 10 倍。
    在**导出的工作副本**上改回 0.01，不要改作者的源文件；几何本身不用再缩放。
35. **`.violinist` 的 recorder 值可能是「局部值」而不是世界值**：修过父级之后，
    `H_L/HP_L/Bow` 会按 `controller_root` 的逆、`H_R/右手` 按 `Bow_Controller` 的逆导出。
    UE 的 `ImportRecorderInfo` 走 `SetControlLocalTransform`，局部值才是对的；不要拿它和
    Blender 控件的世界坐标硬比。判据是生成后 `H_L.Location` 的首键等于源 JSON 的局部 X，
    且 `H_L` 的父控件是 `controller_root`、`H_R` 的父控件是 `Bow_Controller`。
36. **控件局部缩放含 0 分量，映射看起来全对、控件却落不到骨骼上**：父级缩放为 0 时，子控件的位移
    会被乘成 0，不管 `SyncBoneControlMapping` 算出什么 local 都白算。先用
    `AssemblyTools.ScanRigElementScales`（只读，默认从 `/Game` 扫）列出受影响的 rig 与坏控件，
    再用 `RepairRigControlScales(rig_path)` 把局部缩放归一成 1（位置与旋转不动），然后重做映射。
37. **`unreal.MusicDollAssemblyTools` 报 `AttributeError`**：先排除拼写，再按「模块没加载」查。工具集是独立的
    Editor 模块（`Type=Editor`、`PostEngineInit`、依赖引擎插件 `ToolsetRegistry`）；
    类不存在时先确认 `UnrealEditor-MusicDollToolset.dll` 编出来、且在运行环境里（第 13 节的成套规则同样适用）。
    没有这个类时 MCP 侧也看不到那两个工具集——它们一起消失，不会只剩一半。
38. **改完 C++ 新加的工具不出现**：新 `UFUNCTION` 不走 Live Coding，必须重启编辑器；MCP 客户端的工具
    清单是连上时取的，重启后要重连才看得到。工具存在但调用报缺参时，先看第 14 节的「默认值也进 required」。
39. **抄来的手臂 IK 可能只抄了一半的链**：MMD 风格模型的手臂是「变形骨挂在机构骨下面」（`腕` 的父级是
    `MCH_腕`），所以两条手臂 IK 的链必须**同构**——都取 `(MCH_腕, MCH_ひじ, 手首)`。
    米提亚那次左边是 `MCH_左腕/MCH_左ひじ/左手首`，右边却是 `右腕/右ひじ/右手首`：机构骨不参与求解，
    于是挂在 `MCH_ひじ` 下面的 `袖1/袖2`、`手捩` 全部停在初始姿态——右袖偏 28.7 cm、右手捩偏 14 cm，
    而左边只偏 1.35 cm。**「只偏一侧」就是这个味道**。改法只是把 Bone A/B 指回 `MCH_*`，其余不动。
    判据来源：同类演奏者（米娅钢琴/芙宁娜）的链都是 `MCH_腕 → MCH_ひじ → 手首`。
40. **风箱 IK 头尾是「一对」的，要一起换**：链根由哪个轴点驱动、IK 目标是哪个轴点、以及**两个轴点控件
    本身的初始位置**，三者必须同时对齐（链根跟 `pivot_left`、目标 `pivot_right` 落在链末端）。
    只改节点不改控件初始位置，等于把一个点从一个端点搬到另一个端点，现象是整条链反向。
    另外末端控件的初始位置**必须落在链末端**：解算器用它的初始位置补出最后半节的长度，摆错就把链拉长。
41. **在 Python 里写控件初值的三条路只有一条通**：`get_initial_global_transform` 在 `RigHierarchy` 上
    不存在；`set_global_transform(..., bInitial=True)` 对「挂在别的控件下」的控件不生效（读回还是原点）；
    要用 `set_local_transform(key, transform, True, True, False, False)`——先按父级当前世界变换的逆算出局部值，
    再写。要参考「骨头此刻在哪」时，用刚 `execute("Construction")` 过的实例去读，别读编辑器资产里那个
    可能已经被摆过姿势的层级。
42. **别把「当前姿态」写进资产**：`set_local_transform(..., bInitial=False, ...)` 会把 current 一起写脏，
    之后离线求值读到的就不是干净的初始状态，同一套脚本会时好时坏、数字自己漂。要验证就先重启编辑器，
    或者每次把**全部控件**整体重写一遍再比。
43. **归零到「数值好看」是错的**：这次为了把平均误差压下来，一度把控件按 Blender 的局部值全摆了一遍，
    结果右手翻到背后（偏 33 cm）。控件的初值不是装饰——IK 节点会读目标/极向量控件的初始变换，
    摆错了是「解算结果整体换了一个构型」。改回「映射到骨头」的那套布局后立刻恢复。
    **只改被证明错的那个字段，别成片重摆。**
44. **`tip`、`_shadow_*`、`_dummy_*` 这类骨对不上不算失败**：它们是变形/取轴的中间骨，通常没有顶点权重。
    先用「顶点组里有没有它」筛一遍再决定要不要追——这次 `tip` 偏 33 cm，权重 0。
45. **带子（`*_belt_*`）在 Blender 里是 Spline IK，在 Unreal 里要自己搭「控制 + SplineIK 节点」**。
    瓦列里的做法：3 个 `SplineIK`（`RigVMFunctionReferenceNode`，引脚 `Controls` 数组 + `Bones` 数组、
    `Spline Mode=BSpline`、`Samples Per Segment=32`、`Stretch=true`），控制是**稀疏的**（`left_belt_14_ctrl` /
    `left_belt_20_ctrl` / `hand_back` / `left_belt_33_ctrl`，挂在 `left_bone` 下），骨链给全 19 根。
    他的控制名带骨号 → 控制就摆在对应骨头的位置上。左带列表里那个 `hand_back`（父级是 `H_L`）不是笔误：
    它是让带子跟着手走的活点——手风琴演奏者的 rig 里本来就有这个控件（`H_L` 底下），直接拿来用，
    不用新造。把它插进 `Controls` 的第三位，带子就会随左手变形，而不是硬邦邦跟着 `left_bone`。
    控制数量按带子的**弯**来定，不是照抄 4 个：米提亚的带子前四节几乎水平、之后折起来向上，
    4 个点表达不了这个折角，链子一离开根部就往上翘（打开姿势下底部差 5.1 cm）；
    在折角处补一个 `left_belt_03_ctrl`（共 5 点）后两个极端都降到 3.4～3.6 cm。
    做完的验收数字见第 15b 的实测表。
    搭法（API 形状是查 `__doc__` 得来的，别猜）：
    - 建控制：`RigHierarchyController.add_control(name, parent, settings, value, setup_undo, print_python_command)`，
      `parent` 是 `RigElementKey`、`settings.control_type = RigControlType.EULER_TRANSFORM`；
    - 建节点：`RigVMController.add_function_reference_node_from_description(header, position, node_name)`，
      `header` 从**已经有这个节点的 rig** 上取：`node.get_referenced_function_header()`；
    - 接链：函数引用节点的执行引脚叫 **`ExecuteContext`**（不是 `ExecutePin`），插在锚点后、
      再把锚点原来的下游接到自己身上。
46. **`add_control` 的 `value` 不能默认构造**：`RigControlValue()` 是零矩阵，拿它建出来的控件整套子链会被压成 0
    （第 36 条的成因）。稳妥做法是克隆一个**健康控件**的值：`hierarchy.get_control_value(已有控件).export_text()`
    → `RigControlValue().import_text(那段文本)`，建完再 `set_local_transform(..., True, ...)` 摆位置，
    并读回 `scale3d` 确认是 1.0。建完必须 `compile_blueprint` + `save_asset`，重启编辑器再读一遍复核。
47. **别把 Spline IK 的结果静态烤进骨骼初值**：静态姿势能对上，动起来就错。实测（风箱闭合姿势）带子
    并不是刚性跟着 `left_bone` 走的——`left_bone` 位移 `(-6.1, 1.4, 1.1)`，`left_belt_00` 只有
    `(-3.75, 0, 0.64)`：Blender 的 Spline IK 会把链根也拉到曲线上，整条链重新分布。
    烤完平均误差反而从 0.160 涨到 0.185，已回退。
48. **Blender 的 Spline IK 不是「把骨头贴到曲线上」**，别拿「贴合曲线」当复现目标：实测米提亚的带子在
    静止时离自己的曲线就有 3.5 cm，闭合姿势下最远 5.9 cm（曲线刚性跟着 `left_bone`，链根也是它的子级，
    但骨骼定长 + 只解旋转，所以只能"大致顺着"）。所以 Unreal 的 `SplineIK`（沿曲线分布 + 可拉伸）
    复现出来的形状和 Blender 并不是同一个——米提亚实测：不做 3.56 cm / 曲线采样 4.69 cm / 按骨节摆控制 3.81 cm。
    要逼到 1 cm 内，只有把 Blender 那套定长、只解旋转的算法自己实现成节点。
49. **写骨骼的局部变换前，先读现场父级的全局变换**：父骨的旋转若来自 Blender 的骨骼坐标约定，直接算出来的
    local 会让子骨整条跑偏（现象：父骨位置对、子骨一节节往下掉）。稳的写法是拿到目标**世界**变换后，
    `local = inverse(hierarchy.get_global_transform(parent)) @ target`，写完立刻 `get_global_transform` 复核。
50. **读网格的参考姿态要用 `RTS_COMPONENT`**：`component.get_socket_transform(bone, space)` 的 `space` 必须传
    `unreal.RelativeTransformSpace.RTS_COMPONENT`（传 `True` 报参数转换失败；传 `RTS_WORLD` 差整个 actor 的
    摆放位置，实测 2333 cm）。`RTS_COMPONENT` 才是和 rig 同一个空间，和 Blender 的骨架原点能对上 0.000。
51. **`find_graph_function_header_by_name` 找不到别人 rig 里的函数**：它按 `(host_path, function_name)` 只在
    **公开**函数库里找；瓦列里那个 `SplineIK` 不公开，`add_external_function_reference_node(host_path, ...)`
    直接报 `Function SplineIK not found in host ...`。能用的是「从已有节点上取 header」这条路（第 45 条）。

## 18. 参照

- 导出那半边：`music-doll-export-to-fbx`（闸门、父级判定、烘焙、manifest 字段含义）
- Blender 里的控件与演员父级空物体：`music-doll-instrument-controls`
- 插件工具集（两套、27 个工具、MCP 与 Python 的调法）：本文第 14 节
- 工具集的逐个说明：插件里的 `Documentation/AI控制Unreal_MusicDoll工具集.md`（描述性文档，数目与清单以
  `MusicDollTools.h` / `MusicDollAssemblyTools.h` 为准）
