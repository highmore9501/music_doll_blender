# UE 5.8 Python 编辑动画蓝图的要点（实测）

以下均在 `H:\stage_1\KeyRipple`（UE 5.8.4，KawaiiPhysics 插件在 `Plugins/KawaiiPhysics`）的正在运行的编辑器里验证过。

## 编辑器内 Python 投递通道

- 工程 `Content/Python/init_unreal.py` 会加载 `kr_agent_boot.py`。它轮询 `D:\kr_import\ue_jobs\*.py`，用
  `namespace = {"unreal": unreal, "__name__": "ue_job", "__file__": job_path}` 执行，执行完把
  **namespace 里的 `result`** 写到 `D:\kr_import\ue_jobs\out\<job>.json`，脚本本身移到 `...\done\`。
- 脚本里可以直接 `result = {...}`（顶层变量）。也可以写 `if __name__ in ("__main__", "ue_job"): result = ...`。
- 文件可能被编辑器立刻抢读。直接 `Copy-Item` 到 jobs 目录偶尔会 `PermissionError: ... test.py`（job 失败并被移走）。
  `scripts/run_ue_python_job.ps1` 先写 `<name>.py.tmp` 再 `Move-Item` 改名，避免这个竞态；投完轮询 out/ 的 JSON。
- 用完的探测脚本和临时资产自己清理；临时资产放 `/Game/__KawaiiScratch`，最后
  `unreal.EditorAssetLibrary.delete_directory('/Game/__KawaiiScratch')`。平时不要动无关角色的 ABP 和用户的 level sequence。2026-12-15 的全项目“统一改后处理”是用户明确要求的迁移，动手前把 25 ABP + 25 mesh + 16 张 map + KR_Dafeiyu_Stage 备份到了 `H:\music_doll_blender\temp\kawaii_postprocess_migration_backup_20261215_2115\`。

## 读取 ABP / 节点 / 引脚

```python
abp = unreal.EditorAssetLibrary.load_asset('/Game/MyCharacters/大肥鱼/ABP_大肥鱼')
graphs = abp.get_animation_graphs()             # [AnimationGraph]
nodes = abp.get_nodes_of_class(unreal.AnimGraphNode_KawaiiPhysics, True)  # 第二个参数含子类
all_nodes = abp.get_nodes_of_class(unreal.AnimGraphNode_Base, True)
status = abp.get_editor_property('status')       # BlueprintStatus.BS_UP_TO_DATE 表示编译成功
```

`UBlueprint` 在 Python 里没有 `get_generated_class()`。要用：

```python
generated = unreal.BlueprintEditorLibrary.generated_class(abp)   # -> /Game/.../ABP_X.ABP_X_C
ok = unreal.BlueprintEditorLibrary.compile_blueprint(abp)       # 返回 bool
unreal.EditorAssetLibrary.save_loaded_asset(abp, False)
```

`abp.get_editor_property('target_skeleton')` 取骨架；生成类在 `abp.get_nodes_of_class` 等调用后才会刷新成新图。

## Pin 对象是 `FBlueprintGraphPin` 结构，不是节点属性

```python
input_pin = node.find_input_pin('ComponentPose')
output_pin = node.find_output_pin('Pose')
output_pin.try_create_connection(input_pin)      # 返回 bool
input_pin.break_pin_links()
input_pin.list_connected_pins()                  # 返回 FBlueprintGraphPin 数组
other.get_owning_node().get_class().get_name()
other.get_pin_name()
pin.get_pin_direction()                          # EGPD_INPUT / EGPD_OUTPUT
pin.get_pin_type_display_string()
```

不要用 `pin.get_editor_property('pin_name')`（不存在）。节点的 `get_node_title()` 对每个 Kawaii 节点都叫
"Kawaii Physics"；区分它们只能按 `abp.get_nodes_of_class` 的数组顺序 / 引脚连线 / RootBone。

## 增加节点：`unreal.BlueprintGraphEditor`

`UK2Node` 的增删 API 不适用 AnimGraph 的 `UAnimGraphNode_Base`（`editor.remove_nodes` 只收 `UK2Node*`）。
不要试图用 `remove_nodes` 删 Kawaii；**新建后处理图就从空 ABP 开始，只添加需要的节点**。给旧的 Slot 主动画图转后处理可以原地加 `InputPose`、接进 `LocalToComponent`、把原 Slot 断开留空（见下）。

```python
editor = unreal.BlueprintGraphEditor.get_graph_editor(graph)
node = editor.create_node_from_name('Animation|SkeletalControls|KawaiiPhysics', unreal.Vector2D(-700, 300), [])
```

实测可用的 action 名（UE 5.8.4）：

| action | 节点类 | 引脚 |
|---|---|---|
| `Animation\|LinkedAnimGraphs\|InputPose` | `AnimGraphNode_LinkedInputPose` | 出：`Pose`；节点属性 `node.name` 默认 `InPose` |
| `Animation\|ConvertSpaces\|LocalToComponent` | `AnimGraphNode_LocalToComponentSpace` | 入：`LocalPose`；出：`ComponentPose` |
| `Animation\|SkeletalControls\|KawaiiPhysics` | `AnimGraphNode_KawaiiPhysics` | 入：`ComponentPose`、`Alpha`；出：`Pose` |
| `Animation\|ConvertSpaces\|ComponentToLocal` | `AnimGraphNode_ComponentToLocalSpace` | 入：`ComponentPose`；出：`Pose` |
| `Animation\|...` 的 Root 已存在 | `AnimGraphNode_Root` | 入：`Result` |

新建 `AnimBlueprint` 的 AnimGraph 默认只有 `Output Pose` 一个节点。后处理图的连线：

```
InputPose.Pose -> LocalToComponent.LocalPose
LocalToComponent.ComponentPose -> Kawaii[0].ComponentPose
Kawaii[i].Pose -> Kawaii[i+1].ComponentPose
Kawaii[last].Pose -> ComponentToLocal.ComponentPose
ComponentToLocal.Pose -> Root.Result
```

`InputPose` 的节点名必须是 `InPose`（`AnimInstance` 找默认后处理输入节点用的就是这个名字），否则后处理实例拿不到输入姿势。

## 新建 AnimBlueprint

```python
factory = unreal.AnimBlueprintFactory()
factory.set_editor_property('parent_class', unreal.AnimInstance)
factory.set_editor_property('target_skeleton', skeleton)
factory.set_editor_property('preview_skeletal_mesh', preview_mesh)
abp = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
    'ABP_角色名', '/Game/MyCharacters/角色名', unreal.AnimBlueprint, factory)
