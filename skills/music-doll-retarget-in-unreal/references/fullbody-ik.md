# 目标 IK Rig 的全身 IK（FullBodyIK）

这份文件解释 `create_retarget_assets.py` 里 `fbik` 那一段在补什么、为什么这样补，以及在
UE 5.8 上实测到的行为。主流程见 `SKILL.md`。

## 它是什么

UE 5.6 起，「IK Rig」等于两半：

- **重定向链**：每条链的起止骨，Retargeter 靠它配对、搬旋转。
- **Solver Stack（IK 求解器栈）**：每个 solver 是一段 UStruct（老的 `UIKRigSolver` 类已废弃），
  `add_solver()` 收的是 UStruct 的完整路径，例如 `/Script/IKRig.IKRigFullBodyIKSolver`。

FullBodyIK 这个 solver 由三部分组成：

| 组成 | 含义 | 现实对应 |
|---|---|---|
| 根骨（solver start/root bone） | 求解从这个骨往下接管，它上面的骨完全不管 | 整个人偶挂在哪根骨上 |
| Effector / IK Goal | 每个「目标点」挂在某根骨上，solver 把骨拉过去 | 手、脚要放到的位置 |
| 每根骨的设置 | 转动刚度、单轴限位、preferred angles | 关节有多硬、能往哪边弯 |

IK Goal 是「对外的名字」：AnimBP、ControlRig、Retargeter 都是用 goal 名引用它的。
**链只有挂了 goal，IK 才会驱动它**；没有 goal 的链永远只能吃 FK。

## UE 自己生成的 rig 长什么样（UE 5.8 实测）

同一个工程里三份「Auto Create Retarget Chains + Auto Create IK」做出来的 rig：

| rig | 骨架 | solver 根 | root behavior / pull α | goals | 刚度 | 肘/膝 |
|---|---|---|---|---|---|---|
| 人偶源 rig | UE Mannequin | `pelvis` | FREE / 0 | LeftFootIK→`ball_l`、LeftHandIK→`hand_l`、右侧同理 | `pelvis` .95、`clavicle_*` .95、`foot_*` .85 | 肘 `lowerarm_*`、膝 `calf_*`：只给 90° preferred angle，三轴都是 FREE |
| MMD 目标 rig | 652 骨 MMD 角色 | `全ての親` | PRE_PULL / 1 | `手首_*_Goal`、`足先EX_*_Goal` | `全ての親` .95、`肩C_*` .95、`足先EX_*` .85 | 肘 `腕捩_*`：X/Y 锁、Z 自由；膝 `ひざD_*`：X 自由、Y/Z 锁 |
| Mixamo 源 rig | mixamo | `Hips` | FREE / 0 | LeftFootIK→`LeftToeBase` 等 | `Hips` .95、`*Shoulder` .95、`*Foot` .85 | 肘 `*ForeArm`：X/Z 锁、Y 自由；膝 `*Leg`：Y/Z 锁、X 自由 |

四条规律（前三条是看 UE 生成的 rig 读出来的，第四条是 2026-12 批量修复时实测出来的）：

1. **目标 rig 的 solver 根是骨架根**（`全ての親`），不是 retarget root（`腰`）。PBIK 只接管根骨以下的骨。
2. **肘/膝的铰链轴是每副骨架不一样的**——Mannequin 的肘膝都绕 Z 弯，MMD 角色的膝绕 X 弯。
   UE 是从骨架自己算的，不是照抄模板。**锁错轴等于把关节焊死。**
3. **源 rig 用「限位」还是「preferred angle」并不统一**：mixamo 源锁两轴留一轴再给 90°，
   人偶源三轴全 FREE、只给 90° preferred angle。两种都表示「这个关节只能往一个方向弯到 90°」，
   所以照抄时要连**意图**一起抄，不能只认 locked 那个字段。
