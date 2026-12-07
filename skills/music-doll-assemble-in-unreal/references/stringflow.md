# StringFlow（小提琴）：米娅-星彩

这份文档只记和鼓手不同的地方。导入、绑序列、映射、生成动画的通用步骤见 SKILL.md 正文。

实测对象：`米娅-星彩_小提琴.blend`，导出包 `D:\kr_import\violin_20261129`，
序列沿用 `KR_米娅-星彩_Test`（不新建序列）。

## 1. 零件与特殊导入

| fbx | 类型 | 进 UE 后 | 特殊处理 |
|---|---|---|---|
| `米娅-星彩_violin_Body.fbx` | 骨骼网格 | 人物本体，30 形态键 / 32 材质 | 32 个材质槽与钢琴 body **同名同序**，直接把钢琴那套 `materials` 赋过来；不要用 fbx 里那 32 个纯色实例 |
| `米娅-星彩_strings.fbx` | 带形态键的骨骼网格 | 琴弦，1 根根骨 | 必须显式 `import_morph_targets=True`，见下 |
| `米娅-星彩_violin.fbx` | 静态网格 | 琴身，挂骨 `首` | 材质 `xiaotiqin.001` / `01___Default`，贴图放同目录；哪张是底图看 manifest 的 `base_color`，材质由作者手接 |
| `米娅-星彩_bow.fbx` | 静态网格 | 琴弓，挂骨 `bow` | 材质 `xiaotiqin.002` |

**形态键**：UE 5.8 的 `FbxImportUI` 没有 `import_morph_targets` 字段，它在
`skeletal_mesh_import_data` 上：

```python
options = unreal.FbxImportUI()
options.set_editor_property("import_as_skeletal", True)
options.set_editor_property("import_rigid_mesh", False)
data = options.get_editor_property("skeletal_mesh_import_data")
data.set_editor_property("import_morph_targets", True)
options.set_editor_property("skeletal_mesh_import_data", data)
```

不设这一句，同一个 fbx 导进来 `morph_targets = 0`，而且不报错。源文件 84 个键，
UE 只保留 80 个（`s1Basis/s2Basis/s3Basis` 这 3 个基准键被丢掉，和已有的
`薇斯纳_violin_strings` / `林尼_strings` 一致，不是丢键）。

**贴图重名**：琴身/琴弓的 `Image_0.001/.002/.003` 在 manifest 里 `name` 都是 `Image_0`。
导入时按 `name` 命名会互相覆盖；要用**文件名**（`Image_0.png` / `Image_0_2.png` /
`Image_0_3.png`）做资产名，再加 `T_` 前缀、放到与网格同一个目录。哪张是 Base Color 看
manifest 的 `base_color`；材质本身由作者手接，不要自动接。

**琴弦材质**：`strings_Mia` 源网格没有材质槽，UE 里会是一个默认材质。给它
`/Game/MusicInstructment/优菈_violin/metal_string`。`SkeletalMesh.materials` 是
`FSkeletalMaterial` 结构体数组，不能直接塞 `MaterialInterface`：

```python
entry = unreal.SkeletalMaterial()
entry.set_editor_property("material_interface", material)
entry.set_editor_property("material_slot_name", "metal_string")
mesh.set_editor_property("materials", [entry])
```

## 2. 演员组

`StringFlowUnreal` 根 Actor 不一定有可视内容，它只是「演奏者 + 乐器 + 数据」的容器：

```
SF_米娅-星彩                StringFlowUnreal
├── 米娅-星彩_violin_Body    SkeletalMeshActor   相对 0/0/1
│   ├── 米娅-星彩_violin         StaticMeshActor  挂骨 首，相对 0
│   ├── 米娅-星彩_violin_strings SkeletalMeshActor 挂骨 首，相对 0
│   └── 米娅-星彩_bow            StaticMeshActor  挂骨 bow，相对 0
```