```

这样建出来的资产父类干净、只含 Output Pose；不需要 `duplicate_asset` 别人的 ABP，也不会有残留的 53 个 Pose Driver 或 12 个旧 Kawaii 节点。

## 旧 Slot Kawaii 图原地转后处理（2026-12-15 全项目 25 个用过）

转换前形如 `Slot('DefaultSlot').Pose → LocalToComponent.LocalPose → Kawaii… → ComponentToLocal → Output Pose`。要保留所有 Kawaii 节点和参数时：

```python
input_node = editor.create_node_from_name('Animation|LinkedAnimGraphs|InputPose', unreal.Vector2D(-1100, -200), [])
assert str(input_node.get_editor_property('node').get_editor_property('name')) == 'InPose'
local_input = local_to_component.find_input_pin('LocalPose')
slot_pose = slot_node.find_output_pin('Pose')
local_input.break_pin_links()
slot_pose.break_pin_links()
assert input_node.find_output_pin('Pose').try_create_connection(local_input)
unreal.BlueprintEditorLibrary.compile_blueprint(abp)
unreal.EditorAssetLibrary.save_loaded_asset(abp, False)
```

- 原 Slot 节点留在图里但不接线（`slot_pose.list_connected_pins() == []`）；编译 `BS_UP_TO_DATE`，不影响后处理评估。不要试图用 `remove_nodes` 删它。
- 读回时从 `Root.Result` 反向走 `ComponentToLocal ← Kawaii… ← LocalToComponent ← InputPose`，每个 Kawaii 恰好走一遍；再确认 `LocalToComponent.LocalPose` 唯一输入是 `LinkedInputPose|Pose`。
- 之后把 `mesh.post_process_anim_blueprint = generated_class` 并保存 mesh；所有引用该 ABP 的关卡（AssetRegistry `get_referencers()`，选项把 `include_soft_package_references` / `include_hard_package_references` / `include_searchable_names` 都打开）里把组件 `anim_class` 清空、`save_current_level()`。只改 ABP 不清 AnimClass 的话，引擎因 PostProcess == AnimClass 会置空后处理实例，全部没效果。
- 25 个图总共 523 个 Kawaii 节点，转换前后数量一致；16 张图共清 97 个组件的 AnimClass，重新加载后残留 0。

## KawaiiPhysics 节点属性（FAnimNode_KawaiiPhysics）

```python
kawaii = node.get_editor_property('node')                  # 结构体副本，改完必须写回
bone = unreal.BoneReference(); bone.set_editor_property('bone_name', 'Skirt_C00_R00')
kawaii.set_editor_property('root_bone', bone)