4. **`root_behavior` 和 pull α 千万别照抄目标 rig 的老值**：PRE_PULL + pull 1.0 在
   「solver 根 = 骨架根」的骨架上会把整段躯干一起拖走。实测 `米娅古筝` 标准源：
   PRE_PULL 时左臂 20.11°，同一套资产只把 `root_behavior` 改成 FREE 就是 0.01°。
   同理 pull α 由源 rig 的 1.0 改成 0 后，`米娅古筝` 标准源从 26.84° 降到 3.66°。
   所以默认是 **FREE + pull 0**，与两条源 rig 自己的取值一致。

## 脚本补了什么

对每套资产（源 rig + 目标 rig），`fbik.mode: "copy"` 时：

1. **Goal**：源 rig 有哪些 goal 就建同名的；源 rig 没有 goal（例如人偶模板 rig）就按
   `*Arm` / `*Leg` 链的末端骨造 `<末端骨>_Goal`。goal 的骨位 = 目标同名链的末端骨，
   然后 `set_retarget_chain_goal(链名, goal名)` 把链挂上。`fbik.goals` 可以只建脚的（`legs`）
   或只建手的（`arms`），但已存在的 goal 不会被删，只是不再挂到链上。
2. **Solver**：`add_solver("/Script/IKRig.IKRigFullBodyIKSolver")`；根骨默认取骨架根
   （retarget root 沿父级走到顶），可用 `fbik.solver_root` 改成 `pelvis` 或具体骨名。
3. **Solver 设置**：标量（iterations / mass / max angle / over relaxation / allow stretch）照源 rig；
   `root_behavior` 默认 FREE、`global_pull_chain_alpha` 默认 0（原因见上面第 4 条）。
4. **Goal 设置**：`chain_depth`、`strength_alpha`、`pull_chain_alpha`、`pin_rotation` 照源 rig。
5. **每根骨**：默认 `limits: "copy"`——把源 rig 每条链上每根骨的设置，按「链内相对位置」
   搬到目标链的同位置骨上：
   - 刚度（rotation / position stiffness）照数值搬；
   - 源骨上「锁两轴」「有 preferred angle」都算铰链，但**只认链中间的关节**
     （第 1 根是肩/髋、最后一根是手/脚，必须能自由转，不能锁）；
   - **轴不照搬**：源骨架的肘膝绕哪个轴弯跟目标骨架无关，按目标 rig 自己的 retarget pose
     在那个关节上重算（`find_hinge(joint_index)`，上段方向 × 下段方向）；
   - preferred angle 的**角度大小**照搬（一般 90°），符号左右统一（`hinge_sign: "unified"`）；
   - 源链只有 1 根骨时（锁骨常见）映射到目标链的**最后一根**——那才是承重的那根。
   写之前先 `remove_bone_setting` 清掉旧设置，否则改配置重跑等于没改。
6. **接线**：Retargeter 里补一个 `Retarget IK Goals`（IK Chains op）作为 `Run IK Rig` 的子 op，
   `Run IK Rig` op 的链表由引擎按「有 goal 的链」自动生成。
   这个 op 默认**关**（`fbik.retargeter_op: "disabled"`），原因见下面「IK 到底参不参与烘焙」。

`fbik.mode: "auto"` 则直接调引擎的 `apply_auto_fbik()`——它只认已知模板，MMD/DAZ 这类自建骨架会
返回 `False` 且什么都不做，所以默认不用它。

## Retargeter 这边：三个反直觉的点

1. **`Run IK Rig` op 的 `ik_rig_asset` 不能用 `set_settings()` 改。**
   `FIKRetargetRunIKRigOpSettings::CopySettingsAtRuntime()` 明确把这个字段放进 `PropertiesToIgnore`，
   写进去会被静默丢掉。正确顺序：先 `set_ik_rig(TARGET, rig)`，再 `add_default_ops()`
   （op 的 `OnAddedToStack` 会取 retargeter 的目标 rig）；对已有 op 用 `assign_ik_rig_to_all_ops(TARGET, rig)`。
