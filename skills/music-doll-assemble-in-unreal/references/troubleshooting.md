# MusicDoll 组装验收与踩坑

这是 `music-doll-assemble-in-unreal` 的验收口径与踩坑记录，按需读。节号沿用旧版编号；
步骤细节（1–14、16）在 `workflow.md`。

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
    [keyripple.md](keyripple.md)。
21. **逐个资产保存会生成缩略图**：在带渲染的编辑器里连续保存几十个材质，缩略图渲染会把显存吃满，
    12 GB 卡上实测触发 D3D `E_OUTOFMEMORY` 卡死。无头模式没有这个问题；有渲染时改成最后统一保存，
    或分小批。
22. **静态网格子物体 attach 前要先 `set_mobility(MOVABLE)`**：否则 `attach_to_actor` 静默返回 False，
    相对位置也归不了零（骨骼网格子物体不受影响）。
23. **跨骨架搬图表，骨名替换要全局**：只替换 `Name=\"...\"` 形式会漏掉裸的 `DefaultValue=\"骨名\"`，
    链里的骨仍然指向旧骨架。按旧名在整个文本里替换，再导入。
24. **无头编辑器进程要脱离启动会话**：从 shell 直接 `Start-Process` 起的编辑器，可能随父进程退出被一起杀掉；
    用计划任务或 WMI `Win32_Process::Create` 起，确认 PID 后再说它活着。
25. **`ImportPerformerData` 各乐器都接了，只有两处不适用**：手风琴的记录点在 `.accordion` 里、没有按文件
    导入的入口（回执会让你用 Apply to Controls）；歌手没有记录器位姿。其余乐器传路径即可，不传就用 Actor 上的
    `IOFilePath`；回执带导入条数。提琴以前要手工调 `import_recorder_info(path)`，现在走入口也一样（内部就是它）。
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
31. **`InspectAssembly` 的 instrument rig 按乐器取值**：钢琴取 `Piano` / 提琴取 `StringInstrument` /
    鼓手取 `DrumKit`，根控件也按乐器给（`piano_key_root`、`violin_root`、`drumkit_control`…）；手风琴两块
    键区会写成「left / right」两行。以前它对非鼓手乐器会把演奏者 rig 报成乐器 rig，那是按鼓手属性反查的旧行为。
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
    类不存在时先确认 `UnrealEditor-MusicDollToolset.dll` 编出来、且在运行环境里（`workflow.md` 第 13 节的成套规则同样适用）。
    没有这个类时 MCP 侧也看不到那两个工具集——它们一起消失，不会只剩一半。
38. **改完 C++ 新加的工具不出现**：新 `UFUNCTION` 不走 Live Coding，必须重启编辑器；MCP 客户端的工具
    清单是连上时取的，重启后要重连才看得到。工具存在但调用报缺参时，先看 `workflow.md` 第 14 节的「默认值也进 required」。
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
52. **解算顺序：父级先、子级后；写反了只会表现成「静止帧对、播放就飘」。** Control Rig 按你画的
    执行链一帧跑一遍，不按依赖求值（Blender 按依赖求值，同样的结构在 Blender 里看不出问题）。
    实例：米提亚的皮带骨全是 `left_bone` 的子级，而 `BeltSplineIK` 原先排在「把 `left_bone` /
    `right_bone` 控件写成骨骼变换」的两处 `Set Transform` **之前**——子级先算完、父级再动，整条带子
    就飘到手风琴上；把 `BeltSplineIK` 接到两处 `Set Transform` 之后即恢复（别用「关掉上游同步」绕，
    那只是把引发问题的父级动作关掉了）。
    排链基线：上半身 IK → 手臂 IK → 手指 IK；手指 IK 的 pole 控件要先算；乐器先解出琴体/风箱，再用
    乐器骨骼确定 `left_bone`/`right_bone`，最后才是手掌、皮带、手指。
    做法：先把「谁读谁的结果」列成一张表，再照表排执行链；改完必须播一遍，静止帧看不出来。
53. **节点在图里、参数也对 ≠ 会执行**：链头没有执行上游时整条链是死的，而且任何保存/读回都看不出来。
    米提亚的 14 条扭转复制旋转从建起来那天起就没跑过（现象是「袖子完全没反应」），因为
    `RigVMFunction_Sequence` 只用了 A/B/C/D/F/H 六个引脚，链头的 `ExecutePin` 没人接。
    一行排查：把所有节点的 `<node>.ExecutePin` 收成集合，减掉所有 link 的 target，剩下的节点若正好是
    某条链的链头，那条链不会执行；Sequence 的引脚按字母顺序执行，空着的引脚什么都不跑。
    补链时注意位置：米提亚把它接到 G（两根手臂 IK 之后、曲线输出之前），袖子拿到的是解算完的姿态。
