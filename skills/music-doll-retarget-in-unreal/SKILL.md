---
name: music-doll-retarget-in-unreal
description: 在 Unreal 里把外部动画重定向到某个角色骨架上：先问清动画资产在哪、每批动画挂在哪个 Skeleton，再识别目标骨架的脊柱/手臂/腿/头颈该用哪起止骨，最后用脚本批量建 IK Rig + IK Retargeter 并做数值验收。建目标 IK Rig 时会一并补上源 rig 的 FullBodyIK（根骨、四肢 effector、各关节的 FullBodyIK bone settings），并接进 Retargeter 的 Run IK Rig op。支持任意数量的动画源（不是只针对某一两个包），也适用于非 MusicDoll 的普通角色。当用户说「把这些动画套到这个角色身上」「给这个角色做 retarget」「mixamo / 动作包的动作用到我的人物」「IK Rig / IK Retargeter 怎么建」「retarget 完手臂是歪的」「重定向动画放哪」「全身 IK / FullBodyIK 没复制过来」时使用。English trigger phrases — "retarget these animations onto this character", "set up an IK Rig and IK Retargeter", "retarget mixamo animations", "the retargeted arms are wrong", "the full body IK solver is missing".
---

# 把外部动画重定向到角色骨架（Unreal）

## 这个 skill 做什么

给定「一批动画」和「一个角色」，产出可复用的重定向资产，之后把这批动画批量转成角色骨架上的
AnimSequence。

一套重定向资产 = **源 IK Rig + 目标 IK Rig + IK Retargeter**。源 IK Rig 描述动画从哪副骨架来，
目标 IK Rig 描述角色的链怎么切，Retargeter 负责把两边对上。**有几副源骨架就要有几套**——两批动画
如果挂在同一个 Skeleton 上，一套就够；三批动画挂三副骨架，就要三套。

## 开工前必须先问用户的三件事

不要在没确认这三件事之前动手建资产：

1. **动画资产在哪个目录**（`/Game/...` 路径即可）。拿到后自己扫一遍，把每个 `AnimSequence` 的
   `skeleton` 读出来，按骨架分组——**分组结果就是「要做几套」的答案**，不是靠猜。同时记下每组里
   一条能当验收样本的动画（有明显肢体动作的，别拿 T-pose 或原地待机）。
2. **每个源骨架有没有现成的 IK Rig**（`IKRigDefinition`，且它绑的网格用的是这个 Skeleton）。
   有就复用；没有就得先建一个源 IK Rig（绑同骨架的任意网格），否则 Retargeter 选不了源。
3. **目标角色是谁**：身体网格路径、以及能读骨名的 ControlRig（为什么需要它，见「识别」一节）。

用户如果只说了「动画在 X 目录」和「角色是 Y」，这三条里第 2、3 条自己查，别反问。

## UE 里「链」到底指什么

Retargeter 不认「手臂」这种概念，它只认**一串骨**。IK Rig 里每条链就三个值：

| 值 | 含义 | 谁提供 |
|---|---|---|
| 链名 | 字符串，靠它和源 rig 的同名链配对 | **源 rig 有什么名字，目标就用什么名字** |
| 起始骨 | 这串骨的第一个（靠近躯干） | 目标骨架的骨名 |
| 结束骨 | 这串骨的最后一个，必须**是起始骨的子孙** | 目标骨架的骨名 |

Retargeter 用 Exact 自动映射时按名字配对，所以顺序是反的：**先看源 rig 有哪些链名，再给目标按这些
名字填骨**。名字对不上只能手工 `set_source_chain`。

UE 默认模板（人偶、mixamo）里固定是这几条，可以照着理解每个名字对应的身体部位：

| 链名 | 覆盖范围 | 对应现实部位 |
|---|---|---|
| `Spine` | 骨盆上方到颈下 | 腰→胸的整段躯干 |
| `Neck` | 颈 | 脖子（有的源把颈并进 Head，见下） |
| `Head` | 头 | 头骨 |
| `LeftClavicle` / `RightClavicle` | 肩带 | 锁骨（很多人省掉这条，直接从上臂起） |
| `LeftArm` / `RightArm` | 上臂→手 | 整条手臂 |
| `LeftLeg` / `RightLeg` | 髋→脚 | 整条腿（末端到脚掌或脚尖，见下） |