2. **光有 solver 和 goal 还不够，要有 `Retarget IK Goals` 子 op。**
   5.6+ 的 goal 位置是子 op（IK Chains）算出来写进 goal 容器的；`Run IK Rig` op 自己只做
   「solve 到既有 goal」。没有这个子 op，goal 容器是空的，`FindGoalByName` 拿到空指针直接返回，
   批量重定向的结果和纯 FK 一模一样（`ensure` 在 commandlet 里不打印）。
3. **`add_retarget_op()` 会把新 op 插到父 op 前面**，已有 op 的序号会变。
   插完要按名字/控制器类型重新找 `Run IK Rig` 的 index，不能沿用旧序号。

## IK 到底参不参与烘焙（实测）

重定向本身靠 FK 链把旋转搬过去；`Run IK Rig` op 打开后，IK 会在这之上把链末端拉到 goal 上。
goal 是按「源链的方向 + 源链的伸缩比例 × 目标链的静息长度」算的，所以目标骨长和源不同时，
IK 的结果与纯 FK 会差几度。

以 `琴`（209 骨 MMD 骨架）两套资产、各一条真实动画做端到端重定向，比较「源动画与产物的肢体方向夹角」：

| 配置 | 标准（人偶源） | mixamo 源 |
|---|---|---|
| 只有链、没有 solver | 5.48° | 4.88° |
| FB IK，IK op 关 | 5.48° | 4.88° |
| FB IK，IK op 开、限位 none | 8.62° | 5.50° |
| FB IK，IK op 开、限位 hinge（右肘符号写反） | 61.67° | 5.62° |

2026-12 在 KeyRipple 全量修复时又做了一轮拆解（70 套资产、每套一条真实动画、比 4~6 条链的方向角），
这回找到的是**两个会把整条腿/手臂拽歪的开关**，跟限位无关：

| 米娅古筝 标准源 | 左臂 | 右臂 | 左腿 | 右腿 | 最大 |
|---|---|---|---|---|---|
| IK op 开 + PRE_PULL + pull 1.0 | 20.11° | 7.71° | 10.42° | — | 20.11° |
| 同上但 `root_behavior: free` | 0.01° | 2.05° | 3.64° | 0.41° | 3.64° |
| 同上但 pull α 留 1.0 | 0.01° | 2.06° | 3.66° | 0.43° | 26.84°（另一帧） |

而「IK op 开」本身在另一批角色上也会出问题：`优菈` 右腿 41.74°、`芙宁娜` 标准 43.38°，
把 `Run IK Rig` op 关掉恢复到 6.91° / 4.5° 级别。原因还是 goal 把腿往目标点硬拉，
而膝被限位锁成单轴之后目标点够不到，求解器只好把髋一起拧过去。

所以三件事都是默认值：

- `root_behavior: "free"`、`pull_alpha: 0`（solver 设置照抄源 rig 的两个标量会踩上面第一条）；
- `limits: "copy"`（限位照抄源 rig 的意图，轴按目标骨架算）；
- `retargeter_op: "disabled"`（IK 结构与 goal 都齐，但**烘焙默认走纯 FK**）。
  UE 自己生成的 Retargeter 也是关的；要脚部固定、手贴道具再显式打开，并逐套验收。

### 为什么关掉 IK 反而对

目标骨架和源骨架的骨长比例一旦不同，goal 就无法同时满足「方向」和「位置」：IK 保位置就会牺牲方向。
重定向的目的本来就是搬旋转，方向一致性比链末端位置更重要；需要末端位置时那是动画层面的问题
（Foot IK、ControlRig 修正），不该在批量重定向这一步用 FK 的精度去换。

### 为什么人偶源 + 右臂会崩到 61°

把右臂逐帧摊开看（`AS_AirKiss` 第 15 帧，手肘折叠到源臂长的 61%）：