setting = unreal.KawaiiPhysicsRootBoneSetting()
setting.set_editor_property('root_bone', bone)
extras = unreal.Array(unreal.KawaiiPhysicsRootBoneSetting)
extras.append(setting)
kawaii.set_editor_property('additional_root_bones', extras)  # 其余链根，不是所有子骨

physics = kawaii.get_editor_property('physics_settings')   # FKawaiiPhysicsSettings
physics.set_editor_property('damping', 0.1)
physics.set_editor_property('stiffness', 0.05)
# world_damping_location / world_damping_rotation / radius / limit_angle 同理
kawaii.set_editor_property('physics_settings', physics)

kawaii.set_editor_property('dummy_bone_length', 0.0)
kawaii.set_editor_property('bone_forward_axis', unreal.BoneForwardAxis.X_POSITIVE)
kawaii.set_editor_property('simulation_space', unreal.KawaiiPhysicsSimulationSpace.COMPONENT_SPACE)
node.set_editor_property('node', kawaii)                   # ← 必须回写
```

- `kp.to_dict()` / `dir()` 看不到未暴露字段；要排查结构体时用 `str(kp.export_text())`。
- `AdditionalRootBones` 里任何一根无效，整个 Kawaii 节点会被 `IsValidToEvaluate` 跳过。所以名字要准，
  别把不在本次骨架里的参考骨名抄过来。
- 一个 Kawaii 节点会在 RootBone 及其所有后代上模拟；同一条链不要被两个 group/节点重复覆盖（builder 会检查链根重名）。
- `Alpha` 不接线时默认 1。

## 挂到 Skeletal Mesh

```python
mesh.set_editor_property('post_process_anim_blueprint', generated_class)
unreal.EditorAssetLibrary.save_loaded_asset(mesh, False)
```

- **要保存的是 SkeletalMesh 资产的 `post_process_anim_blueprint`（持久化）**。
- 组件上的 `OverridePostProcessAnimBP` 是 `UPROPERTY(transient)`：编辑器里设上看起来生效，但存 level 不会留下。不要靠它交付。
- `unreal.BlueprintGraphEditor` / `BlueprintEditorLibrary` / `AnimGraphNode_KawaiiPhysics` 等类型在 Python 里均可直接用；
  枚举如 `unreal.BoneForwardAxis.X_POSITIVE`、`unreal.KawaiiPhysicsSimulationSpace.COMPONENT_SPACE`。
- 只新建 ABP + 改 mesh 资产时不需要保存 level（组件 AnimClass 本来就该是 None）。如果你清了关卡的 AnimClass，就必须保存当前关卡。

## 校验（实测可用的读回）

- `abp.get_editor_property('status')` → `BlueprintStatus.BS_UP_TO_DATE`；`compile_blueprint` 返回 True。
- 新建的 ABP 共有 `1 Root + 1 LinkedInputPose + 1 LocalToComponent + 1 ComponentToLocal + N Kawaii` 个节点；`has_slot_node=False`。原地转换的 25 个会多一个断开的 Slot，属正常（verifier 的 `has_slot_node` 是报告项，不是通过条件）。
- `mesh.get_editor_property('post_process_anim_blueprint') == generated_class`。
- 当前关卡对应组件的 `component.get_post_process_instance()` 返回类型是 `/Game/.../ABP_..._C`（在编辑器里改完就已建好实例）。
- 骨骼名可在 `*.uasset` 原始字节里做存在性 sanity check（builder/verifier 都做了）；真正权威的是编译状态和节点是否被跳过。
- PIE 数值抽查要抽链条中后段的骨（例如离根 3–6 节）相对根骨的转角；弯曲是逐节累积的，紧邻根的第一节本身可能只动 0.02°。同时做 `disable_post_process_blueprint=True` 的对照。2026-12-15 转换后在 Band PIE 抽到：`ABP_辛焱` 约 174°、`ABP_Mavuika` 的 `_HairB-L-A05` 约 10.4°，关闭后处理为 0.000°。如果被抽角色根骨根本没动（例如 `荧_B` 在该段没有轨道动作），那组数据不能说明问题，要换一段或换角色。
- 视觉/播放效果（飘得对不对、参数要不要调）**交给用户本人看**；程序只做到能编译、链通、挂上、读回一致。
