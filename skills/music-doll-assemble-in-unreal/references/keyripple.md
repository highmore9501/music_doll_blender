# KeyRipple（钢琴）装配流程

这份文档只写钢琴与通用流程不一样的地方。导入、建 rig、绑序列、生成动画的通用做法见
[../SKILL.md](../SKILL.md)；控件初始化、映射表、图表复现的通用原理也在那边。

适用对象：Blender 里已经用 `music-doll-instrument-controls` 装好钢琴控件的演奏者，
导出包里有 body / keys / keybody / 水晶钢琴四个网格、`manifest.json`、`rig.json` 和贴图。

> **当前版本（2026-12 起）先读新版文档**：[keyripple-elbow-controls.md](keyripple-elbow-controls.md)。
> KeyRipple 已加入 `pelvis` / 左右 `elbow` / 左右 `ext_elbow` 控件链，状态和 `.avatar` 升到
> `control_schema_version=2`；下面旧文里“50 个控件”和旧控件清单只代表升级前的资产。

## 0. 前提

- 一个**控件名完全相同**的现成钢琴 rig 当图表模板（同一套 KeyRipple 控件：`H_L`、`0_L`…`9_R`、
  `ext_*`、`pole_*`、`Head_Control`、`Look_At`、`Mid_Hand`）。
- 该曲的 `.keyripple`、`.animation`、`.piano_key_animation`、`.activity_curve` 四个文件。
- 命名规则：演员 `KR_<角色>`（KeyRipple 的缩写，不要用 `BB_`），父级必须是 `KeyRippleUnreal` 实例；
  身体网格不要和其它演奏者共用，材质可以共用。

## 1. 导入

| 内容 | 目标目录 | 检查 |
|---|---|---|
| body（骨骼网格） | `/Game/MyCharacters/<角色>/` | 30 个形态键、32 个材质槽 |
| keys（骨骼网格） | `/Game/MusicInstructment/<角色>_piano/` | 87 个形态键（每个键一个）、87 个材质槽 |
| keybody / 水晶钢琴（静态网格） | 同上 | 顶点数、包围盒是否合理 |
| 贴图 | 与对应网格同一个目录（`T_` 前缀）：body 在 `/Game/MyCharacters/<角色>/`，钢琴件在 `/Game/MusicInstructment/<角色>_piano/` | 19 张；不要建 `Textures` 子目录 |

用默认的 `AssetImportTask` 导入，不要一上来就设 `FbxImportUI`——设了会丢形态键（见通用踩坑）。
导入后逐个数 `morph_targets`，数量不对就换强制骨骼网格再试。

## 2. 身体材质：沿用同一个人物的现成实例

新导出的 body 和之前导出的同一人物 body，材质槽数量与顺序一致时，直接把旧 body 的
`materials` 整个赋给新 body：

```python
body.set_editor_property("materials", old_body.get_editor_property("materials"))
library.save_loaded_asset(body)
```

不用逐个复制 32 个材质实例，贴图本来就在旧实例里。旧 body 可以是这个人物在别的乐器上的版本
（例如鼓手那份），只要还是同一个人物、贴图路径没变。

## 3. 两套 rig

```python
rig = unreal.ControlRigAssetFactory.create_control_rig_from_skeletal_mesh_or_skeleton(mesh)
created_path = rig.get_path_name().split(".")[0]
library.rename_asset(created_path, target_path)
```

- 身体：`/Game/MyCharacters/<角色>/<角色>_CtrlRig_Asset`
- 琴键：`/Game/MusicInstructment/<角色>_piano/<角色>_Keys_CtrlRig_Asset`

创建完立刻保存。**5.8 起只建运行时资产**（`ControlRigRuntimeAsset`）：`ControlRigBlueprintFactory` 返回的是老蓝图，
同一个乐手会留下两套 rig，之后换序列引用还会被轨道实例弹回去。已有老蓝图要转、序列要换引用的做法见
`workflow.md` 第 1–2 节。

## 4. 演员与配置

```text
KR_<角色>（KeyRippleUnreal）
├── <角色>_Body          骨骼网格，相对变换 0/0/0
├── <角色>_Keys          骨骼网格，相对变换 0/0/0
├── <角色>_KeyboardBody  静态网格，相对变换 0/0/0
└── <角色>_CrystalPiano  静态网格（可选，顶点多，最后再加）
```

- 子物体用 `SNAP_TO_TARGET` 挂到父级，挂完断言相对位置/旋转是 0、缩放 1。
- 静态网格子物体 attach 之前先把 SceneComponent 设成 `MOVABLE`，否则 `attach_to_actor`
  静默返回 False、相对位置也归不了零。