| | FK | IK（右肘 preferred angle 符号写反） |
|---|---|---|
| 上臂起点（肩） | (5.2, 4.9, 132.7) | (14.9, 14.1, 132.9) —— 被拽走 13 cm |
| 手 | (23.4, 21.6, 128.9) | (18.8, 28.3, 150.0) —— 高了 21 cm |
| 手到 goal 的距离 | 2.3 cm | 25.2 cm |
| 与源臂方向夹角 | 4.2° | 61.5° |

也就是说：肘被 preferred angle 逼着往反方向弯，够不到 goal，求解器只好把肩膀甚至上半身一起拧过去。
左臂同一帧是 3.2°，因为左肘符号恰好是对的。

逐项拆开验证过（同一副目标 rig 的干净复制品，只改右肘设置）：

| 右肘设置 | 右臂@15 帧 |
|---|---|
| 限位 X/Y 锁、Z 自由，preferred +90°（符号写反） | 61.54° |
| 同上但 preferred −90° | 8.95° |
| 不限位、不给 preferred angle | 4.06° |
| 完全不写这根骨的设置 | 4.06° |

所以 2026-12 之前默认 `limits: "none"`：只保留刚度，不写限位和 preferred angle。
现在默认改成 `limits: "copy"`，理由是：限位是**下游 IK 唯一能用的关节约束**，缺了就等于下游
把膝盖当球关节使；而只要 `root_behavior: free` + pull 0 + IK op 关，限位写进去不会影响烘焙结果
（同一套资产 `limits: none` 与 `limits: copy` 的验收角完全一样，逐套比对过）。

怀疑限位符号时，先用 `hinge_sign` 换三种策略（`unified` / `side` / `flip`）各验一遍再决定；
在 70 套资产上实测，符号策略对**烘焙**结果的影响在 0~3° 之间，不构成 61° 那种量级的问题——
61° 那次的根因是 IK op 开着 + PRE_PULL，限位符号只是最后一根稻草。

### 顺带排除的猜想：A-Pose / T-Pose 不一致

同一套资产的源 rig 与目标 rig 的重定向姿势（retarget pose）实测：

| 链 | 源（Mannequin）链方向仰角 | 目标（MMD）链方向仰角 |
|---|---|---|
| 手臂 | −48.95° | −35.78° |
| 腿 | −82.16° | −88.55° |

确实差 13°（人偶的 A-Pose 更深），但这不是 61° 的原因：FK 重定向以重定向姿势为基准，
这 13° 会被抵消掉（FK 实测 4.2°）；IK 的 goal 只用到链的**长度**与**当前方向**，也用不到仰角。
真正的原因是上面那条 preferred angle 符号。

## 什么时候需要真的开 IK

- 需要链末端被硬拉到目标位置（比例差很多、要脚部固定、手贴道具），或者要接 `Floor Constraint`、
  `Offset Goals`、`Speed Planting`、`Stride Warping` 这类基于 goal 的 op。
- 要在 AnimBP / ControlRig 里用这个 IK Rig 驱动角色（这时 rig 里必须有 solver 和 goal）。
- 只是想「把旋转搬到另一副骨架上」时，开不开都行；开了记得逐套验证。

## 附：读/写这些设置的 API 细节

- `IKRigController.get_num_solvers()` / `get_solver_controller(index)`；solver 的具体类型看
  `type(controller).__name__`（`IKRigFBIKController`）。
- `IKRigController.add_solver("<UStruct 路径>")` 返回栈序号。
- 根骨：`set_start_bone(name, index)`（`set_root_bone` 是旧名，5.8 已标 deprecated，但还能用）。
- `get_solver_settings()` / `set_solver_settings(struct)`、`get_goal_settings(goal)` /
  `set_goal_settings(goal, struct)`、`add_bone_setting(bone, index)` / `get_bone_settings(bone)` /
  `set_bone_settings(bone, struct)`。
- 读结构体字段用 `get_editor_property()`：直接属性访问（`settings.preferred_angles`）可能拿到默认值，
  看起来「设置丢了」，其实是读法不对。