- `SF.skeletal_mesh_actor = body`
- `SF.string_instrument = strings`（**不是**琴身静态网格：形态键和乐器 Control Rig 都在 strings 上）
- `SF.io_file_path = ...\米娅-星彩_unreal.violinist`
- `SF.animation_file_path = ...\米娅_blender_渔舟唱晚_other_0.string_flow`
- `SF.one_hand_finger_number = 4`、`SF.string_number = 4`、`set_instrument_to_violin()`

两套 rig：

| rig | 从哪张网格建 | 根控件 |
|---|---|---|
| `/Game/MyCharacters/米娅小提琴/米娅_Violin_CtrlRig` | body | `controller_root` |
| `/Game/MusicInstructment/米娅_violin/米娅-星彩_strings_CtrlRig` | strings | `violin_root` |

## 3. 绑定与初始化

在 `KR_米娅-星彩_Test` 里给 **body** 和 **strings** 各加一个 possessable + Control Rig 轨道。
乐器初始化是靠「strings 这个绑定上挂着哪张 rig」反查的，绑错 actor 就找不到。

```python
unreal.StringFlowControlRigProcessor.setup_all_objects(sf)                 # 60 个控件
unreal.StringFlowMusicInstrumentProcessor.initialize_string_instrument(sf) # 84 个控件 = violin_root + 83 曲线
```

60 个控件里包含 `base_root`、`controller_root`、`Bow_Controller`、`String_Touch_Point`、
`なごみ`，以及 `1_L…4_R`、`T_L/R`、`H_L/R`、`F_L/R`。

映射 15 条，和鼓手同一套 `InitBoneControlMapping / SetBoneControlMapping /
SyncBoneControlMapping`；控件名去掉 `_Mia` 后缀：

```
1_L..4_R → 左/右人指３_tip 等    T_L/R → 左/右親指２_tip
H_L/R     → 左手首/右手首        F_L/R → 左足首/右足首
Bow_Controller → bow             ← 这条是提琴独有的
```

同步 15/15、失败 0。映射顺序不用操心：`SyncBoneControlPairs` 按骨骼深度排序，
`Bow_Controller` 会排在手指前面。

## 4. 图表：从琴搬，不要从优菈/阿蕾奇诺搬

`/Game/MyCharacters/琴/琴_CtrlRig` 的控件集合是米娅的严格子集，而且弓的处理完整：

- `RigUnit_GetTransform_20`：`Item=(Control, Bow_Controller)`、`Space=GlobalSpace`
- `RigUnit_SetTransform`：`Item=(Bone, bow)`、`Space=GlobalSpace`，`Value` 的
  Rotation/Translation 两根引脚从 `GetTransform_20.Transform` 连过来
- `AimConstraintLocalSpaceOffset`：`Child=(Control, Bow_Controller)`、
  `Parents=((String_Touch_Point,1.0))`、`WorldUp` 的 Space 也是 `String_Touch_Point`
- 执行链：`Sequence.A → SetTransform_1(controller_root) → AimConstraint → SetTransform(bow)
  → FloatChannelsToCurves`

`build_control_rig.py` 用 JSON 覆盖配置，不要改脚本里的常量：

```json
{
  "MODE": "all",
  "PACKAGE_DIR": "D:\\kr_import\\violin_20261129\\fbx",
  "SOURCE_PERFORMER_RIG": "/Game/MyCharacters/琴/琴_CtrlRig",
  "TARGET_PERFORMER_RIG": "/Game/MyCharacters/米娅小提琴/米娅_Violin_CtrlRig",
  "SOURCE_KIT_RIG": "/Game/MusicInstructment/薇斯纳violin/薇斯纳_violin_strings_CtrlRig",
  "TARGET_KIT_RIG": "/Game/MusicInstructment/米娅_violin/米娅-星彩_strings_CtrlRig",
  "MISSING_BONES": [],
  "PRUNE_EXTRA_TWIST": true,
  "INSTRUMENT_CHANNEL_MODE": "all"
}
```

