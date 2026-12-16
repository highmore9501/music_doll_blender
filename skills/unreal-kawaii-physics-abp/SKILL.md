---
name: unreal-kawaii-physics-abp
description: 给 MusicDoll 演奏者（或其它 UE 人物）的头发、裙子、围裙、丝带、尾巴等部位加 KawaiiPhysics 飘动动画蓝图。**只生成后处理 AnimBlueprint**：InputPose(InPose) → KawaiiPhysics×N → Output，编译保存并挂到 SkeletalMesh 资产的 Post Process Anim Blueprint 字段；不设组件 AnimClass。覆盖从 .blend 骨架找链根、按部位分组（RootBone + AdditionalRootBones）、参考项目 523 个 Kawaii 节点的参数、读回验收、旧 Slot 版批量迁后处理的要点。当用户说「给某某加头发/裙子飘动」「生成 kawaii 动画蓝图」「把所有人物头发衣物都加上物理」「给 skeletal mesh 挂物理蓝图」「加布料/丝带飘动」时使用。
---

# 给人物加 KawaiiPhysics 飘动动画蓝图（只做后处理版）

2026-12-15 用户定的规矩：**以后只生成后处理蓝图**。项目里的 Kawaii 蓝图已全部统一成后处理型（`InputPose` 进 → KawaiiPhysics → `Output Pose`），挂在 SkeletalMesh 资产的 **Post Process Anim Blueprint** 上；组件的 **Anim Class 留空**。不使用普通 Slot 型主动画 ABP。

后处理图在主 AnimInstance 和 ControlRig 层之后运行，取的是最终姿势。只有 ControlRig 轨道的舞台也能被它带起来（已用 PIE 实测），有 Sequencer 动画轨道时顺序是 animation → ControlRig → ABP。

## 先记住六条

1. **只做后处理动画蓝图（InputPose）**：`Input Pose(InPose) → LocalToComponent → KawaiiPhysics × N → ComponentToLocal → Output Pose`，写到 SkeletalMesh 资产的 `post_process_anim_blueprint` 属性上。**不**新建 Slot 型主动画图。
2. **不要设置组件的 AnimClass 为 Kawaii ABP**。后处理图是 `InputPose` 的，不能当主动画蓝图；而且引擎规定 Post Process 的类如果等于 `AnimClass`，会直接把 `PostProcessAnimInstance` 置空（UE 码 `NewMeshInstanceClass == *AnimClass` → `nullptr`），结果就是“没有任何效果”。正确状态：组件 `anim_class=None`，mesh 资产 `post_process_anim_blueprint=<ABP>_C`。设错时会看到 `component.get_post_process_instance()` 返回 `None`。
3. **只填链根**：一个 KawaiiPhysics 节点管一片区域，`RootBone` 填一条链最上端的骨，`AdditionalRootBones` 填这片区域其余每条链的根；**不是链中间的骨，也不是所有子骨**。一个节点里所有链共用同一组物理参数。
4. **先探测，别重复加**：看 mesh 是否已有 `post_process_anim_blueprint`、组件 AnimClass 现在是什么、骨架是什么。已有 Kawaii 就复用/询问，不要叠两层物理。备注：25 个旧 ABP 是原地转换的，图里还留着一个**断开的 Slot 节点**（历史残留，不接线、不影响编译）；判断是不是后处理型，要看 `LocalToComponent.LocalPose` 的输入是不是 `InputPose.Pose`，不能只看“有没有 Slot 节点”。
5. **持久化挂点只有 mesh 资产**。组件上的 `OverridePostProcessAnimBP` 是 transient，存 level 后不会留下。
6. 程序只负责「编译通过、链通、挂上、读回一致」；**飘得好看不好看由用户在编辑器里播放 Sequence/PIE 目检**，参数以用户观感为准。

## 文件与常用路径

