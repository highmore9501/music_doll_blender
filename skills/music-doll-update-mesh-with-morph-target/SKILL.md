---
name: music-doll-update-mesh-with-morph-target
description: 在 Unreal 里原地更新 MusicDoll 的骨骼网格（重导 FBX / 换新版 mesh），把 Morph Target 这条链路一起守住：确认形态键真的导入、核对并补齐 Skeleton 曲线元数据里的 Morph Target 标记、核对 Control Rig 有没有同名曲线，保存后冷启动复验。用于「更新 mesh」「重导网格」「换一版模型」「形态键没进来」「bend / shape key 不生效」「Skeleton 曲线元数据没同步」等场景。English — update a skeletal mesh in Unreal, reimport an FBX with morph targets, morph targets missing, shape keys do nothing, skeleton curve metadata out of sync.
---

# 更新 MusicDoll 的 Mesh（带 Morph Target）

## 这技能解决什么

更新一个已经存在的 SkeletalMesh 时，网格本身换对了不等于 Morph Target 链路通：
**形态键在 Mesh 上、Control Rig 里也有同名曲线，序列里甚至有关键帧，Morph Target 仍可能不动**——
只要 Skeleton 的曲线元数据没把这些名字标成 Morph Target 曲线，引擎就会把它们当普通属性曲线。

这条链路每层都可能是空的，而且多数时候**不报错、不写日志**：

| 层 | 要有什么 | 缺了会怎样 |
| --- | --- | --- |
| Mesh | `morph_targets` 里有这个名字 | 根本没有可驱动的形态键 |
| 曲线元数据 | Skeleton（或 Mesh）的 `FCurveMetaData.Type.bMorphtarget == true` | 曲线值不会进入 Morph Target 权重 |
| Control Rig | 有同名 curve，且这条求值链真的在执行 | 没有值能写进曲线 |
| Sequencer / 动画 | 驱动控件的轨道和该有的关键帧 | 曲线没值可写 |

本技能负责更新后逐层核对，并自动修复第二层（Skeleton 曲线元数据）。
Mesh 的导入、Control Rig 图的增删、序列通道的增删不在自动修复范围内，缺了会明确报出来。

## 什么时候不用它

- 从零搭一个新演奏者：用 `music-doll-assemble-in-unreal`。
- 在 Blender 里给吉他补推拉弦形态键：用 `music-doll-add-guitar-string-shapekey`。
- 只是导出/重导 FBX、判父级和贴图盘点：用 `music-doll-export-to-fbx`。
- 角色/乐器的骨名、骨架变了：那不是换 mesh 的事，按 New Skeleton / Retarget 另案处理；不要拿本脚本硬修。

## 先记住这个事实：预览能动 ≠ 曲线链路通

UE 的 Skeletal Mesh 预览面板是**直接写 Morph Target 权重**的，不经过曲线过滤。
所以「预览里拉得动 bend，一进序列就不动」并不矛盾，它恰好说明 Mesh 有形态键，但曲线到 Morph Target 这一段没接上。

引擎侧的关键代码路径（UE 5.8）：

- `FBoneContainer` 从 Skeleton 曲线元数据里读 `bMorphtarget`，给曲线加 `MorphTarget` 标志；
  Mesh 自己的 `UAnimCurveMetaData` 标志也会一起并进来。
- `FAnimInstanceProxy::UpdateCurvesToEvaluationContext` 只把带这个标志的曲线放进 MorphTarget 曲线集合，
  之后才由 SkeletalMeshComponent 变成 Morph Target 权重。
- FBX / Interchange 导入器给 Morph Target 写标记用的也是同一套接口：
  `USkeleton::AddCurveMetaData`，再把条目的 `bMorphtarget` 设为 true。

**「Mesh 上有一个 `AnimCurveMetaData` 对象」不等于它有内容。** 实测 Mavuika 吉他网格上就有这个对象，
但它的 `CurveNameList` 连一个名字都没有。不要只看对象是否存在、也不要只看预览。

## 开工前：确认与备份

### 1. 先定坐标

需要知道的只有这些，缺的不要猜：

- 要更新的 **Mesh 资产路径**（`/Game/.../Xxx`）——必须是这次真正被重导的那个资产，不是旧版、副本或别的 LOD 网格。
- **期望的 morph target 名单**——从新的 Blender 源里取 `shape_keys.key_blocks` 的名字（**不含 `Basis`**），
  或从更新前的 Mesh / 导出清单里拿。把名单填进配置的 `expected_morphs`。
  完全不填也能检查“已存在的形态键有没有元数据”，但发现不了“导入时漏了几个”。