用 `MD_BUILD_RIG_CONFIG` 指到这个 JSON。`PACKAGE_DIR` 一换，脚本会重新拼
`RIG_SPEC_PATH`——不重新拼就会拿上一个乐器（鼓手）的 `rig.json` 去校正，手指 IK 全部
按错的控制名跳过，扭转节点也会多出 3 条。

### 和鼓手不一样的两处

1. **琴有 19 条 CopyRotation，米娅的 rig.json 只有 17 条。** 多出来的 `左手捩3`、`左手捩2`
   在两边的骨架上都不该有约束。`PRUNE_EXTRA_TWIST=true` 会按 `rig.json` 删掉它们；
   不删就留着琴的扭转权重。
2. **没有腿 IK。** 复制旋转链的入口不是 `Sequence.E`，而是 **`Sequence.H`**。原来的
   `rewire_copy_rotations` 只在有腿的时候找入口，提琴图会把入口留空，`CopyRotation`
   变成孤儿（`wired 18/19`）。脚本现在在没有腿时从 `Sequence.H` 找入口，找不到才退到
   第一条 CopyRotation。

和弦乐器一样，`patch_bone_refs` 会把 `人指先_L` 翻成不存在的 `左人指先`；
`reconcile_ik` 随后按 `rig.json` 把 12 个 `BlenderStyleIK` 的 `EndBone`/`ChainLength`
改成 `左人指３_tip` / 4，所以「翻不出来的骨」最后只剩 IK 内部的旧值，不影响结果。
`verify_graph` 实测：17 条扭转、12 条 IK、缺 0、权重错 0。

### 琴弦图表

从 `薇斯纳_violin_strings_CtrlRig` 搬 3 个节点（`向前解析` → `Apply Float Channels To Curves`
+ 常量清单）。控件名两边完全一样（`s0fret1…s3fret20`），清单已经是 83 个通道；如果目标
控件集合不同，把 `INSTRUMENT_CHANNEL_MODE` 设成 `all` 让它按目标自己的控件重写。

## 5. 数据与生成

`.string_flow` 里是 4 个**绝对路径**（左手 / 右手 / 弦振动 / activity curve）。换机器时：

1. 把 `.violinist` 和这 4 个文件按原目录层级拷到渲染机；
2. 把 `.string_flow` 里的 `H:\string_flow_rust\output` 替换成目标数据目录；
3. 保留 `left_hand_animation/`、`right_hand_animation/`、`string_animation/`、
   `activity_curves/` 这几个子目录，别拍平——插件按文件里的路径直接读。

**必须用 `_unreal` 那份动画数据。** 同名的 `米娅_blender_渔舟唱晚_other_0` 是给 Blender 骨架算的，
值域和 UE 这份完全不同（实测首帧 `H_L`：Blender 版 `(0.19, 0.02, 0.33)`，UE 版
`(17.18, 35.28, 137.36)`）。拿 Blender 版喂 UE，手会缩在脚边。数据文件名里的
`blender` / `unreal` 就是指这个，不是随便起的。

**修过父级之后，`.violinist` 里的 recorder 可能变成局部值。** 实测 2026-11-29 的修复版：
`H_L` 首帧存的是 `(17.33, -3.14, 34.72)`，`Bow` 是 `(-0.61, 8.69, 28.97)`——不是世界坐标。
这不是错：UE 的 `ImportRecorderInfo` 用 `SetControlLocalTransform` 写入控件，`H_L` 的父控件是
`controller_root`、`H_R` 的父控件是 `Bow_Controller`，局部值加父级变换正好回到手的位置。
验收时不要拿它和 Blender 控件的世界坐标硬比，要比「生成后 Control Rig 键的首值 == 源 JSON 的局部值」。

本地只有 Blender 版时，用 CLI 按 Unreal 角色重跑一遍（`--mode all` 会重算指法，约几十秒）：

```powershell
cd H:\string_flow_rust          # 发布根目录，.user 在这里；拷到别的目录授权不认
.\target\release\string_flow_rust.exe gen `
  --avatar asset/avatars/米娅-星彩_unreal.violinist `
  --midi "H:\音乐人偶教程\分轨音乐\渔舟唱晚\melodic_midi\渔舟唱晚_other.mid" `
  --track 0 --mode all