- 脚本/文档都在本 skill 目录：
  - `scripts/ue_probe_performer.py` — 探测目标 actor、组件、mesh、AnimClass、mesh 后处理类和 Sequence 轨道
  - `scripts/ue_inspect_kawaii_abps.py` — 只读盘点工程里既有 Kawaii ABP 的物理参数
  - `scripts/blender_dump_bone_tree.py` — 用 Blender 无头导出骨架层级 `bone_tree.json`
  - `scripts/make_kawaii_groups.py` — 把骨架树 + regions 规格 → 可用的 config JSON（含 `--summary` 候选家族）
  - `scripts/ue_build_kawaii_abp.py` — **只建后处理** ABP、接 Kawaii 节点、编译保存、挂到 mesh，返回 report
  - `scripts/ue_verify_kawaii_abp.py` — 从 config 读回校验（会检查 LocalPose 的输入确实是 InputPose，还会确认组件 AnimClass 为空、后处理实例已建好）
  - `scripts/run_ue_python_job.ps1` — 往运行中的 UE 投 Python job 并等 JSON 结果（原子改名，避免轮询器抢读）
  - `scripts/run_kawaii_build_job.template.py` / `run_kawaii_verify_job.template.py` — job wrapper 模板
  - `examples/dafeiyu_regions.json` — 大肥鱼区域规格
  - `examples/dafeiyu_kawaii_config.json` — 由规格生成、实际用于建 `ABP_大肥鱼` 的 config
  - `references/reference-abp-physics.md` — 25 个参考 ABP、523 个 Kawaii 节点的参数盘点与选型；也记录了 2026-12-15 统一后处理迁移的现状
  - `references/ue-python-notes.md` — UE 5.8 Python 编辑 AnimGraph 的实测 API 与坑（含原地把 Slot 图改成后处理图的方法）
- 工程：`H:\stage_1\KeyRipple`（UE 5.8.4；编辑器正在运行的话**不要关闭**）。KawaiiPhysics 插件在 `Plugins/KawaiiPhysics`。
- 编辑器内 Python 通道：把脚本放到 `D:\kr_import\ue_jobs\*.py`（由 `Content/Python/init_unreal.py` → `kr_agent_boot.py` 轮询），结果写到 `D:\kr_import\ue_jobs\out\<同名>.json`。job 的名空间里 `__name__ == "ue_job"`，顶层 `result = ...` 会被写进 JSON。`run_ue_python_job.ps1` 可直接投并等结果。
- 新建一套 Kawaii 的产物只有两个 uasset：新 ABP（如 `/Game/MyCharacters/大肥鱼/ABP_大肥鱼`）和目标 mesh 资产（如 `/Game/MyCharacters/大肥鱼/大肥鱼_body`）。**只建 ABP + 挂 mesh 时不需要保存 level**；只有当你另外清过组件的 AnimClass（像 2026-12-15 的全项目迁移那样）才需要 `save_current_level()`。别顺手把用户其它草稿一起存了。

## 流程

### 0. 探测目标与现有挂法

1. 先找到目标：当前关卡里的 actor label（如 `大肥鱼_Body`）、Sequence 资产路径（如果有，如 `/Game/KR_Dafeiyu_Seq`）。不知道就查当前关卡 actor 的 label / 问用户，但别反复确认已知信息。
2. 复制 `scripts/ue_probe_performer.py` 一份，改顶上 `TARGET_ACTOR_LABEL`、`SEQUENCE_PATH`，作为 UE job 投进去。读结果：
   - `actor_found`、`mesh`、`skeleton`、`mesh_post_process_anim_blueprint`、`anim_class`、`anim_class_kawaii_node_count`、`mesh_post_process_kawaii_node_count`、`animation_mode`、`post_process_instance_class`
   - `sequence_bindings` 里目标 actor 的 track 类：`MovieSceneSkeletalAnimationTrack`？`MovieSceneControlRigParameterTrack`？
3. 判断：
   - mesh 已有后处理 Kawaii BP → **不要重复建**；用户只是要看效果就播放/调参数。
   - 组件 AnimClass 是含 Kawaii 的普通 ABP（旧用法）→ 要迁移成后处理（见下「旧 Slot 版迁后处理」），不要继续用它当主动画。
   - 组件 AnimClass 等于 mesh 的 post_process 类 → 设错了，清空 AnimClass（见第 2 条铁律）。`get_post_process_instance()` 会是 None。
   - 轨道里有没有 SkeletalAnimation 或 ControlRig 都不影响选型：**统一做后处理**。