- 可选的 **Control Rig 路径**。MusicDoll 乐器这类由 rig 把曲线写进形态键的 Mesh 才填；
  不归 Control Rig 管的 morph target 把 `control_rig` 留空，不要把“rig 里没有”一律当问题。
- 如果涉及新的形态键名称改变、增加，先看清：**名字变更不会自动带着 Control Rig 和序列一起换**。

### 2. 备份，记录哈希

在修改前复制到独立备份目录（不要覆盖旧备份）：

- Mesh（如果它会被重导）
- **Skeleton**（自动修复唯一会写的就是它）
- Control Rig（如果有）
- 使用这条链路的序列

`/Game/MusicInstructment/hippo_guitar/Mavuika_guitar_Skeleton` 对应磁盘上的
`<Project>/Content/MusicInstructment/hippo_guitar/Mavuika_guitar_Skeleton.uasset`。
备份后记 SHA256、文件大小、修改时间；修改完成后用来证明“只动了该动的文件”。

### 3. 处理编辑器

- 先查有没有 `UnrealEditor.exe`；**不要杀用户正开着的编辑器，也不要覆盖它没保存的状态**。
  用户开着就请对方保存并关闭，或等它退出。
- 自动化要开无头编辑器时，用能脱离 SSH 会话的启动方式（计划任务 / WMI），确认轮询器安装成功，记下 PID。
  收工时**只按自己的 PID** 关，别按名字全杀；结束后确认机器上没有残留 `UnrealEditor.exe`。
- 如果已经有一个装着作业轮询器的编辑器（用户的或你自己的），可以复用它跑**只读**检查；
  不要在它可能正编辑时自动改资产。

## 更新 Mesh 时

### 原地更新，不要另起一个新名字

更新应当落在**原来的资产路径和名字**上，这样 actor 上的组件、Control Rig 的绑定、
序列里的引用才会继续指向它。导入成 `..._New` / `..._v2` 再手动换引用，往往只改了某处，
其余地方还指着旧网格。

必须满足：

1. **导入类型是 SkeletalMesh**，不是 StaticMesh。
2. **使用现有 Skeleton**，不要在这时另建或替换 Skeleton。替换 Skeleton 会把今天要维护的曲线元数据一起换掉。
3. **打开形态键导入**。FBX 导入里对应的开关不是 `FbxImportUI` 本身的字段，而在
   `FbxImportUI.skeletal_mesh_import_data.import_morph_targets`；Interchange 这条路有
   `add_curve_metadata_to_skeleton`。不同的导入入口字段名不完全一样，按你的入口找“Morph Targets”和
   “Add Curve Metadata to Skeleton”。只改 `skeleton` 字段、不打开形态键开关，导进来就是 0 个形态键。
4. **导入后立刻数 Morph Target**。数量为 0 或比期望少，先回去修导入，不要指望后面的曲线修复能变出缺失的形态键。
5. **导入选项只管这次导入，不等于 Skeleton 已同步**。`import_morph_targets` 打开后仍可能只在 Mesh 上
   留/写元数据，或者旧 Skeleton 根本没有这些新名字；导入完成必须跑下面的检查。
   即使导入器的 `Add Curve Metadata to Skeleton` 开着，这条检查也值得跑——它不花多少时间，且能看到真实落点。

本项目实测过的两个坑：

- 用 `AssetImportTask` 人为塞 `FbxImportUI` 强制当骨骼网格时，同一份 FBX 的形态键从默认的 30 个变成了 0 个；
  默认 task 应优先，数不够再按导入链路的实际结果处理（详见 `music-doll-assemble-in-unreal` 的排障文档）。
- 只有形态键、没有蒙皮的网格会被 UE 当 StaticMesh 导，形态键静默消失。带形态键的零件要先保证在 FBX 里
  是带蒙皮的骨骼网格，导完以 `morph_targets` 的实际数量为准。

重导还可能同时重置/丢失 **socket、材质槽** 等。它们不在本技能的自动修复范围，但同样要看一眼；
别等挂件或材质不见了才发现。

## 核心步骤：检查，再修复，再冷启动复验

### 配置

复制 `scripts/morph_curve_config.example.json` 为 `morph_curve_config.json`，放在
`morph_curve_sync.py` 同目录（或设环境变量 `MORPH_CURVE_CONFIG` 指向它）：

```json
{
  "mesh": "/Game/MyCharacters/Example/Example_Body",
  "skeleton": "",
  "control_rig": "",
  "expected_morphs": ["shape_a", "shape_b"],
  "mode": "check"
}
```