另有三个不属于链、但同样要填对的设置：

- **Retarget Root（骨盆骨）**：整副骨架的位移基准。填错会让角色整体偏移或原地漂移。
- **Retarget Pose（重定向姿势）**：目标骨架的静息姿势。源和目标一个是 T-pose 一个是 A-pose 时，
  必须对它做一次 auto-align，否则四肢会带一个每帧恒定的 30° 以上的偏差。
- **IK Goals**（`LeftFootIK`、`LeftHandIK` 之类）：手/脚这些 effector 的落点，属于 FullBodyIK solver，
  不是链的必填项，但**目标 rig 没有 goal 就没有任何 IK**——Retargeter 的 `Run IK Rig` op 无从执行，
  下游 AnimBP / ControlRig 也没有可引用的目标点。见下一节。

Retargeter 的默认 op 栈（`add_default_ops()` 生成的 5 条）各自依赖什么：

| op | 干什么 | 依赖的参数 |
|---|---|---|
| Pelvis Motion | 用骨盆位移带动整体 | Retarget Root（骨盆骨） |
| FK Chains | 按链逐骨搬旋转 | 每条链的起止骨 |
| Run IK Rig | 跑目标 IK Rig 的 solver | 目标 rig 要有 solver + goal，且栈里有一个 `Retarget IK Goals` 子 op 替它算 goal 位置；都齐了才会真的求解，缺了就静默跳过（结果与纯 FK 相同） |
| Root Motion | 根运动 | `Source Root` 填源骨架的骨盆（如 `Hips`）；**`Target Root` 一律设成 `None`**，见下 |
| Remap Curves | 曲线重映射 | 曲线名（可视性之类，可留空） |

### `Root Motion` op 的 `Target Root` 必须设成 `None`

选中 op 栈里的 `Root Motion`，右侧 Details 的 `Bones` 里：`Source Root` 是源的骨盆骨（`Hips`），
**`Target Root` 设成 `None`**。这一栏不是必填项，留空就是这套资产的正常状态。

留空之后这条 op 没有可驱动的目标骨，重定向日志会打一条：

```
Root Motion Remap Op, missing target root bone None.
```

**这是预期结果，不是报错**，看到它可以继续。

两个容易混的东西：

- `Target Root`（本条）在 `Root Motion` op 里，填的是「根运动往哪根骨上搬」。
- `Retarget Root`（也就是 `Pelvis Motion` op 里的骨盆骨，例如 `腰`）是整副骨架的位移基准，**那个必须填对**，
  填错会整体偏移或漂移。

填了 `Target Root` 的代价：它的位移会往子骨传，而旁边的 `Propagate To Non Retargeted Children` 是勾着的，
没参与重定向的子骨（裙摆、飘带、挂在根骨上的配件骨）会跟着一起被拽走，常见的表现是腰上的配件被拉成
长条飞出身体。所以这批角色不做根运动时，`Target Root` 留 `None` 最省事。

建链时先想清楚「这条链是 FK 搬旋转，还是要挂 IK goal」——纯搬旋转只需要链；要用 IK（脚部固定、
手贴道具、AnimBP 里驱动）就必须有 goal 和 solver，也就是下一节说的全身 IK。

## 识别：agent 的活

难点全在这一步——把「手臂」翻译成目标骨架上的两个具体骨名。骨架命名千差万别，但套路就几种：