4. 对比参考：`ue_inspect_kawaii_abps.py` 只读扫 `/Game/MyCharacters`（改 ROOT_PATH 即可）。2026-12-15 的记录与常用参数见 `references/reference-abp-physics.md`；最常用起点是 `damping=0.1, stiffness=0.05`（头发/丝带），裙摆 `damping=0.1, stiffness=0.3`。

### 1. 从 .blend 骨架拿到链根（通用人物都这样做）

1. 找到这个角色的 rig 源 `.blend`（MusicDoll 工程一般在 `H:\music_doll_blender\temp\rig_work\<名字>\` 或人物的工程目录；大肥鱼的在 `H:\music_doll_blender\temp\rig_work\dafeiyu\大肥鱼_rig.blend`）。
2. 用 Blender 无头跑 `scripts/blender_dump_bone_tree.py`，把骨架层级导出成 `bone_tree.json`：
   ```
   blender -b "<rig>.blend" --python scripts/blender_dump_bone_tree.py -- "<out>\bone_tree.json"
   ```
   （脚本只依赖 bpy，会导出 name/parent/children/head/tail/depth/descendant_count。）
3. **UE 骨骼名是 Blender 名把 `.` 换成 `_`**：`backHair_0_1.L` → `backHair_0_1_L`，`ahoge.001` → `ahoge_001`，`tail_ribbon_a.L.001` → `tail_ribbon_a_L_001`。scripts 都自动做了这个转换；你写 regions 时也可以直接填 Blender 名。
4. 先看候选家族：
   ```
   python scripts/make_kawaii_groups.py --bones bone_tree.json --summary
   ```
   常见命名：`backHair_*` / `sideHair_*` / `frontHair_*` / `ahoge*`（头发）、`Skirt_*`（裙）、`apron_*`（围裙）、`neck_ribbon_*` / `tail_ribbon_*`（丝带）、`tail_*`（尾巴）、`ear_*`（耳朵，默认不算头发衣物，可跳过）。其它角色可能是中文、日文、拼音命名——同一思路：**链根 = 该区域最靠上的那根骨（父骨不属于同一区域），它的所有后代都在这一条链里**。
5. 写 `regions.json`（格式见 `examples/dafeiyu_regions.json`）。每个 region 对应一个 Kawaii 节点。两种指定法：
   - `"prefixes": ["backHair_"], "excludes": [...]` — 自动选所有符合的骨，取链根。
   - `"roots": ["某根骨", ...]` — 手工指定链根。
   - 可选 `"primary"` 指定哪个根放 RootBone；功能上等价。
   - 同名参数从 `defaults.physics_settings` 继承（WorldDamping 0.8/0.8，Radius 3.0，LimitAngle 0.0），每个 region 覆盖 `damping`/`stiffness`。也可覆盖 `bone_forward_axis`、`simulation_space`、`dummy_bone_length`、`gravity`。
6. 生成 config，并做一次名字存在性 sanity check：
   ```
   python scripts/make_kawaii_groups.py --bones bone_tree.json --regions regions.json --out config.json --skeleton-uasset "<.../xxx_body_Skeleton.uasset>"
   ```
   大肥鱼：BackHair 25、SideFrontHair 17、Skirt 16、Apron 8、Ribbons 8、Tail 1 = **75 个链根**。
   - 别让同一条链同时出现在两个 group（重复物理）；生成器会拒绝链根重名。父子链覆盖它查不出来，要自己按区域分清楚。
   - 别把 `ear_*` 硬塞进头发；用户若要另加 group 或并进某组并说明。

### 2. 生成后处理 ABP 并挂到 mesh

config 的顶层字段（`examples/dafeiyu_kawaii_config.json` 是完整示例）：

```json
{
  "asset_name": "ABP_角色名",
  "package_path": "/Game/MyCharacters/角色名",
  "target_skeleton": "/Game/MyCharacters/角色名/角色名_body_Skeleton",
  "preview_skeletal_mesh": "/Game/MyCharacters/角色名/角色名_body",
  "target_mesh": "/Game/MyCharacters/角色名/角色名_body",
  "target_actor_label": "角色名_Body",
  "overwrite": false,
  "groups": [ { "name": "...", "root_bone": "...", "additional_root_bones": ["..."], "physics_settings": {"damping":0.1,"stiffness":0.05,"world_damping_location":0.8,"world_damping_rotation":0.8,"radius":3.0,"limit_angle":0.0}, "bone_forward_axis":"X_POSITIVE", "simulation_space":"COMPONENT_SPACE", "dummy_bone_length":0.0 } ]
}
```

1. 写一个 job wrapper（照 `scripts/run_kawaii_build_job.template.py` 复制，改 `CONFIG_PATH`），保存成例如 `H:\music_doll_blender\temp\build_<角色>_kawaii.py`。
2. 投给编辑器并等结果：
   ```powershell
   & "H:\music_doll_blender\skills\unreal-kawaii-physics-abp\scripts\run_ue_python_job.ps1" `
       -JobScriptPath "H:\music_doll_blender\temp\build_<角色>_kawaii.py" -JobName "build_<角色>_kawaii" -TimeoutSeconds 180
   ```
   （直接 Copy-Item 偶尔会被编辑器读文件时撞上 PermissionError；helper 用 `.tmp` 再改名避免这个。）
