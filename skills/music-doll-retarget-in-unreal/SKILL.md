---
name: music-doll-retarget-in-unreal
description: 在 Unreal 里把外部动画重定向到某个角色骨架上：先问清动画资产在哪、每批动画挂在哪个 Skeleton，再识别目标骨架的脊柱/手臂/腿/头颈该用哪起止骨，最后用脚本批量建 IK Rig + IK Retargeter 并做数值验收。支持任意数量的动画源（不是只针对某一两个包），也适用于非 MusicDoll 的普通角色。当用户说「把这些动画套到这个角色身上」「给这个角色做 retarget」「mixamo / 动作包的动作用到我的人物」「IK Rig / IK Retargeter 怎么建」「retarget 完手臂是歪的」「重定向动画放哪」时使用。English trigger phrases — "retarget these animations onto this character", "set up an IK Rig and IK Retargeter", "retarget mixamo animations", "the retargeted arms are wrong".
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
- **IK Goals**（`LeftFootIK`、`LeftHandIK` 之类）：给 IK 求解用的目标点。**做纯 FK 重定向时不需要**，
  链里不填 goal 也能正常搬旋转；只有当目标 rig 后续要用 IK 时才需要。默认 op 栈里的 `Run IK Rig`
  会带着这些 goal，缺了不报错、也不影响 FK 链的结果。

Retargeter 的默认 op 栈（`add_default_ops()` 生成的 5 条）各自依赖什么：

| op | 干什么 | 依赖的参数 |
|---|---|---|
| Pelvis Motion | 用骨盆位移带动整体 | Retarget Root（骨盆骨） |
| FK Chains | 按链逐骨搬旋转 | 每条链的起止骨 |
| Run IK Rig | 跑目标 IK Rig 的 solver | 目标 rig 里配了 IK 才有效；纯 FK 时可忽略 |
| Root Motion | 根运动 | 源/目标各自的 root 骨（一般用默认） |
| Remap Curves | 曲线重映射 | 曲线名（可视性之类，可留空） |

建链时先想清楚「这条链是 FK 搬旋转，还是要挂 IK goal」——大多数重定向只用 FK，链设好起止骨即可，
不用碰 IK 参数。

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

照着这张表猜能对一大半，但**必须用父级关系验证**，因为：

- 有的模型有 `MCH_` 辅助骨（父级链是 `MCH_左腕 → MCH_左ひじ`，而 `左腕`/`左ひじ` 是叶子）。
- 有的模型左右父级挂反了（实测某角色右臂挂在左锁骨下）。
- 有的模型腿只有 `足D → ひざD → 足首D → 足先EX`（D 链），没有 `足/ひざ/足首`。

所以做法固定为：**先导骨名与父级，再从末端骨往上走，取父级链上的骨**，而不是按名字直接填。

```
手骨 → 父级 … 直到父级是锁骨/肩带骨，那根就是上臂起点
脚/脚尖骨 → 父级 … 直到父级是髋，那根就是大腿起点
颈骨的父级 = 脊柱链的终点（这样 上半身2/3 有几个都能覆盖）
```

左右两侧分别算，不要假设对称。

## 脚本的活

拿到「每个角色、每套源、每条链的起止骨」之后，剩下都是机械活：

| 步骤 | 做法 | 判据 |
|---|---|---|
| 读骨名与父级 | ControlRig 的 `hierarchy.get_bones()` + `get_first_parent()` | 拿到 `{骨名: 父级名}` |
| 算链 | 纯 Python 离线跑（见 `scripts/plan_chains.py`） | 每条链起点是终点祖先 |
| 建目标 rig | `create_asset` + `set_skeletal_mesh` + `set_retarget_root` + `add_retarget_chain` | `len(get_retarget_chains())` 等于预期 |
| 建 retargeter | `set_ik_rig(SOURCE/TARGET)` + 清空 op + `add_default_ops` | op 列表 5 条 |
| 映射 | `auto_map_chains(CLEAR)` 再 `EXACT` | 每条链 `get_source_chain` 都拿到同名 |
| 对齐 | `auto_align_all_bones(TARGET, CHAIN_TO_CHAIN)` | 静息姿势的固定偏差消失 |
| 批量重定向 | `IKRetargetBatchOperation.run_batch_retarget` | 产物挂目标 Skeleton、长度一致 |
| 验收 | 取源与产物同一帧的姿势，比肢体方向夹角 | 常态 ≤10°，>15° 查链（见验收一节） |

链的数量不是固定的：源 rig 有几条链，目标就建几条（源里没有 Neck 链，目标也别建 Neck）。

## 操作流程（照这个顺序做）

```
0. 扫动画目录 → 按 Skeleton 分组 → 得到「要做几套」
1. dump_bone_hierarchy.py   导骨名+父级（UE 内）
2. plan_chains.py           算链（UE 外，纯 Python）
3. 组 config.json           把第 2 步结果和动画源填进去
4. create_retarget_assets.py 建资产（UE 内）
5. verify_retarget.py       数值验收（UE 内）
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

## 一套资产长什么样

```
<角色目录>/IK_<角色>_<源简称>   目标 IK Rig（骨盆 + 每条链的起止骨 + 重定向姿势）
<角色目录>/RTG_<角色>_<源简称>  IK Retargeter（源 rig、目标 rig、op 栈）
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
   没有 ControlRig 的角色，可以临时用 `ControlRigBlueprintFactory.create_control_rig_from_skeletal_mesh`
   生成一个只为读骨名（会落一个资产，读完删掉）；这条我们没实测过，第一次用请自己确认。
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
14. **左右父级可能挂错**：按名字取锁骨可能得到一条跨半身的链；臂链起点要从手骨沿父级往上走。
15. **批量时按块跑**：一个角色坏链会让 UE 断言崩溃、整个进程连结果都写不出来。5–6 个角色一个进程，
    崩了只损失一块。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/dump_bone_hierarchy.py` | UE 内跑：把一个角色所有骨名与父级导成 JSON（识别链的输入） |
| `scripts/plan_chains.py` | UE 外跑：按父级关系算出每条链的起止骨（`plan.json` + 核对表） |
| `scripts/create_retarget_assets.py` | UE 内跑：读配置，按每套源建目标 IK Rig + Retargeter，映射并对齐 |
| `scripts/verify_retarget.py` | UE 内跑：每套端到端重定向一条动画，比肢体方向夹角 |
| `scripts/ue_job.ps1` | 把脚本投给常驻无头编辑器并取回结果（本机 / SSH 通用） |

配置格式见 `scripts/config.example.json`；路径、角色、源都写在配置里，脚本本身不含任何工程专属路径。

## 示例

一个 MMD/MusicDoll 骨架角色的完整实测数据（骨名、两套源、对齐前后角度、验收数值）见
[references/example-mmd-character.md](references/example-mmd-character.md)。它只是例子，不是必需条件。

## 相关

- 在 UE 里组装演奏者（ControlRig、Sequencer）：`music-doll-assemble-in-unreal`
- 导出端（fbx、骨架命名、单位）：`music-doll-export-to-fbx`