| 风格 | 肩带 | 上臂 / 前臂 / 手 | 髋 / 膝 / 踝 / 脚 |
|---|---|---|---|
| MMD（左/右前缀） | `左肩P` `左肩` `左肩C` | `左腕` `左ひじ` `左手首` | `左足` `左ひざ` `左足首` `左つま先` |
| MMD（`_L`/`_R` 后缀） | `肩P_L` `肩C_L` | `腕_L` `ひじ_L` `手首_L` | `足_L` `ひざ_L` `足首_L` `つま先_L` |
| Mixamo | `LeftShoulder` | `LeftArm` `LeftForeArm` `LeftHand` | `LeftUpLeg` `LeftLeg` `LeftFoot` `LeftToeBase` |
| UE Mannequin | `clavicle_l` | `upperarm_l` `lowerarm_l` `hand_l` | `thigh_l` `calf_l` `foot_l` `ball_l` |
| DAZ / Genesis | `Collar_L` | `MCH_arm_L` / `ShldrBend_L`、`ForearmBend_L`、`Hand_L` | `ThighBend_L` `Shin_L` `Foot_L` `Toe_L` |
| DAZ 控制版 | `c_shoulder_l` | `arm_l` `forearm_l` `hand_l` | `thigh_l` `leg_l` `foot_l` `toes_01_l` |

照着这张表猜能对一大半，但**必须用父级关系和蒙皮权重双重验证**，因为：

- 有的模型有 `MCH_` 辅助骨（父级链是 `MCH_左腕 → MCH_左ひじ`，而 `左腕`/`左ひじ` 是叶子）。
- 有的模型左右父级挂反了（实测某角色右臂挂在左锁骨下）。
- 有的模型腿只有 `足D → ひざD → 足首D → 足先EX`（D 链），没有 `足/ひざ/足首`。

最后一条是 2026-12 在 KeyRipple 上翻车的地方：MMD 模型**两套腿链同时存在**，
`足/ひざ/足首/つま先` 和 `足D/ひざD/足首D/足先EX` 都成链、都叫「腿」，
但蒙皮权重几乎全在 D 链上。按名字挑链会挑到普通链：骨骼会动、**网格不动**，
数值验收（比肢体方向夹角）还照样合格——因为验收比的是骨头，不是网格。

所以做法固定为：**先导骨名、父级、每根骨的蒙皮权重，再从末端骨往上走**，而不是按名字直接填。

```
手骨 → 父级 … 直到父级是锁骨/肩带骨，那根就是上臂起点
脚/脚尖骨 → 父级 … 直到父级是髋，那根就是大腿起点
颈骨的父级 = 脊柱链的终点（这样 上半身2/3 有几个都能覆盖）
```

腿有并行链时，**把每个「起点是终点祖先」的组合都列出来，取链上权重总和最大的那条**
（`plan_chains.py` 已经这么做，核对表里会打出每条候选的权重，例如
`左足D→左足先EX=531.9 / 左足→左つま先=0`）。权重全为 0（读不到权重）时才退回按名字的优先级。

左右两侧分别算，不要假设对称——实测同一个角色左腿挑了 D 链、右腿挑了普通链，
最后只有一条腿在动。

## 目标 rig 的全身 IK（FullBodyIK）不能省

UE 5.6 起，「IK Rig」是「重定向链 + Solver Stack」两半。一套只有链的 rig 能搬 FK，但没有 IK：
链上没有 goal，`Run IK Rig` op 跑不起来，AnimBP / ControlRig 也拿不到手、脚的目标点。
UE 自己用「Auto Create Retarget Chains + Auto Create IK」生成的 rig 一定带一个 FullBodyIK solver：

| 组成 | 内容 | 脚本的做法（`fbik.mode: "copy"`） |
|---|---|---|
| 根骨 | 求解从哪根骨往下接管 | 默认取骨架根（retarget root 沿父级到顶） |
| Effector / goal | 手、脚的目标点 | 照源 rig 的 goal 名建，骨位 = 目标同名链的末端骨 |
| 关节设置 | 刚度 / 单轴限位 / preferred angle | 逐链、逐骨照源 rig 抄（`limits: "copy"`），轴按目标骨架重算 |

四个踩过的点：

- **`Run IK Rig` op 必须有一个 `Retarget IK Goals` 子 op 才会真的求解**：goal 位置是这个子 op 算出来的，
  没有它 goal 容器是空的，结果和纯 FK 一模一样、还不报错。
