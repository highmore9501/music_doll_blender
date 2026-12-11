# MusicDoll 组装流程细节

这是 `music-doll-assemble-in-unreal` 的详细参考，按需读。节号沿用旧版编号（和 git 历史、
改造记录对得上）；跨文件出现「第 N 节」时，看那个编号原来的归属：1–14、16、18 在本文件，
15、15b、17 在 `troubleshooting.md`。

## 0. 导入导出包与贴图

`import_fbx.py` 读 `manifest.json` 导网格，然后导贴图。两件事都要看结果，不能只看退出码。

- **网格**：每个 fbx 按 `parent.type` 决定骨骼网格 / 静态网格；带形态键的部件强制按骨骼网格导并打开
  `skeletal_mesh_import_data.import_morph_targets`，导完数 `morph_targets`。数不够就重来，不能当没事。
- **贴图**：遍历 manifest 的 `textures`，把 `textures/*.png` 导到 `DEST_FOLDER`——
  **和网格同一个 Content 目录**，不建 `Textures` 子目录。资产名加 `T_` 前缀：FBX 导入会生成与材质
  同名的资产（`体`、`颜`、`衣服`…），贴图同名会撞。原始文件名是唯一的（导出器已经处理过
  `Image_0.001/.002` 的同名问题），不要再按 `image` 的 basename 命名。
- **已装好的角色只补图**：`TEXTURES_ONLY = True`——不删已有资产、不重导网格，只导贴图。
- **不接材质**：`APPLY_TEXTURES_TO_MATERIALS = False`。脚本只把材质资产列进
  `report["steps"]["materials"]["assets"]`，贴图接法留给作者。原因见 SKILL.md 第 0.1 节。
- **清单里没有贴图**：`manifest` 没有 `textures` 段、但 `material_textures` 里有图，脚本会在
  `report["warnings"]` 里点名。回 Blender 重跑 `fbx_export.py`，不要拿没有贴图的包往下装。
- **导入前先看 Blender 那边的盘点**：`material_textures` 的每个材质带 `image_details`（图名、角色、
  节点组、原始路径、是否打包）。要更直观的表格，回导出技能跑 `fbx_analyze.py`，看
  「材质与贴图」「贴图来源」两张表。
- **验收**：`DEST_FOLDER` 下贴图资产数 == manifest `textures` 条数；
  `report["steps"]["textures"]["errors"]` 为空；材质资产数量与网格数对得上（后面第 5–6 步要用）。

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
- **rig 资产命名**：跟已有个乐手对齐，人物 `..._Drummer_CtrlRig_Asset`、乐器 `..._DrumKit_CtrlRig_Asset`。
- **只建运行时资产**：UE 5.8 起 Control Rig 的正确类型是 `ControlRigRuntimeAsset`，`ControlRigBlueprint` 只是给老内容
  留的兼容类型。生成用 `unreal.ControlRigAssetFactory.create_control_rig_from_skeletal_mesh_or_skeleton(mesh)`
  （返回运行时资产；`create_new_control_rig_asset(package_path)` 是不挂网格那种），再 `rename_asset` 到目标路径。
  **别再用 `ControlRigBlueprintFactory`**——它返回老蓝图，同一个乐手会留下两套 rig，之后序列里到底哪套在驱动说不清。
- **老蓝图转运行时资产**：`unreal.ControlRigBlueprintLibrary.create_control_rig_asset_from_blueprint(bp)`，
  新资产默认叫 `<原名>_Asset`。转完要核对：两者的层级签名（骨骼 / 控件 / 曲线数量与控件名）一致，
  `generate_python_commands()` 的 sha1 也一致，才算真转过去；不一致就以蓝图为准重转。
  （实测：米提亚 body 上一版转出来的资产与蓝图不一致，删掉重转后才相等。）
- **序列里的引用是轨道实例给的，不是 section 属性**：`UMovieSceneControlRigParameterSection::SetControlRig` 里
  `ControlRigAssetReference = ControlRig->GetAssetReference()`，所以直接改 section 的 `control_rig_asset_reference`
  再存盘，会被轨道那个 ControlRig 实例写回去（看起来改成功、重开又变回老蓝图）。换资产必须换实例：

  ```python
  reference.import_text('(BlueprintRigClass=None,ControlRigAsset="%s.%s")' % (asset_path, asset_name))
  component = unreal.new_object(unreal.ControlRigComponent, track)
  component.set_control_rig_asset_reference(reference)
  rig = component.get_control_rig()
  unreal.ControlRigSequencerLibrary.replace_control_rig(track, rig)   # 内部 ReplaceControlRig + SetControlRig
  component.rename("RigInstanceHelper")
  ```

  运行时资产的实例是普通 `ControlRig`（没有生成类），实例名看起来只是 `ControlRig_0`，这是正常的。
  换完存盘，**换一次编辑器再读**才算验证过：同一个会话里读到的还是内存里的对象。

  只是「给网格从没有轨道到有轨道」不用这套手法：`assembly.ensure_control_rig_track(actor, rig_path, root_name)`
  直接指定资产，内部会走完建绑定 → 建轨道 → 按资产建实例 → 登记给 Sequencer。