- `skeleton`：通常留空，脚本直接取 Mesh 的 `skeleton`；填了就会校验，**不是同一个 Skeleton 会拒绝修复**。
- `control_rig`：可选。填了才有 Control Rig 曲线对账。
- `expected_morphs`：可选，见上。脚本会忽略大小写不同的 `Basis`，并把被忽略的名字写在报告里。
- `mode`：`check` 只读；`fix` 才补标记。永远先跑 `check`。

把脚本和配置放到 UE 的作业目录（两者同目录），用现有的轮询器投递。
`music-doll-assemble-in-unreal/scripts/ue_job.ps1` 只上传 `.py`，所以配置要单独 `scp` 一次为
`<RemoteJobDir>/morph_curve_config.json`；它会随脚本被读到。脚本必须运行在 **UE 的 Python 环境**里，
不是系统 Python。

### 脚本做什么

`scripts/morph_curve_sync.py` 依次做：

1. 读 Mesh 的 `get_all_morph_target_names()`；`expected_morphs` 给了就比对缺了谁、多了谁。
2. 确认 `mesh.skeleton` 存在；配置里写死的 Skeleton 若和它不是同一个，拒绝继续。
3. 读 Skeleton 的 `get_curve_meta_data_names()` 和每条的 `get_curve_meta_data_morph_target()`：
   - `missing_morph_curve_meta`：Mesh 上没有元数据条目的形态键；
   - `mesh_morph_flag_false`：有条目但标记为 false 的形态键；
   - 二者合起来就是 `needs_fix_count`。
4. 如果给了 `control_rig`，读它的 hierarchy 曲线，列出 Mesh 有但 rig 没有的名字。
   这是只读对账，**不会修改 rig**。
5. `mode=fix` 时，只对 `needs_fix_count` 里的名字：
   - **先** `skeleton.add_curve_meta_data(name, False)`（Python 签名第二个参数是 `transact`）；
   - **再** `skeleton.set_curve_meta_data_morph_target(name, True)`。
   `set` 不会自动新增条目，只调它不够。
6. 读回并确认所有 Mesh 形态键都有条目、都是 true，且没有误改其它已存在曲线的标记、没有丢条目，
   才 `EditorAssetLibrary.save_loaded_asset(skeleton, False)` 保存。任何一个读回检查不过都不保存。
7. 把完整报告写到工程 `Saved/MorphCurveSync/<Mesh名>.json`，任务结果里的 `report_file` 是路径；
   完整名单只在文件里（任务回执里是计数、差异列表和样本）。

修复是幂等的：已经全好时，`fix` 发现 `needs_fix_count == 0`，不写任何东西、不保存。
它**不删除** Mesh 上没有的旧曲线元数据（可能被共用这颗 Skeleton 的其它网格、或旧序列使用），
也**不修改** Mesh、Control Rig、序列或 `.uasset` 二进制。

### 结果怎么读

任务回执的 `result` 是脚本返回的 JSON，关键字段：

| 字段 | 含义 |
| --- | --- |
| `ok` | 本次要守的那层通过：Mesh 有形态键、期望名单没有漏、Skeleton 元数据修完/检查完完整、没有错误、该保存的已保存 |
| `fully_ready` | `ok` 且（配了 Control Rig 时）rig 曲线覆盖所有 Mesh 形态键；没配 rig 时等于 `ok` |
| `mesh.morph_target_count` | 实际导入的形态键数量 |
| `expected_morphs.missing_from_mesh` | 期望名单里有、Mesh 上没有的名字 |
| `expected_morphs.extra_on_mesh_count` | Mesh 上另有、但不在期望名单里的形态键数量（只警告，不自动删） |
| `skeleton.needs_fix_count` | 需要补元数据/改标记的数量 |
| `skeleton.missing_morph_curve_meta` | 没有元数据条目的名字 |
| `skeleton.mesh_morph_flag_false` | 有条目但 flag 不是 true 的名字 |
| `skeleton.added_count` / `flagged_count` | 本次真正新增的条目数 / 设为 true 的条目数 |
| `skeleton.saved` | `fix` 实际保存了吗；`check` 时通常为 `null` |
| `control_rig.mesh_morphs_missing_from_rig` | Control Rig 里没有同名曲线的 Mesh 形态键；属于需要另外接 rig 的警告 |
| `registry.skeleton_curve_name_tag` | Skeleton 的 Asset Registry `CurveNameList` 核对：标签里的曲线总数、有没有 Mesh 形态键不在标签里 |
| `warnings` | 不阻塞元数据修复、但不能当“全绿”的信息（例如 rig 缺曲线） |
| `report_file` | 完整报告（含所有名字）的磁盘路径 |

判定口径：

- `mode=check` 且 `ok=false`、`needs_fix_count>0`：正常，说明上一轮网格更新后没有同步元数据；
  备份确认后改 `mode=fix` 再跑。