- **源 rig 的关节设置必须逐链照抄，不能只抄首尾**：源 rig 在**链中间那根骨**上（前臂、小腿）
  写着「两个轴锁死、一个轴自由、preferred angle 90°」，这才是肘/膝唯一的约束。只抄根/锁骨/脚的刚度，
  膝盖在下游 IK 里就是个球关节，往哪边都能折。`limits: "copy"` 按「链内相对位置」逐骨搬：
  刚度照数值、限位只认链中间的关节、**轴不照搬**（源骨架绕哪个轴弯跟目标无关，按目标自己的
  retarget pose 重算）、preferred angle 的大小照抄、左右符号统一。
- **`root_behavior` / pull α 别照抄**：solver 根是骨架根时，PRE_PULL + pull 1.0 会把整段躯干一起拖走。
  实测同一套资产 PRE_PULL 左臂 20.11°、改成 FREE 是 0.01°；pull 由 1.0 改 0 从 26.84° 降到 3.66°。
  默认 **FREE + pull 0**。
- **改配置重跑前不清旧设置等于没改**：solver 一建好就会给每根骨自动加一条默认设置，`add_bone_setting`
  不会覆盖已有的，所以脚本每次先 `remove_bone_setting` 清一遍。

实测（`琴`，两套源各一条动画；比较源与产物的肢体方向夹角）：

| 配置 | 标准（人偶源） | mixamo 源 |
|---|---|---|
| 只有链、没有 solver（改造前） | 5.48° | 4.88° |
| FB IK，IK op 关 | 5.48° | 4.88° |
| FB IK，IK op 开、限位 none | 8.62° | 5.50° |
| FB IK，IK op 开、限位 hinge 但右肘符号写反 | 61.67° | 5.62° |

默认 `retargeter_op: "disabled"`：**IK 结构与 goal 都建齐，但烘焙走纯 FK**（UE 自己生成的重定向器也是关的）。
2026-12 全量修复时实测，开着 IK 烘焙会把腿拽偏：`优菈` 右腿 41.74°、`芙宁娜` 标准 43.38°，
关掉之后分别回到 6.91° / 4.5° 级别——goal 保位置就牺牲方向，而重定向要的是方向。
需要脚部固定、手贴道具时再把 `fbik.retargeter_op` 设成 `enabled`，并且**每套都要跑 `verify_retarget.py`**。

细节（UE 自动 IK 的实测参数、限位照抄的完整规则、接线顺序）见
[references/fullbody-ik.md](references/fullbody-ik.md)。

## 脚本的活

拿到「每个角色、每套源、每条链的起止骨」之后，剩下都是机械活：

| 步骤 | 做法 | 判据 |
|---|---|---|
| 读骨名与父级 | ControlRig 的 `hierarchy.get_bones()` + `get_first_parent()` | 拿到 `{骨名: 父级名}` |
| 算链 | 纯 Python 离线跑（见 `scripts/plan_chains.py`） | 每条链起点是终点祖先 |
| 建目标 rig | `create_asset` + `set_skeletal_mesh` + `set_retarget_root` + `add_retarget_chain` | `len(get_retarget_chains())` 等于预期 |
| 补全身 IK | `add_new_goal` + `set_retarget_chain_goal` + `add_solver("/Script/IKRig.IKRigFullBodyIKSolver")` + `set_start_bone` + goal/关节设置 | solver 在、goal 都连进 solver、关节设置有内容 |
| 建 retargeter | `set_ik_rig(SOURCE/TARGET)` + 清空 op + `add_default_ops` | op 列表 5 条 |
| 接 IK op | 补 `Retarget IK Goals` 子 op，`Run IK Rig` 的链表自动生成 | 链数与带 goal 的链一致 |
| 映射 | `auto_map_chains(CLEAR)` 再 `EXACT` | 每条链 `get_source_chain` 都拿到同名 |
| 对齐 | `auto_align_all_bones(TARGET, CHAIN_TO_CHAIN)` | 静息姿势的固定偏差消失 |
| 批量重定向 | `IKRetargetBatchOperation.run_batch_retarget` | 产物挂目标 Skeleton、长度一致 |
| 验收 | 取源与产物同一帧的姿势，比肢体方向夹角；再核对每条臂/腿链的权重 | 常态 ≤10°，>15° 查链；链权重为 0 直接判失败（网格不会动） |

