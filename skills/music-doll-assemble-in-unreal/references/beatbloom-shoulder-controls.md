# BeatBloom（架子鼓）肩部控件链与演奏者组装

本文适用于当前版本的 BeatBloom 鼓手。新版把上半身和左右肩关节也做成控件，HP 不再逐状态录制。
组装新鼓手、给已有鼓手补这五个控件、或改 Control Rig 图之前，先读这份文档；常规的网格导入、
演员搭建、序列绑定、生成动画仍按 [workflow.md](workflow.md) 和主 `SKILL.md` 做。

## 1. 链条长什么样

Blender 侧的控件对象名带演奏者后缀，例如 `upper_body_xinyan`、`left_shoulder_xinyan`、
`ext_left_shoulder_xinyan`。Unreal 插件侧用通用名，不带后缀。下表用通用短名：Blender 侧实际
加 `_<后缀>`，Unreal 侧照写。

| 控件 | 父级 | 作用 / 接线 |
| --- | --- | --- |
| `upper_body` | Blender 无父级；Unreal 为 `controller_root` | 世界空间跟随人物的上半身骨；不参与状态录制 |
| `left_shoulder` / `right_shoulder` | `upper_body` | 固定锚点，放在左右肩关节的旋转中心；不参与状态录制 |
| `ext_left_shoulder` / `ext_right_shoulder` | `upper_body` | 位置取同侧肩部锚点与手掌 `H_L` / `H_R` 的中点；不录制 |
| `HP_L` / `HP_R` | 对应 `ext_*_shoulder` | 固定极向量；退出逐状态和动画，只在导出/导入时记录一次当前位置 |

Blender 的 `upper_body` 没有父级，是因为它在 Blender 里直接读上半身骨的世界变换；Unreal 的
`upper_body` 挂在 `controller_root` 下，是因为 `controller_root` 是乐器层的静止根，图里仍把
`upper_body` 设成上半身骨的 global transform。不要把“Blender 无父级”误当成“Unreal 也必须有
父级”，也不要把 `controller_root` 归零或整体移动。

## 2. 哪根骨是上半身、哪根是肩关节，要现场识别

**不能按固定骨名写死。** 不同模型的命名、层级、左右写法都不一样。插件只保证控件和父子关系，
不会知道当前人物哪根是上半身骨、哪根是肩关节。

- `upper_body`：找**能带动胸廓和肩带的那根上半身骨**。MMD 常见是 `上半身2`，没有就用
  `上半身`；其它骨架可能是 `spine.002`、`chest`、`upperChest` 一类。判断时看锁骨/肩骨和手臂链
  挂在哪根躯干骨上，再看旋转它时胸、肩、袖子是否一起动。不要用颈骨、头骨、骨盆或腿骨。
- `left_shoulder` / `right_shoulder`：找**左右肩关节的旋转中心**。通常是上臂骨（MMD `腕.L/R`）
  的 head；如果模型有锁骨/肩骨（MMD `肩.L/R`），通常就是它的 tail。它不是手肘、不是手掌，也不是
  肩部网格表面的某一点。用 rest 姿势下的位置，不要用摆姿势后的位置。
- 左右不要只靠名字里的 `L` / `R` 硬猜；按骨架的左右侧和手臂链确认。模型左右命名反了或没有
  `L/R` 时，按实际手臂链归属。
- 识别结果写进交接记录（哪根骨对应 `upper_body`、哪根对应左右肩关节）。不要把骨名写回插件，
  也不要为骨名新增 UPROPERTY。

## 3. Blender 侧

- `setup_all_objects()` 会创建或修正 `upper_body`、左右 shoulder 锚点、左右 `ext_shoulder`，
  并把 `HP_L` / `HP_R` 从原来的父级改挂到对应 `ext_shoulder`，改挂时保持世界位姿。
- `beat_bloom_state_data` 里不再保存 HP：`save_state` / `save_rest_state` 只写 `H_L` / `H_R`
  （手部）和脚、`Head_Control`；旧文件里的逐状态 HP 会在 Setup、保存、加载、导出、导入时清掉。