## 3. Sequencer：一切初始化都从这里反查 rig

**插件的 rig 定位方式是「扫当前打开的序列里的 Control Rig 轨道，看绑的是哪个 Actor」**——
没有打开的序列、没有绑轨道，第 5 步之后全部报「找不到 rig」。所以这一步是硬前置。

```python
assembly = unreal.MusicDollAssemblyTools
assembly.ensure_control_rig_track(body_actor, body_rig_path, "controller_root")
assembly.ensure_control_rig_track(kit_actor, kit_rig_path, "drumkit_control")
```

- 这条入口在 C++ 里把引擎「Add Control Rig」那套事做完了：建绑定 → 建轨道 → 用指定资产建 rig 实例 →
  登记给 Sequencer。**不要再走 `find_or_create_control_rig_track`**：它只收 `UClass`，UE 5.8 的运行时资产
  没有生成类，旧写法只能先按 `ControlRig` 基类建轨道、再手工换实例，绕一圈还容易漏步。
- 第三个参数是这套 rig 的根控件名，给对了回执才会说「根控件在」：鼓组 `drumkit_control`、钢琴键
  `piano_key_root`、提琴 `violin_root`、吉他 `guitar_root`、古筝 `zheng_root`、竖琴 `harp_root`、
  吹管 `wind_root`、手风琴 `right_key_root` / `left_key_root`、演奏者一律 `controller_root`
  （吹管演奏者是 `Breath_Control`）。
- 一个绑定对应一个演员；鼓手要加两条：人物骨骼（`controller_root`）、鼓组（`drumkit_control`）。
- 打开哪个序列：鼓手用 `/Game/我开始摇滚了`，钢琴 `/Game/双钢琴`，其余同理——用同乐器已经在演戏的那个序列，
  这样第 9 步能直接抄图，不用的绑定留着不影响。
- 保存后重开一次核对：绑定的名字应与骨骼 Actor 的 label 一致（`米娅_Body` / `米娅_DrumKit`）。

## 4–6. 初始化控件与映射变量

顺序不能换：**配置已加载 → 序列已绑 rig → 初始化控件 → 初始化乐器 → 建映射变量**。

- 演奏者控件：`assembly.setup_performer_control_rig(actor)`（内部走 `SetupAllObjects`），
  建 `base_root`→`controller_root` 一套控件，并在 rig 上加 `BoneControlPairMapping` 变量。
- 乐器控件：`assembly.initialize_instrument_control_rig(actor)` 按乐器分派——鼓手走 `InitializeDrumKit`
  （给鼓组 rig 建每个鼓件的 `*_beat` 控件和同名 float 通道，形态键驱动靠这些通道）、钢琴走 `init_piano`
  （见 [keyripple.md](keyripple.md)）、手风琴一次把左右两块键区的通道都建掉。回执里会带控件数与根控件是否在位。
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

**运行时资产没有 `get_controller()` / `get_default_model()` / `compile_blueprint`**——这几个是蓝图接口。
对 `ControlRigRuntimeAsset` 要经由编辑资产：`rig.get_editor_asset().get_controller()`、`.get_default_model()`、
`.get_hierarchy()`，改完用 `.recompile_vm()` 提交（蓝图才走 `BlueprintEditorLibrary.compile_blueprint`，
而且编译完要 `save_asset`）。`build_control_rig.py` 里的 `rig_controller()` / `rig_model()` / `rig_hierarchy()` /
`commit_rig()` 就是这层适配，两个类型混着用也不会炸。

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
| `<角色>_<曲子>.beatbloom` | 动画数据的索引 | 三个字段：`animation_path`、`shape_key_animation_path`、`activity_curve_path`，值都是**文件名**（不是绝对路径）；读取端在报告同目录与附近子目录里按文件名找，换机器不用改字段 |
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
| KeyRipple（钢琴） | [keyripple.md](keyripple.md) | 琴键形态键、三节点琴键图表、身体图表跨骨架搬用、`MAT_Key_n` 共享材质 |
| StringFlow（小提琴） | [stringflow.md](stringflow.md) | 琴弓骨 `bow` 与 AimConstraint、17 条扭转、无腿 IK 的复制旋转入口、`.violinist`/`.string_flow` 数据与生成 |

以后新增乐器（StringFlow / ZhengDrift / BeatBloom / FretDance / BellowsPulse / HarpGlide …）同样在
`references/` 下落一份，不往本文件里塞。

## 14. 工具集：MCP 与 Python 两条路

插件里有一个独立的 Editor 模块 `MusicDollToolset`，把界面上点的事包成两套工具集。
**同一份实现、两种调法**：MCP 客户端从工具清单里直接看见并调用，Python 里当静态类调。
两条路返回的结构体一样，判据也一样。