链的数量不是固定的：源 rig 有几条链，目标就建几条（源里没有 Neck 链，目标也别建 Neck）。

## 操作流程（照这个顺序做）

```
0. 扫动画目录 → 按 Skeleton 分组 → 得到「要做几套」
1. dump_bone_hierarchy.py   导骨名+父级（UE 内）
2. plan_chains.py           算链（UE 外，纯 Python）
3. 组 config.json           把第 2 步结果和动画源填进去
4. create_retarget_assets.py 建资产（UE 内；链 + FullBodyIK + retargeter 接线）
5. verify_retarget.py       数值验收（UE 内；含 IK 资产结构检查）
```

第 0 步的判据是「动画挂在哪些 Skeleton 上」，不是目录个数：

```python
for asset_path in unreal.EditorAssetLibrary.list_assets(folder, recursive=True, include_folder=False):
    if class_of(asset_path) != "AnimSequence":
        continue
    sequence = unreal.load_asset(asset_path)
    skeleton = sequence.get_editor_property("skeleton")   # 按它分组
```

一个源骨架没有现成 IK Rig 时，先给它建一个（`create_asset` + `set_skeletal_mesh`，绑同骨架的任意网格），
否则 Retargeter 选不了源。

第 3 步的 `config.json` 就是把 plan 的输出按套整理一遍，字段见 `scripts/config.example.json`；
每套的 `chains` 从 plan 里的 `spine / clavicle_* / arm_* / leg_* / neck / head` 抄过来。

批量时（多个角色）**按 5–6 个角色一个进程**跑：某个角色的链在网格里不存在时，UE 会在重定向内部断言崩溃，
一个进程全崩、连结果都写不出来。

### 几十个角色的批量驱动

不要手写几十份 config.json，写一个驱动脚本 `import` 这两个脚本就行：

```python
import os
os.environ["RETARGET_IMPORT_ONLY"] = "1"   # 只取函数，不执行它们的 main
# 再用 importlib 从 skills/.../scripts 下加载 create_retarget_assets / verify_retarget
create_assets.build_set(config, character, mesh, source_config)    # 建一套（链 + FullBodyIK + 接线）
checks, solver = verify_assets.check_fbik(rig_controller, retargeter)        # 结构检查
verify_assets.check_chain_drives_mesh(rig_controller, solver, weights)       # 链权重 + 肘膝限位
```

四条经验：

- **每做完一个角色就把结果落盘**（`Saved/batch_<块号>.json`），崩了只丢当前角色，不用整批重来。
- **腿链要按权重重算，不要沿用旧 rig 的链**：旧资产里的链可能就是错的那条（KeyRipple 里 20 个角色的
  腿链挑错了），重建时用 `plan_chains.plan_character({parents, weights})` 重算再传进去。
- **每套都要量一次角度**：默认 `retargeter_op: "disabled"` 走纯 FK。要对比 IK 开与关时两遍都量，
  留更好的那份——实测 70 套里 IK 让少数套变好、也让另一些套腿被拽偏 40°。
- 有旧 rig 的角色可以直接从 `IKRigController.get_skeletal_mesh()` 取回身体网格，比按目录猜网格稳。

## 一套资产长什么样

```
<角色目录>/IK_<角色>_<源简称>   目标 IK Rig（骨盆 + 每条链的起止骨 + 重定向姿势 + FullBodyIK solver/目标点/关节设置）
<角色目录>/RTG_<角色>_<源简称>  IK Retargeter（源 rig、目标 rig、op 栈，含 Retarget IK Goals 子 op）
```

命名里的「源简称」建议用动画包的短名（`标准`、`mixamo`、`demo`），不要用骨架名——用户认的是动画包。

重定向产物目录由配置里的 `output_folder` 决定；没有特别约定时放进**角色目录下的 `动作/`**（不和原始动画混在一起）。

## 验收：没有画面也能判对错

无头模式看不到画面，只能用数值。对每套资产，各拿一条真实动画走一遍端到端：