- 引用：`SkeletalMeshActor` = body，`Piano` = keys，`KeyMatWhite` / `KeyMatBlack` =
  `/Game/MusicInstructment/keys/mat_key_white|black`。
- 配置整数按导出端的 `config` 填：`OneHandFingerNumber=5`、`LeftestPosition=28`、`LeftPosition=40`、
  `MiddleLeftPosition=52`、`MiddleRightPosition=76`、`RightPosition=88`、`RightestPosition=100`、
  `MinKey=21`、`MaxKey=108`、`HandRange=12`。
- 全部放进 Outliner 的 `players` 目录，保存关卡。

## 5. 序列与控件

1. 打开目标序列（钢琴用 `/Game/双钢琴`）；
2. 给两套 rig 各绑一条轨道——钢琴是 body、keys 两条，根控件不同：

   ```python
   assembly = unreal.MusicDollAssemblyTools
   assembly.ensure_control_rig_track(body, "/Game/MyCharacters/<角色>/<角色>_CtrlRig_Asset",
                                     "controller_root")
   assembly.ensure_control_rig_track(keys, "/Game/MusicInstructment/<角色>键盘/<角色>_keys_CtrlRig_Asset",
                                     "piano_key_root")
   ```

   运行时资产没有生成类，`find_or_create_control_rig_track` 收不了它，所以这一步只走这个入口；
   第四个参数是序列路径，留空就用当前打开的那个序列。
3. 初始化：`assembly.setup_performer_control_rig(performer)`（内部 `setup_all_objects`）、
   `assembly.initialize_instrument_control_rig(performer)`（内部 `init_piano`，见第 7 节）。

`setup_all_objects` 只建控件、不建图表，顺序是：`base_root` → `controller_root` → 手掌 `H_*`/`HP_*` →
脚 `F_*`/`FP_*` → `Mid_Hand` → 手指 `0_L`…`9_R` → `ext_*` → `Look_At`/`Head_Control` →
`pole_0`…`pole_9` → 六个键盘位置控件 → 眼睛 `なごみ`。这是升级前的列表；当前版本还会建
`pelvis`、左右 `elbow`、左右 `ext_elbow` 五个带后缀控件，并去掉状态里的 HP。控件总数随角色
不同，按实际 hierarchy 和同角色旧版对比（新版应比旧版多 5 个），不要写死 50。
建完保存 rig。

## 6. 身体图表：整段文本搬，骨名全局替换

找一份控件名完全相同的钢琴 rig（别的钢琴演奏者即可），把它的图表导成文本，**在文本里替换骨名**，
再导入新 rig：

```python
text = source.get_controller().export_nodes_to_text([str(n.get_name()) for n in nodes], True)
for old, new in mapping.items():
    text = text.replace(old, new)
target.get_controller().import_nodes_from_text(text, True)
unreal.BlueprintEditorLibrary.compile_blueprint(target)
```

不要导入后按引脚改默认值——折叠图里的 `Return` 节点路径在控制器里找不到，会报 `Cannot find pin`。
替换后如果还剩 `AA`、`BB`… 这种占位骨引用，通常是模板里的死分支，不影响执行。

骨名映射的例子（源是英文名、目标是 MMD 日文名时）：

| 源 | 目标 |
|---|---|
| `MCH_arm_L` | `MCH_左腕` |
| `MCH_forearm_L` | `MCH_左ひじ` |
| `手首_L` | `左手首` |
| `手捩_L` | `左手捩` |
| `腕_L` | `左腕` |
| `親指先_L` | `左親指２_tip` |
| `人指先_L` | `左人指３_tip` |
| `MCH_人指１_L` | `左人指１` |

（`_R` 侧同理换成「右」。）替换要按旧名在整个文本里做，不能只替换 `Name=\"...\"` 形式，
链里的裸 `DefaultValue=\"骨名\"` 也要覆盖。

## 7. 琴键 rig 与钢琴初始化

1. 从现成钢琴的琴键 rig 导出图表文本，导进新琴键 rig。这个图表通常只有 3 个节点：
   `BeginExecution` → `Apply Float Channels To Curves` + 一个折叠节点，没有骨骼引用；
2. 编译、保存；
3. 打开序列，`assembly.initialize_instrument_control_rig(performer)`（内部是
   `unreal.KeyRipplePianoProcessor.init_piano(performer)`，两者等价）：
   - `UpdatePianoMaterials`：按每个材质槽名最后的键号建 `MAT_Key_<n>`，白键挂 `mat_key_white`、
     黑键挂 `mat_key_black`，写进 `/Game/Materials/`；
   - `InitPianoKeyControlRig`：建 `piano_key_root` 和每个键一个 float 控件；
   - `InitPianoMaterialParameterTracks`：给序列加材质参数轨。

   跑完琴键 rig 应有 88 个控件（`piano_key_root` + 87 个键），`Piano` 的 87 个材质槽都指向
   `MAT_Key_<n>`。保存序列、rig、关卡。

   调之前 `KeyMatWhite` / `KeyMatBlack` 必须已经填好——缺一个 `init_piano` 会直接返回、
   一个通道都不建。工具集入口会先查这两项，缺了在回执里明说。