3. builder 做的事（不用手工开编辑器点节点）：
   - `AnimBlueprintFactory(parent_class=AnimInstance, target_skeleton=..., preview_skeletal_mesh=...)` 新建 `asset_name`；
   - 在 AnimGraph 里加 `InputPose`（节点名默认 `InPose`，builder 会检查）、`LocalToComponent`、N 个 `KawaiiPhysics`、`ComponentToLocal`，并按顺序接好：`InputPose.Pose → LocalToComponent.LocalPose → Kawaii[0] → … → Kawaii[last] → ComponentToLocal → Output Pose.Result`；
   - 每个 Kawaii 节点写 `RootBone`、`AdditionalRootBones`、`PhysicsSettings` 等，`compile_blueprint` 检查通过，保存 ABP；
   - 把 `generated_class(abp)` 写进 `target_mesh.post_process_anim_blueprint`，保存 mesh 资产。
   - **builder 没有 Slot 模式，也不会写组件 AnimClass / 保存 level。**
   - 检查报告：`result.ok == true`，`compiled == true`，`blueprint_status` 含 `BS_UP_TO_DATE`。
   - 测试用 `/Game/__KawaiiScratch` 时可把 `assign_mode` 临时设为 `"none"` 只建不挂（不经 config 示例暴露）；正常交付用默认的 `mesh_post_process`。
4. **重建/调参**：把 config 的 `overwrite` 改成 `true` 再投一次。builder 会先清掉 mesh 上旧的 post-process 引用（只在内存）、删旧资产、重建、重新挂新类并保存 mesh。如果旧 ABP 的编辑器页签开着导致删不掉，关掉页签或用新的 `asset_name`。
5. **绝对不要写组件的 `anim_class`**（也不要用 `OverridePostProcessAnimBP`，它是 transient）。挂点就是 mesh 资产上的 `post_process_anim_blueprint`。

### 3. 读回验收

用 `scripts/run_kawaii_verify_job.template.py` 做 verify job（同一份 config），投进去，确认 `result.ok == true`。它会检查：