| 检查 | 期望 |
|---|---|
| 产物挂在目标 Skeleton 上 | `product.skeleton` = 角色的 Skeleton |
| 长度 | `sequence_length` 与源一致（差 <0.01 s） |
| 肢体方向 | 源与产物在同一帧、同一肢体段的世界方向夹角 ≤10°（链长不同会带几度；>15° 说明链边界选错了） |
| 链映射 | 无 `None` |
| 全身 IK 结构 | solver 在、每个 goal 都连进 solver、每根骨有设置、Retargeter 里有 `Retarget IK Goals` 子 op 且 `Run IK Rig` 有链 |

取姿势要注意参数（少给一个就报 `required argument 'evaluation_options'`）：

```python
pose = sequence.get_anim_pose_at_frame(frame, unreal.AnimPoseEvaluationOptions())
head = pose.get_bone_pose("Head", unreal.AnimPoseSpaces.WORLD).translation
```

数值只能证明「动作搬对了」。肩膀是不是塌的、手指插不插进道具、和道具的相对位置，仍然要作者进编辑器看。

## 无头执行

建资产、映射、重定向全程不需要视口，用 `-nullrhi`。两种跑法：

| 跑法 | 适用 | 代价 |
|---|---|---|
| 常驻无头编辑器 + 目录投递器 | 多步调试、反复试 | 启动一分多钟，之后每步秒级 |
| `UnrealEditor-Cmd.exe -run=pythonscript -script=...` | 一次跑完的批处理 | 每跑一次都要重启 |

SSH 里用 `Start-Process` 起的编辑器会随会话退出被杀，要常驻就用 WMI 脱离会话：

```powershell
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = '"<exe>" "<uproject>" -nullrhi -unattended -nosplash -stdout -abslog=<log>'
    CurrentDirectory = (Split-Path <uproject>)
}
```

投递器的约定：脚本丢进 `ue_jobs/*.py`，跑完写 `out/<脚本名>.json`，**只回传脚本里的 `result` 变量**，
所以每个脚本末尾都要 `result = {...}`。可以直接用 `scripts/ue_job.ps1`。

收工按 PID 杀编辑器，别按进程名全杀；同一个工程同时只能开一个编辑器。

## 坑

1. **自动生成重定向定义只认已知模板**：`apply_auto_generated_retarget_definition()` 对不认识的人形骨架
   （MMD、DAZ、自家改造过的）直接返回 `False`，一条链都不建，也不报错。别拿它当「建好了」。
2. **骨名读不到**：`Skeleton.bone_tree` 里 `BoneNode.name` 在 Python 里是 protected，
   `get_editor_property("name")` 会报 property is protected，`to_dict()` 是空字典。
   走 ControlRig：`ctrl_rig.get_editor_property("hierarchy").get_bones()`，每根骨再 `get_first_parent()`。
   没有 ControlRig 的角色，可以临时用 `ControlRigAssetFactory.create_control_rig_from_skeletal_mesh_or_skeleton`
   生成一个只为读骨名（会落一个运行时资产，读完删掉；别用 `ControlRigBlueprintFactory`，那会留一份老蓝图）；
   这条我们没实测过，第一次用请自己确认。
3. **`add_retarget_chain` 不校验连通性、也不校验骨名**：给一对没有祖孙关系的骨，它照样返回链名，
   读回来也是你写的那两个名字，但链是断的；骨名根本不存在时链压根不建，同样不报错。
   建完必须 `len(get_retarget_chains())` 对数量，并用父级验证每对起止骨。
4. **`get_all_chain_settings()` 在 5.6 之后返回空**（op 栈重构），别拿它核对映射，用
   `get_source_chain(目标链名)` 逐条反查。
5. **不做 auto-align 就有恒定 30°+ 偏差**：数字上「有动画」，视觉上整条胳膊是歪的。
6. **`add_default_ops()` 不幂等**：对已有 5 个 op 的 retargeter 再调一次会变成 9 个。
   重跑前先 `remove_retarget_op(0)` 清空——这个函数收的是**序号**，传 op 名会报
   `Cannot nativize 'str' as 'int32'`。