- `.drummer` 的 `RECORDER_INFO` 里不再出现 `*_HP_L` / `*_HP_R`、`HP_Rest_L` / `HP_Rest_R`；
  HP 只在 `other_controllers` 里各有一条 `{"location": [...]}`。这是端到端的一次性快照，不是
  击打状态，也不是动画。
- 动画 JSON 的手部帧只有 `frame` / `position` / `rotation` / `state`，不再有 `pivot_position`。
  生成动画前会清掉 HP 的旧关键帧动作，保留驱动器。
- 默认骨名匹配不上时，按第 2 节现场识别后直接修 Blender 里的约束和锚点本地位置：
  `upper_body` 的两个跟随约束目标改成识别出的上半身骨；左右 shoulder 锚点摆到识别出的肩关节在
  `upper_body` rest 空间里的位置。不要重复造同名控件，也不要手改 `ext_shoulder` 的驱动表达式。

## 4. Unreal 侧

### 4.1 插件已经做了什么

`BeatBloomControlRigProcessor.cpp` 的 `SetupControllers` 现在会：

- 创建 `upper_body`，父级 `controller_root`；
- 创建 `left_shoulder` / `right_shoulder` / `ext_left_shoulder` / `ext_right_shoulder`，父级
  `upper_body`；
- 把 `HP_L` / `HP_R` 通过 `EnsureControl` 改挂到对应 `ext_shoulder`，保持世界位姿。

同一文件里，`SaveHandState` 只保存 `H_L` / `H_R`；`SaveAllState` 和 `LoadState` 的
`InsertCurrentPoseKeyframes` 不再包含 HP；`CheckObjectsStatus` 会把上面五个新控件和 HP 一起
列为预期控件。

`BeatBloomUnreal.cpp` 里：

- `InitializeControllersAndRecorders` 不再把 HP 放进 `HandControllers`；
- `GenerateRecordersForComponent` 不再生成逐状态 HP 记录器；`AddRestRecorders` 不再加
  `HP_Rest_L` / `HP_Rest_R`；
- `ExportRecorderInfo` 跳过旧的逐状态 HP 键，在 `other_controllers` 里写一次 `HP_L` / `HP_R`；
- `ImportRecorderInfo` 忽略旧 `.drummer` 的逐状态 HP 键，只从 `other_controllers` 读取 HP；
- `CleanupInvalidRecorderKeys` 会清掉旧版本留下的逐状态 HP 记录器键。

`BeatBloomAnimationProcessor.cpp` 不再读取 `pivot_position`，也不再给 `HP_L` / `HP_R` 写关键帧。

**C++ 插件不会自动改 RigVM 节点图。** 上面的改动只保证控件存在、父子关系正确、数据接口对得上；
每个角色的 Control Rig 资产仍要按下面的接线，图由 UE Python / `RigVMController` 编辑并保存。

### 4.2 RigVM 图要补什么

每个鼓手的 Control Rig 资产至少要确认下面四段，顺序不能反：

1. **读上半身骨**：每帧取第 2 节识别出的上半身骨的 global transform，设给 `upper_body`。
   不要用颈骨、头骨或骨盆代替。
2. **摆肩部锚点**：把 `left_shoulder` / `right_shoulder` 放在第 2 节识别出的左右肩关节位置。
   可以按 rest 姿势写它们的初始局部变换（父级是 `upper_body`，所以会跟着上半身走），也可以每帧
   从肩关节骨读 global transform 再设给锚点。两者选一种，不要同时写。锚点不录制、不做逐状态动画。
3. **算 ext_shoulder**：位置是肩部锚点与同侧手掌的中点。可以在 UE 里用 `SetExtControl`，把
   Position A 设为同侧 `shoulder` 锚点、Position B 设为同侧 `H_L` / `H_R`、Weight 设为 `0.5`。
   朝向要照 Blender 的约束语义核对：Blender 的 `ext_shoulder` 用 Locked Track 让本地 X 轴指向
   `upper_body`，并锁定 Z 轴；手掌只参与中点位置，不是朝向目标。
   **不要照抄 KeyRipple 肘部链的朝向做法**：KeyRipple 的 `ext_elbow` 指向的是同一根手指，而
   BeatBloom 的 `ext_shoulder` 朝向目标是 `upper_body`。如果 `SetExtControl` 的朝向模式和 Blender
   不一致，就用单独的变换/朝向节点补齐，不能只看位置对不对。