**`/Game/Materials/MAT_Key_*` 是所有钢琴共用的公共材质**，清理演奏者时不要删这个目录，
只删这个演奏者自己的资产目录。

## 8. 生成动画

`.keyripple` 里存着三条**文件名**（animation / piano_key_animation / activity_curve），不是绝对路径。
读取端会先在 `.keyripple` 同目录找，再去它所在目录与上一级目录的子目录里按文件名找，
所以整套 `output/` 拷走、或者把报告和几个数据文件平铺到同一个文件夹里都能直接用，
**不用改字段，也不要改 `.animation` 的内容**。

```python
performer.set_editor_property("AnimationFilePath", keyripple_path)
unreal.KeyRippleAnimationProcessor.generate_all_animation(performer)
library.save_asset(sequence_path)
```

Python 里直接调 `KeyRippleAnimationProcessor` 最省事，不用解返回结构体。走 MCP 时用
`MusicDollToolset.MusicDollTools.GenerateKeyRippleAnimation`（不确定乐器就用自动分派的
`GenerateAllAnimation`），返回的 `success` / `errorCount` / `log` 能直接判成败，判断口径见 `workflow.md` 第 14 节。
旧二进制里可能没有这些工具——`unreal.MusicDollTools` 上属性不存在就退回 processor，别以为是自己调错了。

正常日志里能看到：

- 身体侧：`Total controls to process: 15`、`Total keyframes added to Sequencer: 12575`（量级随曲子变）；
- 琴键侧：`Wrote 32 morph target animations`（只有这段曲子用到的键）；
- 活动曲线写入一行 `Writing active curve from: ...`。

最后把序列播放范围设到覆盖整段动画：

```python
rate = 30
try:
    display_rate = movie_scene.get_editor_property("display_rate")
    rate = display_rate.numerator / display_rate.denominator
except Exception:
    pass
sequence.set_playback_start(0)
sequence.set_playback_end(int(duration_seconds * rate))
```

`MovieScene` 在 Python 里没有 `get_display_rate`，只能读属性或按 30 fps 兜底。

## 9. 验收

结构部分（能读到）：

- 演员是 `KR_<角色>`，父级 `KeyRippleUnreal`，子物体相对变换 0/0/1，都在 `players` 下；
- body 30 个形态键、32 个材质；keys 87 个形态键、87 个 `MAT_Key_*`；
- 身体 rig 有完整图表（节点数、IK 链、`CopyRotation` 权重）；新版比旧版多 5 个肘部相关控件，
  用同角色旧版对照或按实际列表核对；
- 琴键 rig 3 个节点、88 个控件；
- 序列里 body / keys 各有一条 Control Rig 轨道，身体控件有键、琴键形变通道有键。

必须作者目检的部分：手有没有落在琴键上、手指压下时琴键形态键有没有跟着动、小臂大臂扭转是否自然。
图表是从别的骨架搬来的，骨名换了，但极向量和扭转角度还是源乐手的参数；不对就按 `rig.json`
里的 IK 链和极向量重新校准。

## 10. 钢琴专属的坑

1. **公共琴键材质不能当私有资产删**：`/Game/Materials/MAT_Key_*` 被所有钢琴共用，删了会让所有钢琴掉材质。
   误删后从另一份同版本工程的同一路径把原始 `.uasset` 拷回，重载关卡即可恢复（运行时材质实例的父级
   会随关卡重载重新解析）。
2. **逐个保存材质会生成缩略图**：带渲染的编辑器里连续保存几十个材质，缩略图渲染会把显存吃满，
   12 GB 卡上实测 D3D `E_OUTOFMEMORY` 卡死。无头模式没有这个问题；有渲染时最后统一保存或分小批。
3. **静态网格子物体 attach 前要 `set_mobility(MOVABLE)`**，否则静默失败。
4. **`.keyripple` 三条字段是文件名**（不是绝对路径）：读取端按"同目录 → 子目录 → 上一级子目录"找，
   产物换个目录也能用；`.animation` 不要动。
5. **水晶钢琴顶点多**（四十多万），装配阶段先不放，等控制体系和动画都跑通再加。
6. **琴键 rig 的图表很小，但必须搬**：只建控件不搬 `FloatChannelsToCurves` 图表，形态键不会动。