7. **两套批量重定向函数签名不同**：`run_batch_retarget(struct)` 与
   `duplicate_and_retarget(位置参数)` 不能混用，混了报 `required argument 'source_mesh' (pos 2) not found`。
8. **`AnimSequence.number_of_frames` / `play_length` 不是 editor property**，读了会抛异常并让整个脚本
   拿不到 result；长度用 `sequence_length`。
9. **`list_assets` 返回的是对象路径**（`.../Idle.Idle`）：直接拼后缀会得到不存在的包名，
   `load_asset` 静默返回 None。取名字先 `rsplit("/")[-1].split(".")[0]`。
10. **刚删过同名包时 `load_asset` 可能返回 None**：同一临时目录反复跑会出现；用带时间戳的临时目录，
    或按对象路径 `包名.资产名` 再读一次。
11. **一个角色可能有多个网格**：按钮、乐器、衣服常是独立网格，选错网格时链上的骨在骨架里不存在，
    重定向会在引擎内部断言崩溃（`BoneNames.IsValidIndex(StartBoneIndex+1)`）。
    选网格用 `mesh.get_bone_parent(骨盆骨)` 试，别按名字排序取第一个。
12. **旧 rig 的网格可能不是本人的**：复用别人的 rig 取网格前先看清 `str(mesh)` 是谁。
13. **腿不一定有主链**：只有 `足D→足先EX` 的模型很常见，硬按 `足→つま先` 建会得到断链。
14. **同名并行链要按蒙皮权重选**：MMD 模型同时有 `足/ひざ/足首/つま先` 和 `足D/ひざD/足首D/足先EX`，
    两套都成链，但权重几乎全在 D 链上；选中普通链的症状是「骨骼在动、网格不动」，
    而比肢体方向的验收**查不出来**（它比的是骨头）。索引权重用 GeometryScript：
    `copy_mesh_from_skeletal_mesh` → `GeometryScript_BoneWeights.get_vertex_bone_weights`。
    左右两侧要分别判断（实测有角色左腿 D 链、右腿普通链）。
15. **左右父级可能挂错**：按名字取锁骨可能得到一条跨半身的链；臂链起点要从手骨沿父级往上走。
16. **批量时按块跑**：一个角色坏链会让 UE 断言崩溃、整个进程连结果都写不出来。5–6 个角色一个进程，
    崩了只损失一块。
17. **5.6+ 的 solver 是 UStruct，不是 UObject**：`IKRigDefinition.solvers` 属性已标 deprecated，
    读它拿不到 solver；要用 `get_num_solvers()` / `get_solver_controller(i)`，加 solver 用
    `add_solver("/Script/IKRig.IKRigFullBodyIKSolver")`（收的是 UStruct 完整路径）。老写法
    `IKRigSolver` 类在 5.6 起不再生效。
18. **`Run IK Rig` op 的 `ik_rig_asset` 改不动**：`set_settings()` 走 `CopySettingsAtRuntime()`，
    这个字段被明确忽略。要么先 `set_ik_rig(TARGET, rig)` 再建 op，要么对已有 op 调
    `assign_ik_rig_to_all_ops(TARGET, rig)`。写入被丢掉不会报错。
19. **只给目标 rig 加 solver、goal，还不够**：`Run IK Rig` op 读的是 `Retarget IK Goals` 子 op 生成的
    goal；没有这个子 op 时 goal 容器是空的，op 直接返回，产物与纯 FK 逐帧相同，`ensure` 在 commandlet
    里也不打印。判断「IK 到底跑没跑」只能靠 `get_op_controller` 读回 op 的链，或对比开启前后的数值。
20. **`add_retarget_op()` 会把新 op 插到父 op 前面**：插完 `Run IK Rig` 的 index 会变，必须按名字或
    控制器类型重新找，不能沿用旧序号。
21. **肘/膝的限位必须照抄，但轴不能照抄**：源 rig 在链中间那根骨上写着「两轴锁死 + 一轴自由 + 90°」，
    漏了它，下游 IK 里膝盖就是球关节。轴要按**目标骨架自己**的 retarget pose 重算
    （上段方向 × 下段方向），照抄源骨架的轴等于把关节焊死；只认链中间的关节
    （肩/髋是第一根、手/脚是最后一根，都不能锁）。符号用 `hinge_sign` 可切三种策略验。