- `blueprint_status` = `BlueprintStatus.BS_UP_TO_DATE`
- `node_classes`：`Root 1 / LinkedInputPose 1 / LocalToComponentSpace 1 / ComponentToLocalSpace 1 / KawaiiPhysics N`；`input_pose_name == "InPose"`
- `chain_ok == true`：每个 Kawaii 的 `ComponentPose` 来自上一节点，最后接 `ComponentToLocal`，再到 `Output Pose`；`LocalToComponent.LocalPose` 的输入必须是 `LinkedInputPose|Pose`；`Output Pose.Result` 来自 `ComponentToLocal|Pose`
- `kawaii_nodes[*].root_bone` / `additional_root_bones` 与 config 一致，`root_bone_total` 对
- `matches_config_group_count == true`；`missing_bone_names_in_skeleton_bytes == []`
- `mesh_matches_generated_class == true`
- 若当前关卡里有 config 的 `target_actor_label`：`component_anim_class` 为 `None`，`post_process_instance` 等于 `<ABP名>_C` 且 `post_process_instance_ok == true`
- `has_slot_node` 对**新建**后处理图应为 false；对旧的原地转换 ABP 会是 true（Slot 节点还在、但已断线，不影响）。只看 `chain_ok` / LocalPose 输入源。

然后请用户播放 `KR_Dafeiyu_Seq` / 当前 Sequence / PIE 目检。本机实测（2026-12-15）的 `ABP_大肥鱼` 全部通过；PIE 里只有 ControlRig 时：开后处理发束相对根骨最大转 5°～20°，关掉后处理对照为 0.000°，头仍在被 ControlRig 带着转。

### 4. 交付时向用户讲清楚

- 蓝图名字/路径、几个 Kawaii 节点各管哪些部位（根骨数）、damping/stiffness；
- 统一用后处理：引擎里它是 `post_process_anim_blueprint`，主实例（动画或 ControlRig 层）算完之后再算 Kawaii；`anim_class` 保持 None；
- 已经挂到 mesh 资产（不是组件 override），不用手动再指；
- 请用户播一遍看；如果飘得过头/太硬，改 config 的 `damping`/`stiffness` 后 `overwrite: true` 重建。

## 旧 Slot 版迁后处理（2026-12-15 已批量做过）

如果以后又遇到“以前用普通 Slot 型 Kawaii 主动画 ABP”的角色，有两条路：

- **推荐**：按上面的 builder 从空 ABP 新建后处理图，把 mesh 的 `post_process_anim_blueprint` 指向新建类，并清空关卡里组件的 AnimClass。旧 Slot ABP 保留或删除都行（不要两个同时生效）。
- **原地转换**（2026-12-15 全项目 25 个就是这么做的，保留全部原参数）：
  1. 打开 ABP 的 AnimGraph，确认形如 `Slot('DefaultSlot').Pose → LocalToComponent.LocalPose → Kawaii… → ComponentToLocal → Output Pose`，并确认 0 个 LinkedInputPose。
  2. `editor.create_node_from_name('Animation|LinkedAnimGraphs|InputPose', unreal.Vector2D(-1100, -200), [])`，确认节点内部 `node.name == 'InPose'`。
  3. 对 `LocalToComponent.find_input_pin('LocalPose')` 和 `Slot.find_output_pin('Pose')` 分别 `break_pin_links()`，再把 `InputPose.Pose` 接到 `LocalToComponent.LocalPose`。**Slot 节点留着不接线**（BlueprintEditorLibrary.remove_nodes 删不了 AnimGraph 节点；断开的 Slot 不影响编译）。
  4. `compile_blueprint`、确认 `status == BS_UP_TO_DATE`、`save_loaded_asset`。
  5. 设 mesh 的 `post_process_anim_blueprint = generated_class`，保存 mesh。
  6. 打开所有引用此 ABP 的关卡（AssetRegistry `get_referencers(abp_path, options)`，把 soft/hard/searchable 都打开），把仍然是该 ABP 的组件 `anim_class` 设为 None，`save_current_level()`。
  7. 读回验证：每个 ABP 的 `LocalToComponent.LocalPose` 输入源是 `LinkedInputPose|Pose`、Slot.Pose 无连接、从 Root 反向走链经过恰好全部 Kawaii 节点回到 InputPose；每个关卡重新加载后目标组件 AnimClass 为 None，`get_post_process_instance()` 返回对应 `<ABP>_C`。