| 工具集 | 工具数 | 管什么 |
|---|---|---|
| `MusicDollToolset.MusicDollTools` | 14 | 查演奏者、换数据文件、生成动画 |
| `MusicDollToolset.MusicDollAssemblyTools` | 14 | 装配：绑 rig 轨道、引用、配置、两套 rig、映射表、导入导出、体检 |

装配这套是**九种乐器共用一组入口**：乐器网格是哪个属性、两套 rig 的根控件叫什么、初始化调插件里哪个函数，
都收在实现的一张表里，调用方不用按乐器换函数名。逐个说明见插件里的
`Documentation/AI控制Unreal_MusicDoll装配工具集.md`。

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
「模块没加载」查——见 `troubleshooting.md` 第 37 条。

### 各步用哪个

下表省略 `MusicDollToolset.` 前缀，`AssemblyTools.` = `MusicDollAssemblyTools.`：

| 步骤 | 工具 | 说明 |
|---|---|---|
| 开干前 | `MusicDollTools.ListPerformers`、`GetPerformerInfo` | 列出所有演奏者、数据文件、能不能生成；`RefPath` 就是后面 Performer 参数，`GetPerformerInfo` 用来写后核对 |
| 第 3 步 | `MusicDollTools.GetSequencerState` | 确认目标序列开着；没开后面全失败 |
| 第 3 步 | `AssemblyTools.EnsureControlRigTrack` | 给骨骼网格绑一条「用指定 rig 资产」的轨道；人物与乐器各一次，已有同资产轨道会复用 |
| 第 1–2 步 | `AssemblyTools.SetPerformerReferences`、`LoadPerformerConfig` | 两个骨骼引用、乐器配置（只有鼓手有独立配置文件，其它乐器会指到导入入口） |
| 第 5–6 步 | `AssemblyTools.SetupPerformerControlRig`、`InitializeInstrumentControlRig`、`InitBoneControlMapping` | 与脚本里的 snake_case 同名；两者会核对控件数与根控件 |
| 第 7–8 步 | `AssemblyTools.GetBoneControlMapping`、`SetBoneControlMapping`、`SyncBoneControlMapping` | 整表读写；同步 15/15 才算成 |
| 每步之后 | `AssemblyTools.InspectAssembly` | 引用、配置数、两套 rig、映射条数一次看全 |
| 第 11 步（导入位姿） | `AssemblyTools.ImportPerformerData` | 传文件路径，不传就用 Actor 的 `IOFilePath`；手风琴、歌手不适用（回执会说明） |
| 第 12 步（换数据文件） | `MusicDollTools.SetAnimationFile` | 写入后读回、查文件在不在、字段认不认、子文件缺哪些 |
| 第 12 步（生成） | `MusicDollTools.GenerateAllAnimation` | 按乐器自动分派；不确定演奏者是什么乐器就用它 |
| 导出位姿 | `AssemblyTools.ExportPerformerData` | 写文件，`bToBlender` 选坐标系；手风琴、歌手不适用 |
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

> 逐个工具的说明见插件里的 `Documentation/AI控制Unreal_MusicDoll工具集.md` 与
> `Documentation/AI控制Unreal_MusicDoll装配工具集.md`（后者是装配那套：入口清单、九种乐器的差异表、
> 调用顺序、成败判据）；名字与参数以 `MusicDollTools.h` / `MusicDollAssemblyTools.h` 为准——
> 那两份文档和 `Saved/MusicDollToolsSchema.json` 都是某次导出的快照，会落后于源码。

## 16. 脚本

| 脚本 | 对应步骤 | 说明 |
|---|---|---|
| `import_fbx.py` | 0 | 读 `manifest.json` 导网格（骨骼/静态按清单）；把 `textures/*.png` 导到网格同一目录（`T_` 前缀），默认不接材质 |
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
| （钢琴） | — | 没有钢琴一键脚本；按 [keyripple.md](keyripple.md) 的步骤，用 `import_fbx`、`bind_in_sequencer` 和自定义小脚本组合，每步保存 |
| `copy_control_rig_graphs.py` / `build_player.py` / `add_sockets.mjs` | 旧脚本 | 被 `build_control_rig.py` / `assemble_performer.py` 取代，留作对照 |

所有脚本顶部都有 `CONFIG`，角色名、资产路径、序列路径、模板乐手都在那里改。

## 18. 参照

- 导出那半边：`music-doll-export-to-fbx`（闸门、父级判定、烘焙、manifest 字段含义）
- Blender 里的控件与演员父级空物体：`music-doll-instrument-controls`
- 插件工具集（两套、28 个工具、MCP 与 Python 的调法）：本文第 14 节
- 工具集的逐个说明：插件里的 `Documentation/AI控制Unreal_MusicDoll工具集.md`、
  `Documentation/AI控制Unreal_MusicDoll装配工具集.md`（描述性文档，数目与清单以
  `MusicDollTools.h` / `MusicDollAssemblyTools.h` 为准）