4. **执行顺序**：`upper_body → 左右 shoulder 锚点 → ext_left_shoulder / ext_right_shoulder →
   手臂 IK（HP）→ 手掌 / 手指`。ext 必须在手臂 IK 和 HP 求值之前更新。设 `upper_body` /
   `ext_shoulder` 时把 `bPropagateToChildren` 打开，否则 HP 不会跟着 ext 走。

HP 本身不再做逐帧动画。导入 `.drummer` 时，`other_controllers` 里的 `HP_L` / `HP_R` 会写进
资产的初始值和当前值；之后它只作为 `ext_shoulder` 的子级极向量使用。

### 4.3 常见坑

- **只建了控件，没接图**：Setup 后五个控件都在、父子关系也对，但 `upper_body` 不跟上半身骨、
  `ext_shoulder` 不落在中点，画面仍然不对。要检查 RigVM 图的执行链，不是只看控件列表。
- **把 HP 当逐状态记录器**：旧版本里 `RECORDER_INFO` 有很多 `*_HP_L` / `*_HP_R`；新版会跳过这些
  键，只读 `other_controllers` 里的一次性位置。不要再往状态里加回 HP。
- **直接抄 KeyRipple 的肘部图**：两者链形状像，但 `ext` 的朝向目标不同。KeyRipple 的
  `bBlenderDampedTrack` 是给“位置 B 同时是朝向目标”的肘链用的；BeatBloom 的朝向目标是
  `upper_body`，照抄会把 `ext_shoulder` 的朝向接错。
- **改挂 HP 时丢了世界位姿**：C++ 的 `EnsureControl` 改挂时会保持 global transform；如果自己用
  别的代码改父级，必须像 Blender 一样保持世界位姿，并把父级逆矩阵/偏移处理干净。
- **UE C++ 编码**：源文件必须是 UTF-8 带 BOM + LF。补丁工具可能去掉 BOM；改完逐文件检查前
  3 字节是 `EF BB BF`，并确认没有 CRLF。Build 成功后也要重新加载资产检查控件和图；编译通过
  不等于运行时生效。

## 5. 验收与交接

Blender 侧至少自己跑并留证据：

1. 旧 `.blend` 副本上跑 `setup_all_objects()`，`beat_bloom_state_data` 的击打状态和 `rest` 里
   都没有 `HP_L` / `HP_R`。
2. 导出 `.drummer`：`RECORDER_INFO` 没有逐状态 HP；`other_controllers` 有 `HP_L` / `HP_R`
   各一条 `location`。
3. 导入旧 `.drummer`：逐状态 HP 被忽略，不会重新写进骨骼状态。
4. 生成一份带动画的数据：HP 不再有旧关键帧动作，手部 `H_L` / `H_R` 仍有关键帧。
5. Setup 前后、导出/导入前后，HP 的世界位姿保持不变；HP 父级是 `ext_left_shoulder` /
   `ext_right_shoulder`。

Unreal 侧至少检查：

1. Build 成功（`Total execution time`，没有 `error C` / `error :`；无关的 C4996 警告可记录）。
2. Setup 后五个新控件存在，父级正确；HP 父级是对应 `ext_shoulder`。
3. 旧逐状态 HP 记录器键被清理或忽略；导出 `other_controllers` 里有 HP 的一次性位置。
4. RigVM 图有第 4.2 节的四段，执行顺序正确，保存后重新加载仍在。
5. 没有真正进编辑器操作、没有逐帧求值或视觉检查时，交接里明确写“未做运行时/视觉验证”，
   不要把编译通过或静态核对写成运行时已验收。