```

产物名跟着角色名走：`米娅-星彩_unreal_渔舟唱晚_other_0.string_flow`，四个子文件同样带
`米娅-星彩_unreal` 前缀。生成后抽查第一帧：`H_L.Location.X` 的第一个键应当等于源 JSON 里的
`17.1796665`，不是 `0.198`。

插件只认 `activity_curve_path`（不是 Rust 导出的 `activity_curve_file`），所以 activity
curve 实际不会被加载；参考工程的 `.string_flow` 也普遍没有这个字段，不影响演奏动画。

```python
sf.import_recorder_info(VIOLINIST)                     # 234 条记录器
unreal.StringFlowAnimationProcessor.generate_all_animation(sf)
```

`MusicDollAssemblyTools.import_performer_data()` 只接了鼓手，对 StringFlow 会返回
「只有鼓手接了这个入口」；**直接用 Actor 上的 `import_recorder_info()`**。
这也是 MCP 侧的一个缺口：`import_recorder_info` 不是 `AICallable`，纯 MCP 的 agent 调不到它，
提琴的位姿导入必须走 Python（生成动画本身有 `GenerateStringFlowAnimation`，不受影响）。

实测（60 fps，渔舟唱晚）：

| 绑定 | 段落范围（显示帧） | 通道 | 有关键帧的通道 |
|---|---|---|---|
| 米娅-星彩_violin_Body | 0–23357 | 532 | 54（`H_L` 6690 键、`Bow_Controller` 718 键） |
| 米娅-星彩_violin_strings | 0–23657 | 92 | 29 |

序列原来的播放范围是 0–9600，提琴的数据到 22757。生成完要把
`sequence.set_playback_end(max(各 Control Rig 段落 end))`，否则播到 160 秒就停，
后面的提琴动作看不到。段落 end 是**显示帧**（60 fps），不是 tick；没有 `has_end_frame()`
的段落要跳过。

`InspectAssembly` 对 StringFlow 会把 instrument rig 报成演奏者 rig（60 控件），这是工具集
按鼓手属性取的反查结果；实际乐器初始化走的是 strings 绑定上的轨道，别拿这个字段判错。

## 6. 同序列里的鼓手

`KR_米娅-星彩_Test` 里再给 `米娅_Body`、`米娅_DrumKit` 加绑定和 Control Rig 轨道，然后：

```python
bb.set_editor_property("animation_file_path", r"...\米娅_unreal_猪猪侠_drums_all_0.beatbloom")
unreal.BeatBloomAnimationProcessor.generate_all_animation(bb)
```

`.beatbloom` 里的两个 `.animation` 路径也要改到本机（Rust 侧的 `_unreal` 版本才是不做坐标
换算的那份；`_blender` 版本进 UE 会整体歪掉）。实测：`米娅_Body` 406 通道 / 36 有关键帧、
0–12778；`米娅_DrumKit` 20 通道 / 7 有关键帧、0–12658。

## 7. 验收能读到什么

- 演员树：5 个 actor 的相对变换 0/0/1，琴身/琴弦挂 `首`、弓挂 `bow`。
- 两套 rig：60 控件 / 652 骨 / 30 曲线；84 控件 / 2 骨 / 83 曲线。
- 映射：15 条，`Bow_Controller → bow` 在表里，同步 15/15。
- 图表：17 条 `CopyRotation` 全部在链上；12 条 `BlenderStyleIK` 链长/末端骨正确；
  `SetTransform(bow)` 的 Value 确实由 `GetTransform(Bow_Controller)` 驱动。
- 序列：body 54 个通道有键、strings 29 个、`Bow_Controller.Location` 有 718 个键。

**读不到的是「弓看起来有没有握在手里」**：这需要编辑器里播一遍、看视口。无头模式
（`-nullrhi`）没有画面，`get_bone_transform` 读到的还是 rest pose，不能当验收。