**2026-12-15 迁移结果（全项目）**
- 26 个 Kawaii ABP 全部是后处理型：25 个原地转换（523 个 Kawaii 节点没变，编译全 UP_TO_DATE）+ 原有的 `ABP_大肥鱼`（6 节点）。
- 25 个 mesh 的 `post_process_anim_blueprint` 已设好（每个骨架 1 个 mesh，包括 BigCollection 里没放角色的 哥伦比娅/林尼/琴）。
- 16 张引用关卡里共清掉 97 个组件的旧 AnimClass：BigCollection(16)、Band(3)、ClassicMusic(18)、Jeht(3)、KR_HarpSolo(1)、KR_Nocturne_Stage(9)、KR_PianoSolo(4)、KR_RockBand(5)、KR_RockBand_EnvBackup(5)、KR_StringQuartet(9)、KR_StringQuartet_EnvBackup(9)、KR_TestStage_Furina(1)、KR_ZhengSolo(1)、KR_ZhengSolo_EnvBackup(1)、RocknRoll(6)、drummer(6)。
- 重新加载 16 张图核对：目标组件 AnimClass 残留 0；读到 mesh 后处理的组件共 119 个（含同 mesh 多实例）；BigCollection 的 24 个后处理实例在 tick 后全部建立。
- 大肥鱼自己的 `KR_Dafeiyu_Stage`：`大肥鱼_Body.anim_class` 为空，mesh 的 post_process = `ABP_大肥鱼_C`。
- PIE 运行时抽查 Band：转换后的 `ABP_辛焱` 链相对根骨最大约 174°、`ABP_Mavuika` 的 `_HairB-L-A05` 约 10.4°；同一 PIE 关闭后处理对照为 0.000°（`ABP_迪卢克` 的 stiffness=0.3 链末节约 0.08°，幅度很小但非零；`荧_B` 在该 Sequence 段落根骨未动，无法作为运行时对照）。抽 Kawaii 效果要看链条中后段——紧邻根的第一节本来只动一点点。
- 迁移前备份在 `H:\music_doll_blender\temp\kawaii_postprocess_migration_backup_20261215_2115\`（25 ABP + 25 mesh + 16 张 map + KR_Dafeiyu_Stage，manifest 有路径/大小）。
- 迁移时加载 ClassicMusic 导致引擎自动给 `/Game/MyCharacters/哥伦比娅/裙`（MaterialInstanceConstant）加 Clothing usage flag；已保存该材质，dirty 归零。

## 参数选择的快速表

| 部位（参考里的例子） | damping | stiffness | 说明 |
|---|---:|---:|---|
| 头发、丝带、细挂饰（最多数） | 0.1 | 0.05 | 最常用的轻柔起点（523 个节点里 158 个） |
| 裙摆 / 较重的布（迪卢克下襬、荧裙子） | 0.1 | 0.3 | 比头发挺 |
| 围裙 / 中等布 | 0.1 | 0.2 | 大肥鱼 apron 用这组 |
| 较挺的发束/衣物（胡桃发、芙宁娜 F、阿蕾奇诺） | 0.2 | 0.2 | 更硬更稳 |
| 很挺的衣摆（达达利亚衣、神里绫华 Q） | 0.1 / 0.6 | 0.5 | 高阻尼高刚度的极端例 |

公共值：`world_damping_location=0.8, world_damping_rotation=0.8, radius=3.0, limit_angle=0.0`；`dummy_bone_length=0`、`simulation_space=COMPONENT_SPACE`、`bone_forward_axis=X_POSITIVE`。参考里个别角色用 `radius=5`（茜特拉莉），有特殊需要再改。完整统计见 `references/reference-abp-physics.md`。

## 坑清单

- **不要把组件的 AnimClass 设成后处理 ABP**：Post Process 类 == AnimClass 时，引擎把 `PostProcessAnimInstance=nullptr`，结果一点效果都没有。检查 `get_post_process_instance()` 是否空。正确只设 mesh 的 `post_process_anim_blueprint`。
- **25 个已转换的旧 ABP 现在仍是 InputPose 后处理图，只是保留了一个断开的 Slot 节点**；不要再按“有 Slot 就是主 ABP”判断。看 LocalPose 输入源和实际上有没有 `LinkedInputPose`。
- **`abp.get_generated_class()` 不存在**（UE 5.8 Python）；用 `unreal.BlueprintEditorLibrary.generated_class(abp)`。
- **`BlueprintEditorLibrary.remove_nodes` 不收 AnimGraph 节点**（只接受 `UK2Node*`）。不要靠删节点改造；新建用空 ABP + builder；原地转换就留断开的 Slot 不动。
- **`FAnimNode_KawaiiPhysics` 是结构体副本**：`kawaii = node.get_editor_property('node')` 改完必须 `node.set_editor_property('node', kawaii)`。`AdditionalRootBones` 的元素类型是 `unreal.KawaiiPhysicsRootBoneSetting`，每项里面才是 `BoneReference`。
- **`AdditionalRootBones` 任一骨骼名无效会让整个节点被跳过**。Blender→UE 的 `.`→`_` 一定要转；拿不准用 `--skeleton-uasset` 做字节存在性检查；最终看编译状态与实例。
- **不要挑链尾当 RootBone**：KawaiiPhysics 从 RootBone 往下遍历所有后代。RootBone / AdditionalRootBones 应是每条链的根。
- **`graph.create_node_from_name` 的 action 名**：`Animation|LinkedAnimGraphs|InputPose`、`Animation|ConvertSpaces|LocalToComponent`、`Animation|SkeletalControls|KawaiiPhysics`、`Animation|ConvertSpaces|ComponentToLocal`。Pin 是 struct 包装：`find_input_pin('ComponentPose')`、`try_create_connection`、`list_connected_pins`、`get_owning_node`、`get_pin_name`；不要 `get_editor_property('pin_name')`。
- **`OverridePostProcessAnimBP` 是 transient**；写 mesh 资产的 `post_process_anim_blueprint` 才持久。
- **编辑器内 Python 通道的竞态**：直接 Copy-Item 偶尔被轮询器在复制中途读到 → PermissionError。用 `run_ue_python_job.ps1`（写 .tmp 再 Move-Item）。
- **文档里的路径不要在 Python 字符串里用反斜杠裸写中文目录**；用 raw string 或正斜杠。`unreal` 模块只在编辑器里存在；本地 `python -m py_compile` 只查语法。
- **清理**：测试用 ABP 放 `/Game/__KawaiiScratch`，最终 `delete_directory('/Game/__KawaiiScratch')`；不要删除 `D:\kr_import\ue_jobs\done` 或旧脚本；不要关闭编辑器。
- **别把 `bEnableWind`/重力/碰撞 limit 乱加**：参考普遍是 0/关闭/没用 limit；用户要更强的风感再另调。

## 2026-12-15 大肥鱼这次的成品（可对照）

- ABP：`/Game/MyCharacters/大肥鱼/ABP_大肥鱼`（类 `/Game/MyCharacters/大肥鱼/ABP_大肥鱼.ABP_大肥鱼_C`），10 个 AnimGraph 节点，6 个 KawaiiPhysics 节点；BackHair(25) / SideFrontHair(17) / Skirt(16) / Apron(8) / Ribbons(8) / Tail(1)，合计 75 个链根；参数见上表。
- 挂接：`/Game/MyCharacters/大肥鱼/大肥鱼_body` 的 `post_process_anim_blueprint` = 上述类；`大肥鱼_Body` 的组件 `get_post_process_instance()` 返回该类、`anim_class` 为 None；PIE 已确认只有 ControlRig 时也真的在算。
- config：`examples/dafeiyu_kawaii_config.json`；regions：`examples/dafeiyu_regions.json`。骨头树来自 `H:\music_doll_blender\temp\dafeiyu_ue\bone_tree.json`（734 根骨）。
- 中间探测输出在 `D:\kr_import\ue_jobs\out\`（如 `verify_dafeiyu_kawaii_abp.json`、`abp_dump_all.json`、`verify_all_kawaii_postprocess_abps.json`、`verify_all_migrated_maps.json`）。