22. **`root_behavior` 和 pull α 不能照抄目标 rig 的老值**：solver 根是骨架根时，
    PRE_PULL + pull 1.0 会把躯干一起拖走（实测左臂 20.11° → 改 FREE 后 0.01°；
    pull 1.0 → 0 从 26.84° 降到 3.66°）。默认 FREE + 0。
23. **IK 参与烘焙会把腿拽偏**：`优菈` 右腿 41.74°、`芙宁娜` 标准 43.38°，关掉 `Run IK Rig` op
    回到 6.91° / 4.5°。默认 `retargeter_op: "disabled"`（与 UE 生成的重定向器一致），要 goal 驱动
    关节末端再开，且每套都要验收。
24. **改了 `fbik` 配置重跑不一定生效**：solver 一建好就给每根骨自动加了默认设置，`add_bone_setting`
    对已有设置不覆盖也不清除，旧限位会留在资产里。脚本现在每次先 `remove_bone_setting` 清一遍
    （报告里的 `bone_settings_cleared` 就是这个数），自己写脚本时别忘了这一步。
25. **`get_bone_parent` 对不存在的骨返回的是 `Name("None")`，它是 truthy**：拿它判断「这根骨在这个网格里」
    会选错网格——实测因此把只有 1 根骨的按钮网格当成身体网格，重定向时在 IK Retargeter 里断言崩溃
    （`BoneNames.IsValidIndex(StartBoneIndex+1)`）。判网格要先取
    `skeleton.get_reference_pose().get_bone_names()` 再比骨名；已有 rig 的角色直接从
    `IKRigController.get_skeletal_mesh()` 取网格更稳。
26. **`_end` 这种参考姿势虚拟骨查父级会刷错误日志**：`SkeletalMesh.get_bone_parent("xxx_end")`
    报 `GetBoneParent: Bone 'xxx_end' not found`，遍历骨架时先跳过 `_end` 结尾的名字。
27. **批量跑时崩溃会吞掉整块的结果**：一个角色的坏链能让 UE 断言崩溃、进程直接退出，脚本里已经做过的角色
    也写不出来（除非每个角色做完就落盘）。所以按 5~6 个一组跑，并每个角色写一次结果。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/dump_bone_hierarchy.py` | UE 内跑：把一个角色所有骨名、父级、**每根骨的蒙皮权重**导成 JSON（识别链的输入） |
| `scripts/plan_chains.py` | UE 外跑：按父级关系 + 权重算出每条链的起止骨（`plan.json` + 核对表，腿链会打出各候选权重） |
| `scripts/create_retarget_assets.py` | UE 内跑：读配置，按每套源建目标 IK Rig + Retargeter，补 FullBodyIK（逐链照抄源关节设置）、接 IK op、映射并对齐 |
| `scripts/verify_retarget.py` | UE 内跑：每套端到端重定向一条动画，比肢体方向夹角，检查 IK 资产结构，并**核对每条臂/腿链在网格上有没有权重**（权重为 0 = 网格不会动） |
| `scripts/ue_job.ps1` | 把脚本投给常驻无头编辑器并取回结果（本机 / SSH 通用） |

配置格式见 `scripts/config.example.json`；路径、角色、源都写在配置里，脚本本身不含任何工程专属路径。
`fbik` 块控制全身 IK 怎么补、要不要让 IK 参与烘焙，字段说明见配置里的注释与
[references/fullbody-ik.md](references/fullbody-ik.md)。

## 示例

一个 MMD/MusicDoll 骨架角色的完整实测数据（骨名、两套源、对齐前后角度、验收数值）见
[references/example-mmd-character.md](references/example-mmd-character.md)。它只是例子，不是必需条件。

## 相关

- 在 UE 里组装演奏者（ControlRig、Sequencer）：`music-doll-assemble-in-unreal`
- 导出端（fbx、骨架命名、单位）：`music-doll-export-to-fbx`