- `ok=true` 但 `fully_ready=false`：元数据修好了，但 Control Rig 缺同名曲线，或 rig 加载/读取失败。
  不要把这种情况说成“形态键链路全部打通”。
- `expected_morphs.missing_from_mesh` 非空：Mesh 本身没导全，先回去修 FBX/导入，元数据修复不替它变出形态键。

## 验收：必须冷启动再看一次，必须分清数据与画面

1. 保存后**关掉执行修复的编辑器**，再起一个干净的编辑器（或让用户正常重开工程，确保不读内存缓存）。
2. 用同样的配置、`mode=check` 再跑一遍。通过标准：
   - `ok=true`、`fully_ready=true`；
   - `mesh.morph_target_count` 与期望数量一致；
   - `skeleton.needs_fix_count=0`、`missing_morph_curve_meta_after=[]`、`mesh_morph_flag_false_after=[]`；
   - 配了 rig 时 `control_rig.mesh_morphs_missing_from_rig=[]`；
   - `registry.skeleton_curve_name_tag.morph_names_missing_from_tag=[]`，即 Skeleton 的 Asset Registry
     `CurveNameList` 也包含这些名字。
3. 对过文件哈希：只修元数据时只有 Skeleton 的哈希变化，Mesh、Control Rig、序列应与修改前一致；
   进行了网格更新时，Mesh 本来就会变，Control Rig/序列不应被本流程改动，Skeleton 仅应按预期变化。
4. **最终变形画面由作者在编辑器里播放确认。** 无头 `-nullrhi` 里从序列读 Control Rig 曲线值可能是 0，
   连原本就能动的曲线也一样，不能用它判“不生效”。本技能的检查只证明数据链路齐了；
   请在序列里打开有形态键的关键帧（例如 Mavuika 的 `s2fret14bend`）看实际推弦。

如果数据全绿但画面仍不动，按下面顺序查，不要回头盲改元数据：

1. 场景里的 actor 用的是不是刚更新的那个 Mesh 资产？有没有重名副本？
2. Skeleton 标志是否仍为 true（冷启动后的 check 报告）；
3. 形态键的新名字是否在 Control Rig 里、对应曲线是否真的被执行到；
4. 序列是否绑定了这颗 Control Rig、驱动轨道有没有该有的通道和关键帧；
5. 最后才怀疑渲染/动画系统缓存，重启编辑器复现。

## 常见坑

- **Skeleton 不自动跟着 Mesh 更新。** 网格上补了或重导了新形态键，尤其不是通过导入器那次创建时，
  Skeleton 的曲线元数据很可能还是旧的；没有任何日志提示。
- **`set_curve_meta_data_morph_target` 不新增条目。** 对不存在的名字它什么都不做；必须先 `add_curve_meta_data`。
  `add_curve_meta_data` 已存在时返回 false，这不是错误；以读回结果为准。
- **只在 Mesh 上找元数据不够。** 引擎会并上 Mesh 自带的 `UAnimCurveMetaData`，但那是对象级别；
  实测 Mavuika 的网格虽有一个该类对象，内容却是空的。MusicDoll 统一把这层放在 Skeleton 上维护。
- **预览能拉不等于能播。** 预览直接设置权重，绕开了曲线标志过滤；不要在预览里“看起来能推弦”就宣布修好。
- **不要删旧曲线。** Mesh 删除或改名一个形态键时，旧 Skeleton 元数据、Control Rig 曲线和序列通道可能还在。
  保留它们并报告差异，不要在自动修复里顺手清理。
- **改过名字的形态键基本等于新链路。** 新名字有元数据也只是“可被曲线驱动”，Control Rig 和序列不会自动改用它；
  旧名字上的通道仍驱动旧形态键。
- **Control Rig 不只是“有 curve”。** 还要检查这条曲线是否真的被节点写值、执行链是否连到入口；
  这超出本技能的自动修复范围。
- **要求即时回执不等于修好了。** 保存成功只是写进内存/磁盘；冷启动检查和作者播放才是验收。

## 实测案例与文件

- 完整案例与数字：`references/mavuika-guitar-2027-01.md`。Mavuika 吉他 114 条 bend 的 Skeleton 元数据就是
  用本技能同一套原生接口补齐的，冷启动读回与资产登记标签都对得上。
- 脚本：`scripts/morph_curve_sync.py`
- 配置模板：`scripts/morph_curve_config.example.json`

相关：Blender 侧导出用的是 `music-doll-export-to-fbx`；从零组装/Control Rig 图表用
`music-doll-assemble-in-unreal`；Blender 侧吉他推拉键用 `music-doll-add-guitar-string-shapekey`。
