---
name: music-doll-instrument-controls
description: 给已经用 music-doll-rig 改造过的演奏者安装 MusicDoll 乐器控件（MusicDoll 初始化 → 乐器 setup all objects → 先把 controller_root 跟到人物颈骨/胸骨/指定锚点 → 再把实际控件的位置/旋转对齐到 test 控件 → 替换人物约束里的 test 引用 → 有头部控件的乐器顺手搭「颈 IK + 头骨复制旋转 + Track_To」的上半身朝向链 → 验收并清理）。内置 StringFlow 提琴、KeyRipple 钢琴、ZhengDrift 古筝、BeatBloom 架子鼓、FretDance 吉他、BellowsPulse 手风琴适配器。当用户说「让这个模型演奏某种 MusicDoll 乐器」「给米娅装一套小提琴/钢琴/古筝/架子鼓/吉他/手风琴控件」「把 test 控件换成真正的乐器控件」「给演奏者加上半身 / 头部控制链」时使用。English trigger phrases — "install violin / piano / drums / guitar / accordion controls on this performer", "swap the test controls for the real instrument controls", "add the upper-body and head chain", "make this model play a MusicDoll instrument".
---

# MusicDoll 乐器控件安装

> **钢琴（KeyRipple）当前版**：2026-12 起新增 `pelvis` / 左右 `elbow` / 左右 `ext_elbow` 控件链，
> 六状态与 `.avatar` 升到 `control_schema_version=2`。给新演奏者装钢琴控件前先读
> [references/keyripple-elbow-controls.md](../music-doll-assemble-in-unreal/references/keyripple-elbow-controls.md)；
> 本页下方关于 HP 和旧控件清单的段落只作通用参考。

## 这套东西解决什么

`music-doll-rig` 改造完骨架后，会在人物手上、脚上留一套**临时 test 控件**
（`H_L_test` / `H_R_test` / `HP_*_test` / `T_I_M_R_P_*_test` / `F_*_test` / `FP_*_test`）。
它们只是用来验收骨架的：IK、手掌复制旋转、极向量都指向它们，位置就是骨骼 rest 位置。

MusicDoll 的乐器模块（小提琴 = `string_flow`）在 `setup_all_objects` 时会生成**自己的一整套实际控件**
（`H_L` / `HP_L` / `1_L`…`4_L` / `pole_1_L` / `TP_L` / `F_L` / `FP_L` / `Bow_Controller` …），
刚建出来时全部堆在原点。要让人物真正被这套控件驱动，必须：

1. **MusicDoll 初始化**：登记演奏者、骨骼、乐器，建立命名空间；
2. **setup all objects**：让乐器模块生成完整控件体系；
3. **对齐**：把每个实际控件摆到它要替换的 test 控件的位置与旋转上；
4. **替换**：进人物骨架的约束器，把 `target` / `pole_target` 里的 test 控件换成实际控件；
5. **上半身 / 头部链**（只有带头部控件的乐器才做）：把人物接到模块自己的
   `Head_Control` / `Look_At` 上——颈上 IK、头骨世界空间复制旋转、头部控制器的 Track_To；
6. **验收**：对齐误差、rest 网格、极向量、同一动作下 test 与实际是否给出同一姿态、头链跟不跟得住；
7. **清理**：删除 test 控件，另存新文件。

判断清楚映射之后，这七步是确定性的；难的是**知道哪个 test 对应哪个实际控件**，以及
不要破坏乐器模块自己的层级、驱动和极向量设计。

## 什么时候别用它

- 文件没有经过 `music-doll-rig`（没有 test 控件、`MusicDoll_Rig_Progress` 不是 DONE）——先做骨骼改造；
- 文件里有多套骨架 / 多套演奏者——先用 `--armature` 指定，别让脚本自己猜；
- 只想看骨架、不动文件——这不是本 skill 的活；
- 乐器模块本身还没 `setup_all_objects` 或控件命名表变了——先核对模块源码，再改映射表。

## 前置条件

1. **插件已安装并启用**：`music_doll_blender`（从仓库打 zip 装进 Blender，或在开发目录里直接指向 `src/`）。
   如果你改过 `src/`，要重新打包/重载插件并在 Blender 里禁用再启用（或重启）才生效——
   无头运行用 `bpy.ops.preferences.addon_enable(module="music_doll_blender")`，脚本里已经做了。
2. **演奏者名字**：只能用英文字母和数字、且以字母开头（`Mia` / `Player01`）。
   这个名字同时是对象后缀，初始化后骨架会变成 `米娅-星彩_arm_Mia`、Mesh 变成 `米娅-星彩_mesh_Mia`。
3. **乐器物体可选**：文件里没有小提琴琴体时，只装控件体系，`md_instrument_obj` 留空；
   以后导入琴体再 `--instrument-object` 重跑，或手动把琴体绑到 `controller_root`。
4. **test 控件完整**：至少 28 个（手 8 + 手指 20）。
5. **不要在原始 rig 文件上直接改**：脚本默认另存 `<原名>_<乐器>.blend`。

## 流程

```
输入：rig 改造完成的 .blend + 演奏者名 + 乐器类型 [+ 乐器物体]
  1. 初始化演奏者         → Performers/<名字>、Body_<名字>、Instruments_<名字>、addons_<名字>
  2. 乐器 setup_all_objects → Controllers_<名字> 下的整套实际控件、ext 驱动、极向量
  3. 先对齐 controller_root → 吉他/手风琴跟胸骨、小提琴/中提琴跟颈骨、大提琴/竖琴用指定锚点
  4. 实际控件对齐 test      → 位置 + 旋转（保留控件自身缩放）
  5. 替换人物约束引用       → target / pole_target / 驱动 / 修改器 / 父级
  6. 上半身 / 头部链        → 有头部控件的乐器：颈上 IK + 头骨复制旋转 + Track_To
  7. 验收 → 删除 test → 另存
```

### 1. MusicDoll 初始化

对应 UI 的「角色选择器 → 新建角色（初始化角色）」，实际调用：

```python
from music_doll_blender.common import performer_utils
performer = performer_utils.get_or_create_performer(
    performer_name, performer_name, instrument_id,
    target_skeleton=armature, target_instrument=instrument_object)
```

它会：

- 在 `Performers` 下建 `<名字>` 集合，写入 `md_name` / `md_instrument` / `md_skeleton`；
- 建 `Body_<名字>`、`Instruments_<名字>`、`addons_<名字>`；
- 把骨架和它的 Mesh 改名为 `<原名>_<名字>` 并归到 `Body_<名字>`；
- 建演奏者根空物体 `<乐器缩写>_<名字>`（小提琴是 `SF_Mia`），骨架挂到它下面；
- 已存在同名字演奏者时直接沿用（幂等），但会检查乐器是否一致。

### 2. setup all objects

```python
from music_doll_blender.string_flow.config import StringFlowConfig
config = StringFlowConfig(
    performer_suffix=performer.name,
    target_skeleton=performer.target_skeleton,
    target_instrument=performer.target_instrument,
    performer_name=performer.name,
    instrument_type="violin")
config.setup_all_objects()
```

小提琴生成的主要控件：

| 类别 | 控件 | 备注 |
|---|---|---|
| 手掌 / 手肘极向量 | `H_L` `H_R` `HP_L` `HP_R` | `HP_*` 是肘部极向量 |
| 左手手指 | `1_L`…`4_L`、`T_L` | `1`=食指、`2`=中指、`3`=无名指、`4`=小指 |
| 右手手指 | `1_R`…`4_R`、`T_R` | 与 `H_R` 一起挂在 `Bow_Controller` 下 |
| 手指极向量 | `pole_1_L`…`pole_4_L`、`TP_L`（右手同理） | 挂在 `ext_*` 下 |
| 脚 IK / 膝盖极向量 | `F_L` `F_R` `FP_L` `FP_R` | StringFlow 里「仅创建，不参与数据传递」 |
| 乐器根 / 弓 / 触弦点 | `controller_root` `Bow_Controller` `String_Touch_Point` | 固定乐器根 |
| ext 辅助控件 | `ext_1_L`…`ext_T_R` | 位置由 driver 推、+X 由 Damped Track 指向手掌 |

**琴弓不是骨、也不是控件**：琴弓网格挂在 `Bow_Controller` 下面，骨架里没有对应的骨。导出到 UE 时
要另外加一根无父级的 `bow` 骨（静止矩阵 = `Bow_Controller` 的世界矩阵），让琴弓 Copy 到控件上再
导出；这一步在导出工作副本里做，不写回这个模型的源文件。见 `music-doll-export-to-fbx` 的
「真实父级怎么判」。

**刚建出来的实际控件全在原点**（`create_or_update_object` 用 `location=(0,0,0)`），
所以第 4 步必须逐个摆。

### 3. 先对齐 controller_root（所有其它控件对齐的前置条件）

`controller_root` 是乐器控件的父坐标系：`H_L` / `H_R` / `HP_*` / 手指 / `Bow_Controller` 都挂在它下面。
它没定下来就摆子控件，等于在错的坐标系里摆；它如果摆完子控件之后再动，整套控件会跟着平移/旋转，
前面的对齐全部作废。所以**这一步必须排在第 4 步之前**。

按乐器的规则：

| 乐器 | `controller_root` 对齐到 | 方式 |
|---|---|---|
| 吉他（FretDance）/ 手风琴（BellowsPulse） | 胸骨（MMD 常用 `上半身2`） | Copy Location + Copy Rotation |
| 小提琴 / 中提琴（StringFlow） | 颈骨（MMD 常用 `首`） | Copy Location + Copy Rotation |
| 大提琴（StringFlow `cello`） | 使用者指定的**尾钉位置** | 必须先给 `--anchor-object` 或 `--anchor-position`，否则中止 |
| 竖琴（HarpGlide） | 使用者指定的**支点位置** | 同上 |
| 其它乐器 | 无要求 | 保持原位，不动 |

为什么不能省：

- 乐器控件不是独立存在的，它们以 `controller_root` 为父级；根节点在原点还是在颈骨，决定了子控件
  的本地坐标，也决定了人物转头/弯腰时乐器跟不跟。
- 如果先摆子控件、再给根节点加跟随约束，根节点会带着所有子控件一起跳到颈骨/胸骨，
  原来对齐到 test 的世界位置就全丢了。
- 对齐后 `controller_root` 已不在原点，子控件的本地坐标会变；第 4 步按**世界位置**对齐，
  所以最终仍会落在 test 控件的位置上。

实现细节：

- 约束用 `COPY_LOCATION` + `COPY_ROTATION`，`owner_space='WORLD'`、`target_space='WORLD'`、
  `mix_mode='REPLACE'`；
- Copy Location 默认取骨骼 **head**（`head_tail=0`）；Copy Rotation 取骨骼朝向。
  如果某个乐器要以颈骨末端（下巴）为根，把 `head_tail` 改成 1，或直接用一根位于下巴的辅助骨；
- 手风琴模块的 setup 会先建目标留空的 `COPY_LOCATION`/`COPY_ROTATION`（见 `bellows_pulse/config.py`
  的 `CONTROL_CONSTRAINTS`），安装脚本应**填目标**，不要重复建；
- 目标骨骼名不是所有模型都一样：米娅是 `首`（胸骨用 `上半身2`）；`--follow-bone` 可覆盖；
  找不到时脚本会列出含 `首` / `neck` / `上半身` / `胸` / `chest` 的候选；
- 对齐后必须验证 `controller_root.matrix_world == armature.matrix_world @ pose_bone.matrix`；
  米娅实测误差 `0.000000000 m / 0.000000000°`；
- 大提琴/竖琴没有锚点时必须**直接报错停下**——不要猜尾钉/支点，猜错整个乐器会飘到错误的位置。

验证跟随是否真的生效：把颈骨转 5°，`controller_root` 的旋转也应转约 5°；把颈骨转 15°，
`H_L` 这类子控件应明显跟着走（米娅实测 `H_L` 移动 0.122 m）。如果根节点不动，就是约束没接上。

### 4. 实际控件对齐 test 控件

规则只有一句：**位置和旋转抄 test，缩放保留实际控件自己的**。

- 实际控件的类型/缩放因乐器而异：StringFlow 是 `primitive_cube_add(size=0.2, scale=0.1)`
  的 MESH（世界缩放 0.1）；钢琴、FretDance 等是 EMPTY 显示体（scale 1.0，手指 ext 可能是 0.7）。
  test 控件是空物体、缩放 1.0。直接 `matrix_world = test.matrix_world` 会覆盖实际控件自己的缩放
  （StringFlow 会放大 10 倍），必须拆成 loc/rot 后按实际控件自己的 scale 重新组合。
  不要按“一定是 0.1 方块”去写死检查，先看该乐器模块创建的是什么类型。
- **按父级深度从浅到深摆**，每摆完一层 `view_layer.update()`：
  `H_L`/`H_R`/`HP_*` 先摆，再摆手指，最后摆极向量。
  父级还没更新就摆子级，子级拿到的是旧的父矩阵，位置会错。
- **极向量最后摆**：`pole_*` 挂在 `ext_*` 下，而 `ext` 的位置是 driver（`ext = 2×手指`，
  右手是 `2×手指 − 手掌`）+ Damped Track 指向手掌。必须等手指摆好、驱动算完，
  再把 pole 的世界位置对到 test pole；否则 driver 一更新就把 pole 推走。
- 极向量只关心**位置**（IK 的 pole target 不用朝向），但为了统一，旋转也一起抄。

### 5. 替换人物约束引用

人物骨架上的 `MD_*` 约束是 rig skill 加的：

| 约束 | 目标 | 极向量 |
|---|---|---|
| `MD_IK_arm.L/R` | `H_*_test` | `HP_*_test` |
| `MD_Rot_arm.L/R` | `H_*_test` | — |
| `MD_IK_leg.L/R` | `F_*_test` | `FP_*_test` |
| `MD_Rot_leg.L/R` | `F_*_test` | — |
| `MD_IK_index/middle/ring/pinky/thumb.L/R` | `I/M/R/P/T_*_test` | `I/M/R/P/T_*_pole_test` |
| `MD_IK_upper` | `Head_Control_test` → `Head_Control_<后缀>` | `Look_At_test` → `Look_At_<后缀>` |
| `MD_Rot_upper` | `Head_Control_test` → `Head_Control_<后缀>` | — |

前六行就是 28 项映射表。最后两行是**上半身 / 头部控制链**，见下面第 6 步 —— 有头部控件的乐器，
这两个 test 控件（`Head_Control_test` / `Look_At_test`）也要一起对齐、替换、删除，所以脚本按
适配器里的 `head_chain` 声明把它们临时加进映射表（28 → 30 项）。

替换时要扫**所有引用**，不只 `constraint.target`：

- `constraint.target` 和 `constraint.pole_target`（极向量最容易漏）；
- 物体约束、修改器 `object`/`target`、驱动变量 `variable.targets[].id`、对象父级；
- **test 控件自己之间的父子关系不要算“残留引用”**（`I_L_test.parent == H_L_test`）。
  它们马上要被删除；扫描时跳过 test 对象本身，否则会误报。

替换后 `MD_IK_arm.L` 的目标应是 `H_L_Mia`、极向量 `HP_L_Mia`；
`MD_IK_index.L` 的目标 `1_L_Mia`、极向量 `pole_1_L_Mia`。

> **挂父级只能用"无逆"那一种（2026-11-28 作者定）。** 第 3、4、5 步都会动父级；只要用
> `Ctrl+P`（Keep Transform），或者代码里写 `matrix_parent_inverse = 父级世界矩阵的逆`，
> `location` / `rotation` 里存下来的就是世界值 —— Blender 里前后两项互相抵消、看着完全正常，
> 导出到 Unreal 后头部 / 手掌会被父级再乘一遍，飞到身体另一侧。判据只有一条：
> 改完 `matrix_parent_inverse` 必须是单位阵。
>
> - 脚本写法：`obj.parent = 父级` → `obj.matrix_parent_inverse.identity()` → `obj.matrix_world = 世界矩阵`；
> - UI 写法：`Alt+P`（这里"保持变换"是对的）摘下来 → `Ctrl+P` → Object（**不带** Keep Transform）挂回去；
> - 自查：`music-doll-rig/scripts/check_parent_inverse.py`，或看 `verify_instrument_controls.py` 的
>   `parent_inverse` 一节（控件上有非单位 parent inverse 就判失败）；
> - 已经中招的文件必须**重新录一遍基准姿势** —— 旧基准里存的就是世界值，只改父级不重录等于没修
>   （作者在米娅-架子鼓上就是这么修好的）。

### 6. 上半身 / 头部控制链（有头部控件的乐器）

架子鼓、钢琴、古筝这些乐器模块会建两个"看向哪里"的控件：

| 控件 | 模块给了什么 | 意思是 |
|---|---|---|
| `Head_Control_<后缀>` | 一条 `Track_To`（Z 轴指向视点、Y 轴朝上） | 头往哪转 |
| `Look_At_<后缀>` | 挂在 `Middle_Hand` / `Mid_Hand` 下（位置跟双手走） | 看哪儿 |

但刚建出来时它们只是躺在世界的两个物体（`Head_Control` 常常还在原点，旋转 -180°），
人物的胸、颈、头**不认**它们。要补一条链，把人物接上去（形状照作者手工做的一份成品文件）：

```
  头骨（頭 / head） ──世界空间复制旋转──▶  Head_Control        ← 头的朝向直接等于它
                                              │
                                              ├── Track_To：Z 轴指向 Look_At、Y 轴朝上
                                              │
                                              └── IK 的目标（链长 = 颈到腰的级数）：
                                                  颈 → 上胸 → 胸       ← 上半身跟着这个点弯
                                                            ▲
                                                  极向量 = Look_At   （往视点那侧弯）
```

六条规矩（也是脚本做的事）：

1. **`Head_Control` 摆在人物的头部骨骼位置**——就是颈骨的尾端、也是头骨的关节（米娅的
   `首` 尾 = `頭` 头）。**不要**按"头心"再往前上方偏一点：摆在关节上，rest 姿势才是这条 IK 链的
   精确解（作者的成品偏了 1.4 cm，rest 下 IK 把躯干掰歪了将近 1 cm；摆正之后 rest 网格位移 2 µm）。
2. **`Look_At` 摆在人物正前方**——沿头骨自己的 Z 轴（脸朝的方向），距离取链长的
   `look_distance` 倍（默认 1.0）。它挂在 `Middle_Hand` 下，双手一动视点跟着动，这是模块的设计；
   不要把它的父级摘掉。
3. **IK 挂在颈骨上**（= 头骨的父级），目标 `Head_Control`、极向量 `Look_At`、链长见下条；
   约束名 `MD_IK_upper`，`use_tail` / `use_stretch` 打开。
4. **链长 = 颈骨往上数、到腰骨为止的级数**（米娅是 `首 → 上半身2 → 上半身` = 3）。
   腰以下挂着 `下半身`（腿），包进来一动腰就带着腿转 —— 所以链头停在**腰的上方那一节**。
   脚本按名字认不出来时用 `--neck-bone` / `--head-bone` 明说。
5. **头骨挂世界空间复制旋转**（`COPY_ROTATION`、`owner/target_space = WORLD`、`REPLACE`、三轴），
   约束名 `MD_Rot_upper`：头的朝向**直接等于**控制器。用局部空间会把颈的余数再叠一层，头会跟着脖子歪。
6. **`Head_Control` 上要有一条 Track_To**：Z 轴指向 `Look_At`、上方向取 Y，并把 `use_target_z` 关掉。
   Y 是骨的径向轴，头部正常摆放时它就是世界向上；开着 `use_target_z` 头会绕视点方向乱滚。
   模块建控件时已经挂了一条（`Track_Look_At`），脚本沿用、只校正参数。

`pole_angle` **现场标定**，不写死：它相对骨自己的坐标系量，各骨架 roll 不同。判据是"把头部控制器
压在链末端不动，扫一圈角度，取 rest 关节位移最小的那一档"（rest 本身就是 IK 的一个解）。
米娅实测 90°、rest 误差 0.000 m；0°/45°/90°/180° = 23.5 / 12.8 / **0.000** / 23.5 mm，V 形谷很干净，
和作者成品手工摆的 90° 一致。

**关节只在本来就重合时才接**（`use_connect`）：不接的话子骨还能被单独平移，拖控制器时链会散；
但躯干尾端一挪，权重和影子骨的驱动都要重算，那是 rig 阶段的活（`rig_connect.py --fix-tails`）。
脚本对差值 ≤1e-3 骨架单位的关节直接接上、其余只报告。

**两种来源，脚本自己分**：

| 情况 | 怎么判 | 脚本怎么做 |
|---|---|---|
| rig 阶段已经搭好（rig 升级后正常流程） | 有 `Head_Control_test` + `Look_At_test` + `MD_IK_upper` | 把模块控件对齐到 test、替换成模块控件、删 test；`pole_angle` 沿用 rig 阶段标好的 |
| 没有链（老文件、rig 阶段没跑 `rig_upper`） | 没有那对 test 控件 | 按上面六条从零搭（重摆控件、标定 `pole_angle`、补 `use_connect`） |

两种都做完以后，文件里只有模块的 `Head_Control_<后缀>` / `Look_At_<后缀>` 还在，test 那对已删。

> 这张表只管**有头部控件的乐器**（钢琴 / 古筝 / 架子鼓 / 竖琴）。小提琴和电吉他这两种情况都不走：
> 它们连控件带约束都不要，见「小提琴 / 电吉他：不要头部控件、不要 Look_At、也不要上半身链」一节。

**动作等价验收时会把这条链临时静音**：钢琴/古筝的视点挂在被双手驱动的 `Middle_Hand` 下，
动一下手视点就动，躯干跟着弯——那时"test vs 实际逐骨对比"必然对不上，但那是**设计行为**，
不是装错了。所以采样期间只静音 `MD_IK_upper` / `MD_Rot_upper`，链本身用独立的功能探针验收
（拖头部控制器、转头、头看视点、往极向量那侧弯）。

### 7. 验收与清理

安装脚本里的硬判据：

| 项目 | 判据 | Mia 实测 |
|---|---|---|
| controller_root 对齐 | 与颈骨/胸骨矩阵一致；骨骼转 5°，根节点也转 ~5° | 0 m / 0°；4.99997° |
| 控件对齐 | 位移 ≤ 1e-5 m、旋转 ≤ 0.01° | 1.34e-7 m / 0° |
| rest 网格（替换引用） | 替换前后 ≤ 1e-5 m | 1.74e-6 m |
| 残留引用 | 0 处 | 0 |
| 极向量 | 与关节弯曲方向夹角 ≤ 2° | 6 条链全 0° |
| 动作等价 | 同一动作 test 与实际逐骨对比 | 手臂 1.17 µm、手掌 1.28 µm、腿 1.17 µm；手指 0.98 mm / 3.18°（见下） |
| 头链：控件位置 | 头部控制器离颈尾 ≤ 2% 链长；视点偏离头骨 Z 轴 ≤ 8° | 0 m；0.00° |
| 头链：跟得住 | 四档姿势下颈尾离控制器 ≤ 2% 链长 | 最大 0.56 mm（链长 43.3 cm） |
| 头链：头朝向 | 头骨朝向 = 控制器 ≤ 1°；头 Z 轴指向视点 ≤ 2° | 0.000°；0.07° |
| 头链：弯曲方向 | 中间关节朝极向量偏 ≤ 5° | 0.0° |
| 头链：rest 网格 | 接链前后 ≤ 1e-4 m | 2.0e-6 m |
| 父子关系 | 控件上的 `matrix_parent_inverse` 全为单位阵（`parent_inverse` 一节） | Mia 6 个乐器版 47 项 0 处 |

**为什么动作验收用「test 与实际逐骨对比」，而不是「目标点误差」**：

- MMD 骨架的 `左ひざ` 等骨上常带 `use_ik_limit_x/y/z = True`（MMD 的 IK 角度限制）。
  把 `F_L` 前移 10 cm，脚踝只走 9 cm、留 1 cm 余量——这是**骨骼自身的限制**，
  不是控件替换错了。test 控件驱动时同样只走 9 cm。
- 所以正确的判据是：同一动作分别由 test 和实际控件驱动，**逐骨姿态必须一致**。
  这样连极向量、IK 限制、复制旋转都一起验证了。
- **不要为了追求“精确到达”去清掉 `use_ik_limit_*`**；那是改骨架，不是本 skill 的职责。

**手指的 1 mm / 3.18° 是设计差异，不是错误**：

- test 体系的极向量是静止的（挂在 `H_*_test` 下，不跟手指）；
- 实际体系的极向量挂在 `ext` 下，`ext = 2×手指`，手指一动极向量就跟着动（实测 1 cm 手指动作，
  极向量移动 2 cm）；
- 因此弯曲平面会有毫米/几度级差异。位置差仍要求 ≤2 mm（Mia 实测 0.98 mm），
  这是可以接受的；不要为了让它“完全一致”去改 `ext`/pole 的层级。

**清理**：确认没有残留引用后，删除 test 空物体（没装头链是 28 个；rig 阶段装了上半身链的
是 30 个，多 `Head_Control_test` / `Look_At_test` —— 小提琴和电吉他则在装之前就把这对连同
`MD_IK_upper` / `MD_Rot_upper` 一起删掉，所以它们始终是 28 个）；保留 `MusicDoll_Rig_Progress`，
另写 `MusicDoll_Instrument_Progress` 文本块记录本次安装（含"上半身/头部链"一行）。
默认删除，`--keep-test` 可保留。

## 小提琴映射表（rig skill test → StringFlow 实际）

| test 控件 | 实际控件短名 | 说明 |
|---|---|---|
| `H_L_test` / `H_R_test` | `H_L` / `H_R` | 手掌 |
| `HP_L_test` / `HP_R_test` | `HP_L` / `HP_R` | 手肘极向量 |
| `F_L_test` / `F_R_test` | `F_L` / `F_R` | 脚 IK |
| `FP_L_test` / `FP_R_test` | `FP_L` / `FP_R` | 膝盖极向量 |
| `I_L_test` / `I_R_test` | `1_L` / `1_R` | 食指 |
| `M_L_test` / `M_R_test` | `2_L` / `2_R` | 中指 |
| `R_L_test` / `R_R_test` | `3_L` / `3_R` | 无名指 |
| `P_L_test` / `P_R_test` | `4_L` / `4_R` | 小指 |
| `T_L_test` / `T_R_test` | `T_L` / `T_R` | 拇指 |
| `I_*_pole_test` | `pole_1_*` | 食指极向量 |
| `M_*_pole_test` | `pole_2_*` | 中指极向量 |
| `R_*_pole_test` | `pole_3_*` | 无名指极向量 |
| `P_*_pole_test` | `pole_4_*` | 小指极向量 |
| `T_*_pole_test` | `TP_*` | 拇指极向量 |

数字顺序由 StringFlow 的指法表决定：`1=食指、2=中指、3=无名指、4=小指`，
不要按“从左到右”想当然。

## 用手势记住小提琴的层级

```
SF_Mia
├── 米娅-星彩_arm_Mia
├── controller_root_Mia
│   ├── H_L_Mia → 1_L…4_L、T_L、ext_*_L → pole_*_L / TP_L
│   ├── HP_L_Mia、HP_R_Mia
│   ├── Bow_Controller_Mia → H_R_Mia、1_R…4_R、T_R、ext_*_R → pole_*_R / TP_R
│   └── String_Touch_Point_Mia
├── F_L_Mia、F_R_Mia、FP_L_Mia、FP_R_Mia
└── Instruments_Mia（琴体放这里）
```

两个容易踩的点：

1. **右手不是“手带着手指”**：右手手指和 `H_R` 是 `Bow_Controller` 的兄弟。
   拉弓时动的是 `Bow_Controller`，只动 `H_R` 手指不会跟——这是小提琴“手在弓上”的设计。
   所以动作等价验收不拿 `H_R` 单独平移去和 test 比（test 的手指挂在 `H_R_test` 下，层级不同）。
2. **左手是“手带着手指”**：`1_L`…`4_L`、`T_L` 都在 `H_L` 下，和 test 层级一致，
   所以左手可以完整地做 test/实际逐骨对比。

## 小提琴 / 电吉他：不要头部控件、不要 Look_At、也不要上半身链（作者 2026-12-13 定）

这两件琴没有「看向哪里」的需求，**成品文件里不该出现这三样东西**：

- `Head_Control_*`、`Look_At_*` 两个控件：不要建，也不要把 rig 阶段留下的那对 test 控件改名沿用
  —— 手风琴那套「改名沿用」的做法**不适用于**这两件琴（见下面手风琴专节 B.2，那条只讲手风琴）；
- 骨架上的上半身链约束：**`首.MD_IK_upper`（颈上 IK）和 `頭.MD_Rot_upper`（头骨复制旋转）也要删掉**。
  这两条是给「有头部控件的乐器」用的，没有控件就等于一条牵不到东西的 IK，不要留在文件里。

`rig_upper` 会在文件里留下这对控件 + 这两条约束。装乐器控件之前按顺序清掉：

1. 删 `Head_Control_test`、`Look_At_test` 两个空物体；
2. 删 `首.MD_IK_upper`、`頭.MD_Rot_upper` 两条约束（不是 mute，是删）。
   只删控件、把约束留成空目标时姿势看着不变（实测 rest 网格只动 0.0008 mm），但那是两条指向空的目标，
   导出到引擎是垃圾引用，而且下一个人看文件会以为这条链还在用；
3. 再跑安装：适配器没有 `head_chain`、映射表里也没有头部那两项，脚本只映射 28 项。

装完的自查：物体名里搜 `Head_Control` / `Look_At` 一个都没有，
骨架约束里搜 `MD_IK_upper` / `MD_Rot_upper` 也是零；
`verify_instrument_controls.py` 的 `head_chain` 一节报 `checked: false（这个乐器没有声明 head_chain）`
是**正确状态**，不是漏装。

## 已内置的乐器适配器

`adapters/` 下按乐器放外部适配器；脚本用 `--adapter-file` 加载，不需要改安装脚本。

| 乐器 | `--instrument` | 适配器 | `controller_root` | 上半身 / 头部链 |
|---|---|---|---|---|
| 钢琴 | `key_ripple` | `adapters/key_ripple.py` | 无要求，保持原位 | 有（`Head_Control` + `Look_At`，挂在 `Mid_Hand` 下） |
| 古筝 | `zheng_drift` | `adapters/zheng_drift.py` | 无要求，保持原位 | 有（`Head_Control` + `Look_At`，挂在 `Middle_Hand` 下） |
| 架子鼓 | `beat_bloom` | `adapters/beat_bloom.py` | 无要求，保持原位 | 有（`Head_Control` + `Look_At`，`Middle_Hand` 走关键帧） |
| 吉他 | `fret_dance` | `adapters/fret_dance.py` | 胸骨 `上半身2`；`--variant finger_style/electric/bass`；模块没有脚控件，用 `fallback_controls` 补 | 没有，**也不许加**（见上一节） |
| 手风琴 | `bellows_pulse` | `adapters/bellows_pulse.py` | 胸骨 `上半身2`；setup 已建目标留空的约束 | 没有（rig 阶段搭过头链的，改名沿用即可，见下面手风琴专节） |
| 小提琴 / 中提琴 | `string_flow` | 内置（`--variant violin`） | 颈骨 `首` | 没有，**也不许加**（见上一节） |
| 大提琴 | `string_flow` | 内置（`--variant cello`） | 必须给尾钉锚点 | 没有 |
| 竖琴 | `harp_glide` | 尚未实测 | 必须给支点锚点 | 有 `Look_At` 与 `Head`（不是 `Head_Control`），暂未接 |

外部适配器最小结构：

```python
ADAPTER = {
    "instrument": "key_ripple",
    "controller_root": {"default": {"mode": "none"}},
    "test_to_short": {"H_L_test": "H_L", ...},
    "behavior_samples": [...],
    # 有头部控件的乐器才写这一段（短名，脚本自己拼后缀）：
    "head_chain": {
        "head_control": "Head_Control",
        "look_at": "Look_At",
        "look_distance": 1.0,   # 视点放在前方 链长 × 这个倍数
        # "neck_bone": "首", "head_bone": "頭",   # 认不出时明说
        # "pole_angle": 90.0,                     # 默认现场标定
        # "test_head_control": "Head_Control_test", "test_look_at": "Look_At_test",
    },
    # 可选：config_module / config_class / config_kwargs，
    # 或 def build_config(performer, variant) 返回 config 实例
    # 可选：fallback_controls，给模块没生成的 test 对照项补空物体
}
```

## 手风琴（BellowsPulse）：比别的乐器多三件事

手风琴和提琴/钢琴不一样：**乐器自己是一套带约束的骨架**（风箱链 + IK + Spline IK + 一堆 LOCAL
空间复制），前面那七步只把它当"乐器物体"挂上去，接不上。完整流程是「先并骨架 → 再装控件 →
再接线」。下面这套是 2026-12-05 在米提亚（键盘式右手）上跑通的，对照文件是同目录的瓦列里（按钮式右手）。

### A. 先把乐器骨架并进人物骨架

瓦列里的成品是**一套骨架**（`瓦列里_arm_valeriy`，859 骨，风箱骨 `bellow_chain_*` 就在里面，
`bellow_chain_000` 挂在 `上半身2` 下）。米提亚拿到的资产是两套骨架，照瓦列里的结构并过去：

| 做法 | 结果 |
|---|---|
| 逐根复制骨骼（head/tail/朝向/父级/变形开关）到人物骨架 | rest 矩阵与源骨架逐项 0 差 |
| 复制姿态约束（目标、极向量、链长、空间全带过来，subtarget 跟着改名） | 33 条约束，语义不变 |
| 键区骨 `left`/`right` → `left_bone`/`right_bone` | 同步改顶点组（bellows 的 `left` 545 顶点 / `right` 458 顶点）与 `Copy Scale` 的 subtarget，否则变形错 |
| 蒙皮网格的 Armature 修改器改指人物骨架、骨骼父子对象改挂人物骨架 | 4 个网格 + 1 条曲线 |
| 删掉原乐器骨架与它的根空物体 | 枢轴空物体先按世界位姿摘下来（后面还要用它摆位置） |

**三个坑（都实测踩到过）**：

1. **Blender 5.0 把 IK 的拉伸/刚度/限制挪到了 `PoseBone` 上**（4.x 在 `Bone` 上：`ik_stretch` 等）。
   只复制 `Bone` 级属性 → 风箱链不再被 IK 压缩，整条链直挺挺，风箱网格差 26 个单位（26 cm）。
   复制姿态属性时把 `pose_bone.ik_stretch`、`ik_stiffness_*`、`use_ik_limit_*`、`lock_ik_*` 一起带过来。
2. **骨骼父级对象改挂要"先挂父级、刷新依赖图、再写世界矩阵"**，否则用旧父级反推，
   键区网格会整体飞掉（实测 `keyboard` 偏 45 个单位）。同一次刷新里连续设置也不行，必须中间 `view_layer.update()`。
3. **不要用 `bpy.ops.object.join()` 合并两套骨架**：它会把蒙皮网格的 Armature 修改器对象清成 `None`
   （实测 bellows 差 130 个单位），而且不给你改键区骨的顶点组。

合并后用**逐顶点世界坐标**核对（`evaluated_get` + `to_mesh`）：本例 5 个网格的最大位移
0.00016 单位 = 1.6 µm，判定为"没动过"。

### B. 装控件前的两件准备

1. **先写乐器属性**：`setup_all_objects()` 只在骨骼上**已有** `bellows_pulse_settings` 时才建键区记录器。
   米提亚是键盘式右手，写默认设置（`right.layout = "keyboard"`，48~84 号音）+ `left_instrument = "left_buttons"`。
   不写这一句，装完只有控件、没有记录器。
2. **rig 阶段留下的头部链**：手风琴模块不建头部控件，`Head_Control_test` / `Look_At_test` 会留到安装之后。
   按 naming 约定，装之前先把它们改名成 `Head_Control_<后缀>` / `Look_At_<后缀>`（只改对象名，
   约束按 ID 引用，不用动），这样交付文件里所有控件都带后缀、跟其它演奏者一致。
   （旧版脚本会把这些 `*_test` 的引用误判成"没换干净"并中止；2026-12-05 已改成只检查**本轮要删的**那批。）
   **这条只适用手风琴**：小提琴和电吉他连控件都不该留（作者 2026-12-13 定），
   那两件琴要按「小提琴 / 电吉他：不要头部控件，也不要 Look_At」一节把控件和约束一起删掉。

安装命令和别的乐器一样，显式给 `--instrument-object keyboard`（右键区网格登记成演奏者乐器物体）：

```powershell
& $blender -b --factory-startup `
  -P "$skill\scripts\install_instrument_controls.py" -- `
  --file "<工作目录>\<角色名>.blend" --performer mitiya `
  --instrument bellows_pulse --adapter-file "$skill\adapters\bellows_pulse.py" `
  --armature 米提亚_arm --instrument-object keyboard `
  --out "<工作目录>\<角色名>_控件.blend" --report "controls_report.json"
```

那 28 项通用映射（手掌/手指/脚/`controller_root`）照旧自动完成；手风琴多出来的 19 个对象
（`left_bone` / `right_bone` / `*_bone_root` / 三个枢轴 / `hand_back` / 记录器）**脚本不管**，进下一步。

### C. 装完之后的接线（脚本不管的那部分）

按这个顺序做，每步都要复核世界坐标有没有漂：

1. **填键区跟随器**：`left_bone` / `right_bone` 上的 `Copy Transforms`（世界空间 REPLACE）指向骨架的
   `left_bone` / `right_bone` 骨；`left_bone_root` / `right_bone_root` 的 `Copy Location + Copy Rotation` 同理。
2. **立刻把手的位姿写回去**：这两个空物体从原点跳到骨骼坐标系，`H_L/H_R/HP_L/HP_R` 会整体被带走
   ——实测不写回去，人物网格位移 80 个单位（80 cm，手臂直接飞了）。正确做法是填约束前记下四个手掌世界矩阵，
   填完刷新一次、再逐个写回世界矩阵；这样手掌相对键区骨的偏移就固化成"当前姿势"。
3. **键区网格改挂**：`keyboard` → `right_bone_root`、`left_buttons` → `left_bone_root`、
   皮带曲线 `left_curve` → `left_bone`（都是 OBJECT 父级 + parent inverse 归零 + 写回世界矩阵）。
   改完把三个网格连同 `left_belt` 归到 `Instruments_<后缀>` / `Body_<后缀>`，名字补后缀。
4. **枢轴替换**：模块新建的 `pivot_left/pivot_right/accordion_pivot` 刚建出来堆在原点（本例离琴 1.2 m），
   要把它们摆到资产原枢轴的世界位姿，再把风箱骨上指向旧枢轴的 `target` / `pole_target` 全改指新控件
   （本例 8 处：`bellow_chain_00` 的 Copy Location、`bellow_chain_12` 的 IK 目标 + 极向量、
   `tip` 的 Copy Location/Rotation/Scale、`left`/`right` 的 Copy Scale），最后删掉旧枢轴。
5. **左手背带接手背**：模块建的 `hand_back` 先落在手掌原点，拖到手背（手背那一侧，和手指极向量同侧），
   再用 `scripts/wire_bellows_belt.py` 在曲线上绑 Hook——这是背带跟手的关键，做法见下一节。
6. **写演奏者属性**：`md_left_instrument = "left_buttons"`、`md_info_path` 指向 `.accordion` 的导出路径
   （瓦列里写在 `bellows_pulse_rust\asset\accordion\` 下，可以用同一个目录）。

### 左手背带怎么被控制（对应瓦列里）

背带本身不是一个"背带控件"，是**骨链跟着曲线、曲线被手背钩住**这三层叠出来的：

```
左手背带网格 left_belt_<后缀>（蒙皮，34 节骨 left_belt_00…33）
        ▲ Armature
        │
骨链末节 left_belt_33 上一条 Spline IK（chain 20）
        ▲ 读曲线形状
        │
曲线 left_belt_curve_<后缀>（父级 = 键区跟随器 left_bone_<后缀>，琴动它跟着动）
        ▲ Hook（SMOOTH / strength 1.0，只绑中间那个贝塞尔点）
        │
hand_back_<后缀>（空物体，父级 = 左掌 H_L_<后缀>）
```

- **曲线决定背带走势**：三条贝塞尔点，中间那个点落在手背附近；Spline IK 让骨链贴着这条曲线排开，
  网格再跟着骨链变形。
- **曲线的父级是键区跟随器**，不是人物：风箱开合、键区整体移动时背带留在琴上，不会被身体带走。
- **Hook 只绑中间那一个控制点**：瓦列里钩子的 `vertex_indices` 是 `[3, 4, 5]`
  （= 中间贝塞尔点的 co + 左右两个手柄），两端不绑——所以背带只有靠近手背的一段跟手，
  根部仍然钉在琴上。
- **Hook 参数**：`falloff_type = SMOOTH`、`strength = 1.0`、`vertex_group` 留空。
  `matrix_inverse` 存的是**绑定时**手背的矩阵逆；绑完再拖 `hand_back`，背带就跟着变形
  ——作者就是这样把背带贴到手背上的，不是摆好再绑。所以"背带在静止姿势下已经弯了"是正常的，
  它反映的是手背相对绑定时刻的偏移。
- **`hand_back` 的命名与层级要求**（模块会自动建，位置要人摆）：
  名字 `hand_back_<后缀>`、类型空物体 `PLAIN_AXES`、父级 `H_L_<后缀>`、
  在 `Left_Hand_<后缀>` 集合里、元素显示尺寸 1.0。位置在手背：瓦列里是手掌本地
  `(-0.36, 0.99, -4.35)`，也就是沿手掌 -Z 方向约 4.3 个单位——**不是**手掌原点。
  模块新建时先把它放在手掌原点（本地 0、parent inverse 为单位阵），作者再拖到手背；
  重复 Setup 不会把它拖回原点。
- **绑 Hook 用脚本做，无头也能跑**：`HookModifier.vertex_indices` 是只读的，只能由 Hook 算子写入；
  而算子在**编辑模式**下才通过 poll（物体模式一律 `context is incorrect`）。
  `scripts/wire_bellows_belt.py` 就是按这条做的：进编辑模式全选控制点 → `hook_add_selob` →
  设 `SMOOTH`/strength 1.0/中心/衰减半径。
  算子只能绑定整条曲线（逐点选择在脚本里不生效），所以脚本用衰减半径把手背附近那一段圈出来，
  远端（背带根部）基本不动——与瓦列里"只绑中间三个控制点"效果接近，但不是逐点一致。
  界面里手工做也可以：选中曲线 → 编辑模式选点 → 加选 `hand_back` → `Ctrl+H`。
- **怎么验证背带真的跟手**：拖 `H_L` 5 个单位，`left_belt` 的顶点应有同量级的跟随位移
  （瓦列里实测钩子生效时最大位移 2.44、1264 个顶点动了；钩子被关掉时同一个动作 0）。
  脚本带 `--verify`，会直接量这几个数。

```powershell
& $blender -b --factory-startup `
  -P "$skill\scripts\wire_bellows_belt.py" -- `
  --file "<工作目录>\<角色名>_控件.blend" --performer mitiya `
  --hand-back-offset "0,0,-4.35" `
  --out "<工作目录>\<角色名>_控件_背带.blend" `
  --report "belt_report.json" --verify
```

`--hand-back-offset` 是 `hand_back` 在手掌本地空间的偏移（米提亚是 cm 文件，约 4.35；
米制文件写 `0,0,-0.0435`）；不给就保持文件里原来的位置。已知限制：脚本只绑整条曲线，
远端靠衰减半径压住，不是逐点只绑中间三个点。

### D. 风箱靠什么开合、开合姿态怎么采

- **开合由左右枢轴的距离决定**，不是缩放：两个枢轴各外移 6 单位，风箱包围盒 +12，键区骨跟着走 6.000，
  键盘相对键区骨的偏移不变（17.604 → 17.605）。风箱折页的 scale 由 IK 拉伸自动给出。
- **两个姿态的采法**（面板的「保存枢轴姿态」，脚本里是 `state.save_pivot_pose`）：
  - `closed` = 资产自带的姿势（米提亚两枢轴间距 47.98）；
  - `open` = 把左枢轴沿两枢轴连线外移，直到间距等于风箱链的**静止长度**（65.674，左枢轴外移 17.7），
    这时折页 scale 回到 1.006（≈1.0），就是风箱拉到底。
- 采完用 `load_pivot_pose("closed")` 还原，交付文件里看到的还是原来那个姿势——本例还原后逐顶点 0 差。

### E. 还留下的作者活（每次装手风琴都要做）

| 事项 | 为什么脚本不做 |
|---|---|
| 键区记录器摆到真实按键 | 记录器只是空物体，按键位置要靠人对着网格摆（键盘式 4 个 + 左键区 3 个 + 左右按下/松开各一对） |
| 两只手的基准手型 `low` / `high` | 这是"演奏手型"，属于表演设计，要在面板里摆好手再采；没采导出的 `.accordion` 里 `hands` 是空的 |
| `H_L` / `H_R` 的演奏手位 | 接线后手停在角色 rest 位置（米提亚是 T-pose，左手离左键区 20 cm 且在身后），要不要摆到琴上、怎么摆，是作者的决定 |
| `hand_back` 摆到手背 | 位置决定背带贴在手背的哪一点，属于摆位；摆好再用 `wire_bellows_belt.py` 绑 Hook（绑定本身脚本能做） |

### F. 量纲提醒（这条几乎每次都会被绊一下）

这些脚本打印的 `*_m` / `0.000133 m` 用的是 **Blender 单位**，不会替你乘 `unit_scale`。
米提亚这份文件 `unit_scale = 0.01`，所以 `0.000133` 是 **1.3 µm**，不是 0.13 mm——
`rig_upper.py` 的 duty 项拿 1e-4 当米来卡，就会把这种文件误报成超差（本例正是这样，进度块里那条 FAIL 是假警报）。
判断标准：**超过 0.01 单位（0.1 mm）才需要看，超过 0.1 单位（1 mm）才是真问题**。

## 命令

先按自己的环境填两个变量，下面所有例子都用它们（`<仓库>` 指你下载下来的本仓库目录，`<工作目录>` 随便建）：

```powershell
$blender = "<Blender 可执行文件，如 ...\Blender 5.0\blender.exe>"
$repo    = "<仓库目录>"
$skill   = "$repo\skills\music-doll-instrument-controls"
```

> 命令是 PowerShell 写法（Windows）。在 bash / zsh 里把开头的 `&` 去掉、行尾反引号续行换成 `\`，
> 变量直接赋值即可；脚本只用 Blender 自带模块，跨平台。

### 安装

```powershell
& $blender -b --factory-startup `
  -P "$skill\scripts\install_instrument_controls.py" -- `
  --file "<工作目录>\<角色名>.blend" `
  --performer Mia `
  --instrument key_ripple `
  --adapter-file "$skill\adapters\key_ripple.py" `
  --out "<工作目录>\<角色名>_钢琴.blend" `
  --report "install_report.json"
```

常用参数：

- `--adapter-file`：外部乐器适配器；非 `string_flow` 乐器必填。
- `--variant violin|viola|cello`：StringFlow 的变体；默认 `violin`。`cello` 走「必须指定尾钉」的规则。
- `--follow-bone 首`：覆盖 `controller_root` 跟随的骨骼；小提琴默认 `首`，吉他/手风琴默认 `上半身2`。
- `--anchor-object 空物体名` / `--anchor-position "x,y,z"`：大提琴尾钉 / 竖琴支点；两者都不给时脚本直接报错。
- `--instrument-object 琴体物体名`：文件里已有小提琴 Mesh 时传入；没有就省略。
- `--armature 骨架名`：文件里不止一套骨架时必填。
- `--neck-bone 首` / `--head-bone 頭`：上半身链认不出颈骨/头骨时明说（默认按名字认 `首`/`neck`、`頭`/`head`）。
- `--pole-angle 90`：上半身 IK 的 `pole_angle`；不给就现场标定（推荐不写）。
- `--head-chain-only`：**只重搭上半身 / 头部链**，不重装乐器控件（见下面"重跑 setup 之后"）。
- `--keep-test`：保留 test 控件（默认删）。
- `--skip-pose-check`：跳过动作等价采样（只做对齐/rest 网格/残留检查；调试用）。
- `--out`：默认在输入文件旁生成 `<原名>_string_flow.blend`；不允许覆盖输入文件。

### 重搭上半身 / 头部链（重跑过 setup 之后）

`setup_all_objects` 会把 `Look_At` 的本地位置重置回 `Middle_Hand` 的原点（架子鼓、古筝的模块
都这么写）。这时链的极向量跑到身体中间去了，胸颈会被掰歪——但文件已经没有 test 控件，
完整安装脚本会拒绝跑。用专门的一步修：

```powershell
& $blender -b --factory-startup `
  -P "$skill\scripts\install_instrument_controls.py" -- `
  --file "<工作目录>\<角色名>_架子鼓.blend" --performer Mia --instrument beat_bloom `
  --adapter-file "$skill\adapters\beat_bloom.py" `
  --head-chain-only --out "<工作目录>\<角色名>_架子鼓_修.blend"
```

它只做头链这一步：重摆 `Head_Control` / `Look_At`、摘掉旧的 `MD_*_upper` 再挂回去、
重新标定 `pole_angle`、跑一遍头链自检。rest 网格位移的基线取在"摘掉旧约束之后"，
所以即使旧链已经把躯干掰歪了，也不会把"修好它的位移"误报成"接链弄坏了网格"。

### 独立验收（test 删除后也能跑）

```powershell
& $blender -b --factory-startup `
  -P "$skill\scripts\verify_instrument_controls.py" -- `
  --file "<工作目录>\<角色名>_小提琴.blend" `
  --performer Mia --instrument string_flow --variant violin `
  --reference "<工作目录>\<角色名>.blend" `
  --report "violin_verify_report.json"
```

非 StringFlow 乐器再加 `--adapter-file`，与安装时同一份适配器。

`--reference` 给 rig 改造原件时，会把最终 rest 网格与原件逐顶点对照（Mia 实测 1.68 µm）。
`--allow-test` 允许 test 控件仍在（只检查它们没被引用，不判失败）。

## 扩展到其他乐器

脚本按「通用流程 + 每种乐器一张映射表」组织；新增乐器只改
`INSTRUMENT_ADAPTERS`（在 `install_instrument_controls.py` 顶部）：

```python
"key_ripple": {
    "config_module": "music_doll_blender.key_ripple.config",
    "config_class": "KeyRippleConfig",
    "config_kwargs": {},
    "controller_root": {
        "default": {"mode": "none"},   # 钢琴类对根节点无要求；吉他/手风琴填 bone
    },
    "test_to_short": {"H_L_test": "H_L", ...},
    "behavior_samples": [...],
}
```

要确认的事：

0. **controller_root 规则**：吉他/手风琴 `{"mode":"bone","bone":"上半身2"}`；小提琴/中提琴
   `{"mode":"bone","bone":"首"}`；大提琴/竖琴 `{"mode":"anchor_required"}`；其它 `{"mode":"none"}`。
   有变体的乐器用 `"variants": {...}` 分开；
1. **实际控件短名**：读该模块的 `add_controllers()` / 命名表，不要猜；
2. **父子关系**：尤其手指是否挂在手掌下、极向量是否挂在 ext 下；
3. **驱动的控件**：被 driver/约束驱动的控件（ext、pole）不能当成普通目标直接摆，
   要等驱动算完再摆；
4. **多乐器 / 多手**：手风琴这类左右键区、多个乐器槽的，映射表要按侧别拆开；
   第一版不要硬套小提琴的 1:1 表；
5. **动作样本**：选 2~4 个不会撞 IK 限制的动作（抬手、转手掌、手指内收、抬腿），
   先跑 `--skip-pose-check` 看对齐，再开动作验收；
6. **有没有头部控件**：模块建不建 `Head_Control` / `Look_At`？建了就往适配器里加 `head_chain`
   （短名，脚本自己拼后缀）；只建 `Head` 这类身体部件控件、或者没有 `Look_At` 的
   （`wind_rise` 只有 `Head_Control` 没有视点），就**不要**写，链缺极向量会掰歪。

当前只实测了 `string_flow / violin`。`cello` 的 `anchor_required` 分支和参数已经接好，
但大提琴的控件映射、动作样本还没实测；竖琴（`harp_glide`）同理。第一次做这两类时，
先 `--skip-pose-check` 核对控件是否齐全、锚点是否正确，再补动作样本。

上半身 / 头部链在米娅的**架子鼓、古筝、钢琴**上实测过（三个模块的 `Look_At` 父级都叫
`Middle_Hand` / `Mid_Hand`，但驱动方式不同：架子鼓走动画关键帧、古筝和钢琴由双手驱动）。
换成别的乐器模块时，先确认 `Look_At` 挂在哪、`Head_Control` 上那条 Track_To 的轴与上方向。

## 常见问题

**Q：初始化报「名字只能使用英文字母和数字」**
A：`create_performer` 的硬限制；换 `Mia` / `Miya` 这类 ASCII 名字，不要用中文。

**Q：Blender 里一切正常，进 Unreal 后头部（或手、鼓槌）落到身体另一侧 / 腰以下**
A：先查父子关系，不是动画数据坏了。`Ctrl+P`（Keep Transform）或把 `matrix_parent_inverse`
写成父级世界矩阵的逆，会让 `location` / `rotation` 里存下世界值 —— Blender 里两项抵消、自洽，
导出后引擎按"父级 × 本地"再乘一遍父级就飞了。查 `matrix_parent_inverse` 是不是单位阵
（`check_parent_inverse.py` 或 verify 的 `parent_inverse` 一节）；修法见第 5 步那一段，
修完**必须重录基准姿势**。

**Q：为什么只有某个控件坏，其它都正常**
A：只有它挂在"带旋转 / 缩放的父级"下面。挂在 `controller_root`、单位变换父级下的控件，
"局部值"与"世界值"本来就相等，所以看不出区别；一旦父级是乐器支点（竖琴 95°）、手腕（米娅 98°）、
带缩放的根节点，同一串数字换个引擎就落到别处。

**Q：setup 成功，但实际控件都在原点**
A：正常。`create_or_update_object` 只建不摆；第 4 步负责摆。

**Q：对齐后控件变成巨大的方块**
A：把 test 的完整 `matrix_world` 抄过去了，缩放 1.0 覆盖了实际控件自己的缩放（StringFlow 的 0.1 会变成 1.0）。
只抄 loc/rot，scale 用实际控件原来的；钢琴/吉他等 EMPTY 显示体本身是 1.0，不要拿“0.1”去套所有乐器。

**Q：极向量摆完又被推走**
A：`pole_*` 的父级 `ext_*` 有 driver + Damped Track。先摆手指、`view_layer.update()`，
再摆 pole；顺序反了就会被驱动覆盖。

**Q：转头/弯腰时乐器不跟，或 controller_root 还在原点**
A：第 3 步没做，或约束没接上。`controller_root` 必须有 `COPY_LOCATION` + `COPY_ROTATION`，
目标 = 骨架，subtarget = `首`（小提琴）/ `上半身2`（吉他、手风琴），WORLD/WORLD。
先做这一步，再摆其它控件；反过来做会把已对齐的控件整体带偏。

**Q：大提琴/竖琴为什么脚本直接报错**
A：尾钉/支点没有默认值。必须先给 `--anchor-object` 或 `--anchor-position "x,y,z"`，
否则 `controller_root` 没有依据，后面的控件对齐不能做。

**Q：非 StringFlow 乐器怎么跑**
A：用 `--instrument <id> --adapter-file adapters/<id>.py`。安装和验收要用同一份适配器；
适配器里的 `instrument` 必须与 `--instrument` 一致。

**Q：吉他为什么多出 F_L_Mia / FP_L_Mia**
A：吉他模块不生成脚控件，但腿 IK 仍需要目标；适配器的 `fallback_controls` 在 test 脚控件原位
补了空物体，腿约束改指它们。这是正常的，不是多建的垃圾。

**Q：手风琴的 left_bone / right_bone 要不要接**
A：不要。它们是键区骨骼跟随器，目标取决于使用者自己的键区骨骼；安装脚本只处理 controller_root
和 28 个 test 对照项，不应把 left_bone/right_bone 的目标乱填。

**Q：手风琴为什么没有键区记录器**
A：模块只有在骨骼已保存乐器属性时才建 `lb*/kbd_*/rb*` 记录器。先跑一次安装得到控件，
在面板保存设置后再点一次「设置所有对象」；重复 setup 不会重置已摆好的记录器，也不会重复建约束。

**Q：手风琴的左手背带不跟手**
A：按顺序查三处——① 背带曲线的父级是不是键区跟随器 `left_bone_<后缀>`（不是人物骨骼）；
② 曲线上有没有 Hook 修改器指向 `hand_back_<后缀>`；③ 钩子的 `vertex_indices` 是不是空的
（空 = 一个控制点都没绑，等于没钩，这是最常见的）。再确认 `hand_back` 挂在 `H_L` 下、被拖到了手背。
三层都在，拖 `H_L` 时 `left_belt` 顶点才会动；这跟 `hand_back` 自己有没有被拖走是两件事。
绑定点用 `scripts/wire_bellows_belt.py` 补（无头可用）；它只绑整条曲线，靠衰减半径压住远端。

**Q：`hand_back` 为什么跑到离手掌很远的地方**
A：模块在旧版里用 `bpy.ops.object.empty_add` 建空物体时没给位置，Blender 会把它建在 **3D 光标**上；
随后挂到 `H_L` 下又不改本地坐标，于是"光标位置 + 手掌位置"叠了一份，看起来掉到脚底。
现在建空物体一律显式落在原点，`hand_back` 第一次挂到手掌时还会把本地 transform 归零
（parent inverse 也是单位阵）。已经中招的文件：把 `hand_back` 的本地位置清成 0（或重跑 setup 前先删掉它）再拖到手背。

**Q：古筝整体移动/缩放后膝盖朝向不对**
A：古筝的脚极向量 `F_L_pole/F_R_pole` 没有父级，不跟 `ZD_Mia` 根走。整体挪人/缩放时要么手动挪 pole，
要么先把它们挂到合适父级；静置演奏不受影响。

**Q：verify PASS 是不是所有乐器专属对象都查过了**
A：不是。通用 verify 只断言 28 项映射、根节点跟随、极向量、动作等价、rest 网格，
以及（声明了 `head_chain` 的乐器）上半身 / 头部链的九项。
手风琴的 `left_bone/right_bone`、古筝的脚 pole、架子鼓的 `stick_L/R` 等模块额外对象，要按各乐器小节人工抽查。

**Q：架子鼓 setup 报 dependency cycle**
A：这是 beat_bloom 模块自身的循环（`Head_Control` 的 Track_To 指向 `Look_At`，而某些驱动又读
`Head_Control`）；验收仍能通过。记录即可，不要为了消警告去改模块或删对象。
本 skill 接的链是"骨骼约束 ← 控制器"，不参与这个环。

**Q：手指根部的极向量在对齐后仍和 test 不完全一致**
A：rest 下应完全一致（Mia 1.34e-7 m）。如果差很多，检查是不是把 pole 摆在了 `ext` 更新之前。

**Q：替换完约束目标里还有 `_test`**
A：漏了 `pole_target`，或者漏了驱动/修改器里的引用。脚本的 `find_remaining_test_references`
会把这些都列出来；test 控件之间的父子关系不算。

**Q：腿部 IK 到不了目标**
A：先看 `use_ik_limit_*`；MMD 骨骼限制会让大位移留余量。test 控件也一样到不了，
用「test vs 实际逐骨对比」判定，不要清限制。

**Q：右手只动 H_R，手指不跟**
A：小提琴右手手指挂在 `Bow_Controller`，不是 `H_R` 下；拉弓要动 `Bow_Controller`。

**Q：拖头部控制器，胸颈跟着弯；挪视点，头跟着转——这是要的吗**
A：是。拖 `Head_Control` 弯的是上半身（颈→上胸→胸的 IK），转头看的是 `Look_At`。
两者正交：一个管"上半身朝哪摆"，一个管"头看哪儿"。这是本 skill 第 6 步装的那条链。

**Q：头部控制器摆在哪**
A：摆在颈骨尾端（= 头骨关节）。**不要**再往上/往前挪一点当"头心"：那个偏移会让 rest 下
IK 把躯干掰歪（作者成品偏了 1.4 cm，rest 网格被拉走约 1 cm）。摆在关节上时 rest 是这条
链的精确解，实测 rest 网格位移 2 µm。

**Q：视点为什么要摆在正前方、还要挂在 Middle_Hand 下**
A：放正前方给 IK 当极向量，胸颈才会往"看的方向"弯，而不是歪着弯（和膝盖极向量放身前的道理一样）。
不摘父级是因为模块的设计就是"视点跟着双手中点走"——手在哪儿演奏，头就看哪儿。

**Q：瞬移视点之后胸颈歪了**
A：视点同时是极向量。把 `Look_At` 挪到人身后/头顶，上半身就往后/往上弯——不是 bug，
是"视点即弯曲方向"的直接后果。要另给它一个独立极向量才能分开，本 skill 没做。

**Q：重跑过 setup 之后头歪了 / 胸塌了**
A：`setup_all_objects` 会把 `Look_At` 的本地位置重置回 `Middle_Hand` 原点（架子鼓、古筝的模块
都这么写），极向量跑到身体中间，胸颈就被掰歪。用 `--head-chain-only` 重搭一次这条链
（见上面"重搭上半身 / 头部链"）。

**Q：带头部控件的乐器，为什么动作等价验收能过（视点明明会跟着手跑）**
A：采样期间脚本会临时静音 `MD_IK_upper` / `MD_Rot_upper`。视点跟着手走会把躯干带弯，
那是设计行为；链本身由独立的功能探针验收（拖控制器、转头、看视点、往极向量那侧弯）。

**Q：上半身链的链长为什么是 3 而不是 4**
A：链长 = 颈骨往上数、到腰骨**之前**的级数（`首 → 上半身2 → 上半身`）。把 `腰` 包进来，
一动腰就带着 `下半身`（腿）一起转。脚本认链时会打印"停在腰之前"这一行，改 `--neck-bone`
或适配器里的 `chain_count` 可以覆盖。

**Q：能不能在原始 rig 文件上直接跑**
A：不要。脚本默认另存；原始 rig 文件留着做对照和回退。

## 实测记录（作者环境的验证日志）

> 下面的表格是作者在自己工作目录里跑出来的记录，`instruments/...`、`temp/rig_work/...` 是当时的目录布局，
> 不用照着建 —— 有用的是结论、映射表和各项误差量级。

### 第一次全量（2026-11-24）

米娅的 6 个乐器版本都已用同一套脚本生成并独立验收（`instruments/<乐器>/verify_report.json`）：

| 乐器 | 文件 | `controller_root` | 验收 |
|---|---|---|---|
| 小提琴 | `violin_work/米娅-星彩_小提琴.blend` | 颈骨 `首` | PASS |
| 钢琴 | `instruments/key_ripple/米娅-星彩_钢琴.blend` | 无要求 | PASS |
| 古筝 | `instruments/zheng_drift/米娅-星彩_古筝.blend` | 无要求 | PASS |
| 架子鼓 | `instruments/beat_bloom/米娅-星彩_架子鼓.blend` | 无要求 | PASS |
| 吉他 | `instruments/fret_dance/米娅-星彩_吉他.blend` | 胸骨 `上半身2` | PASS |
| 手风琴 | `instruments/bellows_pulse/米娅-星彩_手风琴.blend` | 胸骨 `上半身2` | PASS |

> 这批文件是在**第 6 步（上半身 / 头部链）之前**生成的：28 项映射都对，但架子鼓 / 钢琴 / 古筝
> 这三个版本里 `Head_Control` / `Look_At` 还躺在原点、人物没接上去。按现在的脚本重跑一次即可；
> 已经在用的文件也可以直接跑 `--head-chain-only` 补这一步（它不重装乐器控件，只把头链重搭一次）。

各版本共同结果：28 个实际控件齐全、0 个 test 残留、6 条极向量链 0°、rest 网格对原件 2.8~3.3 µm；
动作等价手臂/手掌/腿约 1~2 µm，手指约 0.98 mm / 3.18°（实际极向量随手指的设计差异）。

### 上半身 / 头部链（2026-11-27）

在 `temp/rig_work/mia/headchain_test/` 里把几种来源都跑通了（除最后一条，输入都是
`米娅-星彩.blend`：650 骨、28 个 test 控件、1 单位 = 1 米）：

| 来源 | 做法 | 结果 |
|---|---|---|
| 没有链（老文件） | 脚本从零搭 | 链 `首 → 上半身2 → 上半身`（3 节）、`pole_angle` 90°、rest 网格 2.0 µm、11 项自检全过 |
| rig 阶段已搭好 | 先跑 `rig_upper.py` 造 test 链，再装乐器控件 | 映射 30 项、替换 35 处、`pole_angle` 沿用 90°、rest 网格 0.0 m、test 30 个已删 |
| 装好了但视点被 setup 重置 | `--head-chain-only` 重搭 | 把 `Look_At` 从身体中间挪回正前方、rest 网格 2.0 µm、再验收 PASS（幂等：对已经正确的文件再跑一次同样过） |
| 旧架子鼓（模块老版本、带 cycle） | 对已有文件跑 `--head-chain-only` | 11 项自检全过、rest 网格 2.0 µm、随后的独立验收 PASS |

实测数字（各项一致）：链长 0.4330 m；`Head_Control` 离颈尾 0 m；视点在人正前方 0.433 m
（链长 × 1.0）；四档探针下颈尾离控制器最大 0.56 mm（容差 8.7 mm）、头朝向差 0°、
头 Z 轴指向视点 0.07°、中间关节朝极向量偏 0°；`use_connect` 补了 `上半身2 / 首 / 頭` 三处。

顺手回归了另外三条：古筝（`Look_At` 挂在被双手驱动的 `Middle_Hand` 下）、钢琴（`Mid_Hand` 驱动、
控件是 EMPTY）两项都装完 + 验收 PASS，rest 网格均 2.0 µm；吉他（没有头部控件，用
`fallback_controls` 补脚控件）装完 + 验收 PASS，rest 网格 1.4 µm、进度块里头链一行写 `absent`
——说明这一步没把不带头部控件的乐器改坏。

对照作者手工做的成品（同一角色的架子鼓版 `.blend`，不在仓库里）的三处差异：

1. 他的 `Head_Control` 在颈尾**前上方约 1.4 cm**，rest 下 IK 把躯干掰了约 1 cm（颈尾离控制器 0.99 cm）；
   我们摆在颈尾上，rest 是精确解。**按规矩摆，不要照抄他的偏移。**
2. 他的 `Look_At` 在正前方约 87 cm（≈ 2× 链长）；我们取 1× 链长。方向一致，
   距离只影响视点的疏密，不影响弯曲平面。
3. 他的约束名是手工加的 `IK` / `Copy Rotation`，链上关节 `use_connect` 全是 0
   （拖控制器时链能散）；我们用 `MD_IK_upper` / `MD_Rot_upper` 命名、并在关节本来就重合时接上。

### 米娅全套文件复查：父子关系（2026-11-28）

作者在米娅-架子鼓上遇到"Blender 里正常、进 Unreal 头/手落到别处"，修法是"先把出问题的控件
`Alt+P`（保持变换）摘下来 → `Ctrl+P` 不带 inverse 挂回去 → 重录所有基准姿势"。
事后把 `temp/rig_work/mia/` 下 47 个 `.blend`（6 个乐器版 + 各阶段副本）逐个数了一遍
`matrix_parent_inverse`：

| 类别 | 文件数 | 结果 |
|---|---|---|
| 还留着 rig 阶段 `*_test` 控件的（`米娅-星彩.blend`、各备份、`headchain_test/上链*`、`violin_work/试装*`） | 11 | **每个文件 20 处**：`I/M/R/P/T_*_test` 与其 pole 挂在 `H_*_test`（rest 朝向 98.4°）下，`matrix_parent_inverse` 是手腕世界矩阵的逆，`location` 存的是世界值；"父级世界 × 本地"与真实位置差 **1.18 m / 98.4°** |
| 乐器阶段成品（6 个乐器 + `instruments/` 与 `headchain_test/` 里的副本） | 36 | **0 处**：模块自己只写 `parent`（不动 parent inverse），test 控件在导出前已删除，所以导出的都是真局部值 |

源头在 rig 阶段的 `rig_apply.py`：手指控制器挂到手腕下时写的是
`matrix_parent_inverse = hand.matrix_world.inverted()`（保留变换），于是 `location` 记的是世界值；
录制基准用的正是 `obj.location`（`beat_bloom/state.py` 的 `_read_ctrl`），录进去的也就是世界值，
导出器再原样写进 `.drummer` / `.harpist` —— 引擎按"父级 × 本地"一乘，头/手就飞了。
2026-11-28 已把 `rig_apply.py`、`rig_units.py`、`install_instrument_controls.py` 里的四处改成
"parent 设好后把 parent inverse 归零，再写回世界矩阵"，并给 `rig_verify.py` /
`verify_instrument_controls.py` 各加了一条断言。

**同一批文件里还有一处要留意**（与父子关系无关）：这些乐器版都生成于第 6 步之前，
`Head_Control_Mia` 还在原点（离头骨 1.46 m），`首` 上也没有 `MD_IK_upper`（只有 `古筝_上链`
搭了一条还指着 test 控件的链）。这种文件拿去导 `.drummer`，头会被拉到原点 —— 正是"头停在腰以下"那类现象。
用 `--head-chain-only` 补一次链再录基准（见上面"重搭上半身 / 头部链"）。

老文件的修法（已经导过 Unreal 的那批）：`Alt+P` 保持变换摘下 → `Ctrl+P` 不带 inverse 挂回 →
**重录全部基准姿势** → 重新导出。只改父级不重录，旧基准里仍然是世界值。

### 手风琴 + 头部链（米提亚，2026-12-05）

第一份**带真实手风琴资产**的手风琴安装（之前的 `米娅-星彩_手风琴.blend` 只有控件、没有琴）。
输入：`米提亚_手风琴.blend`——两套骨架（`米提亚_arm` 783 骨 + `accordion` 48 骨）、28 个 test 控件、
`unit_scale = 0.01`；对照文件 `瓦列里.blend`（一套骨架 859 骨、按钮式右手、作者已摆好演奏手位）。

| 阶段 | 做了什么 | 结果 |
|---|---|---|
| 上半身 / 头部链 | `rig_upper.py`：链 `首 → 上半身2`（`上半身1` 未分类就停，只 2 节）、`pole_angle` 90° | 8/9 项自检过；duty 项报 0.000133（假警报：单位是 cm，实为 1.3 µm） |
| 并骨架 | 48 骨 + 33 条约束复制进 `米提亚_arm`；`left/right` → `left_bone/right_bone` 含顶点组 | 831 骨；5 个网格逐顶点最大 0.00016 单位（1.6 µm） |
| 装控件 | 先写键盘布局的乐器属性，再 `--instrument bellows_pulse` | `controller_root` 跟 `上半身2` 误差 0；28 项映射；约束替换 32 处 |
| 对齐 / 验收 | 对齐 + rest 网格 + 动作等价 + 极向量 | 0.0000162 单位（0.16 µm）／0.000083 单位（0.83 µm）／0.00102 单位（10 µm）、0°；6 条极向量 0° |
| 接线 | 跟随器 + 手掌写回 + 键区网格改挂 + 枢轴替换 + 记录器 | 人物网格 0.000016 单位；风箱骨 8 处引用改指新枢轴；旧枢轴删除 |
| 模块自检 | `config.check_all_objects` + `io.export_accordion` | 控制器 47/47；导出 `keyboard` 配置、11 个记录器、10 个极向量、4 个脚控件 |

功能探针（单位 = cm）：枢轴各外移 6 → 风箱包围盒 +12.0、键区骨位移 6.000、键盘相对键区骨 17.604→17.605；
拖 `H_L` 上移 5 → `左手首` 位移 5.0001；拖头部控制器侧移 6 → `首` 4.44、风箱跟着胸骨走且手相对键区骨不变。

两个已知现象（不是接线错误）：

1. **头部控制器往上拖几乎不动**：链朝前弯、极向量在正前方，`Header_Control` 上移 8 只把颈尾抬 0.28。
   抬头请**旋转**控制器（头骨复制旋转），前后/侧向/低头都正常（`前伸 15%` 颈尾差 0.0006、`低头 12%` 差 0.00005）。
2. **`check_all_objects` 会把记录器名字打成元组**（`('kbd_lowest_near', 'right_bone', (0,0,0))_mitiya`），
   于是报「记录器 0/11」。这是模块里那一处没解包元组的小 bug，记录器本身是齐的、导出也正常；
   看到这条别去重建对象。

背带这一环当天的实测（对照瓦列里）：

- 米提亚资产的背带曲线 `left_curve` 原本**没有 Hook**，`hand_back_mitiya` 又被 3D 光标问题甩到了脚底
  （本地坐标等于左键区跟随器的创建位置，世界 z = −21.88），所以看起来"背带完全不跟手"。
- 瓦列里的钩子绑定在中间控制点上（`vertex_indices = [3,4,5]`）；拖 `hand_back` 5 单位，
  `left_belt` 顶点最大位移 2.44、1264 个顶点动；把钩子 `show_viewport` 关掉，同一个动作位移 0。
- 绑定能无头做，但**必须进编辑模式**：物体模式下调 `hook_add_selob`，poll 一律 False；
  进编辑模式 `curve.select_all(SELECT)` 后再调，后台直接成功，`vertex_indices` 写成 `[0..8]`（整条曲线）。
- 米提亚实测（`wire_bellows_belt.py`，衰减半径 8.59）：拖手掌 5 单位 → `left_belt` 最大位移 4.46、
  115 个顶点动，背带根部 10 个顶点最大只有 0.026；重复跑只保留一个 Hook。


### 乐器的特殊点

- **吉他**：模块不生成脚控件，适配器用 `fallback_controls` 在 `F_L_test/F_R_test/FP_L_test/FP_R_test`
  原位补 `F_L/F_R/FP_L/FP_R` 空物体，腿 IK 目标改指这些控件；`controller_root_offset` 保留。
  `--variant finger_style|electric|bass` 会切换 `Instruments` 枚举，不再静默忽略。
  fallback 挂在 `FD_<名字>` 演奏者根、`Controllers_<名字>` 集合，`F_*` 显示 CUBE、`FP_*` 显示 CIRCLE。
- **手风琴**：**先并骨架再装控件**，完整步骤见上面「手风琴（BellowsPulse）：比别的乐器多三件事」。
  setup 已建目标留空的 Copy Location/Copy Rotation，安装时只填 `H_*` / `HP_*` / 枢轴 / `left_bone` 这一批的通用项；
  `left_bone/right_bone` 的目标**故意留空**（往哪个键区骨骼接是资产的事）。
  注意：模块只在骨骼已保存乐器属性时才建键区记录器；先写设置再 setup，否则只有控件。
  另外，给 `left_bone` 接上目标会让手掌整体位移（实测 1.141 m / 本例 80 cm），**接线后必须把
  `H_L/H_R/HP_L/HP_R` 的世界矩阵写回去**，光接不写手就飞了。
  左手背带靠 `hand_back` + 曲线上的 Hook 跟着手走（见上面「左手背带怎么被控制」），
  绑 Hook 用 `scripts/wire_bellows_belt.py`（无头可跑）；`hand_back` 的位置由作者拖到手背，
  模块只保证它建在手掌原点、父级是 `H_L`、parent inverse 是单位阵。
- **架子鼓**：`Middle_Hand` 是双手中点（位置由动画关键帧提供），`Look_At` 挂在它下面，
  `Head_Control` 用 TrackTo 看向 `Look_At`，`Middle_Hand` 上还有一条 -Z 轴指向
  `controller_root` 的 Damped Track。模块还有 `stick_L/R` 等非 28 项控件；
  其中 `Head_Control` 默认停在原点，GUI 录 state 前要把它摆到头部。鼓组物体本身需要 GUI
  load_drumkit，安装脚本只建控件。旧场景里的 `Invert_Middle_Hand` / `Virtul_Middle_Hand` /
  `Head_Forward` 由 Setup 自动删除。
- **钢琴**：手指编号是 0..4 = 小指→拇指、5..9 = 拇指→小指，映射表按这个顺序，不能按 `T/I/M/R/P` 直译
  （子代理用 `MD_IK_thumb/index/pinky` 的解剖骨名交叉验证过）；实际控件是 EMPTY，不是提琴的 0.1 MESH。
- **古筝**：拇指极向量是 `TP_L/TP_R`，脚极向量是 `F_L_pole/F_R_pole`；`Middle_Hand/Look_At/Head_Control`
  是模块自带的世界对象，不属于 28 个替换项。脚极向量 `F_*_pole` **没有父级**（模块设计），
  整体平移/缩放古筝根时它们不跟，膝盖朝向可能歪；静置演奏无影响，整体挪人/缩放时要留意。

独立验收覆盖 28 项映射、根节点跟随、极向量、动作等价、rest 网格，以及声明了 `head_chain` 的
乐器的上半身 / 头部链；乐器模块自己的额外对象（手风琴跟随器、古筝脚 pole、架子鼓 `stick_*` 等）
不在 verify 的通用断言里，需要按上面各乐器小节人工抽查。

### 小提琴细节

- 输入：`<工作目录>\<角色名>.blend`（rig skill 改造完成，650 骨，28 个 test 控件）
- 输出：`<工作目录>\violin_work\<角色名>_小提琴.blend`
- 演奏者：`Mia`，乐器：`string_flow`，变体：`violin`，骨架：`米娅-星彩_arm_Mia`
- `controller_root`：`COPY_LOCATION` + `COPY_ROTATION` 跟随 `首`，误差 `0.0 m / 0.0°`；
  颈骨转 5° 时根节点转 `4.99997°`，颈骨转 15° 时 `H_L` 移动 `0.122 m`
- 控件：28 个实际控件；约束/驱动引用替换 32 处；test 控件已删除
- 对齐：1.34e-7 m / 0°；rest 网格：1.74e-6 m（安装时）/ 1.68e-6 m（对原件）
- 动作等价：手臂 1.17e-6 m、手掌 1.28e-6 m、腿 1.17e-6 m、手指 9.81e-4 m / 3.18°（极向量随手指的设计差异）
- 极向量：6 条链全部 0°
- 未做：小提琴琴体 Mesh 尚未登记（`md_instrument_obj` 为空），需要时导入琴体再 `--instrument-object`；
  实际演奏动画 / `.violinist` 导出不在本 skill 范围内。
- 视觉：只用 Workbench 做了 sanity 抽查；最终观感请作者在 GUI 里确认。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/install_instrument_controls.py` | 初始化 + setup + controller_root 对齐 + 控件对齐 + 替换 + 上半身/头部链 + 验收 + 删 test + 另存；`--head-chain-only` 只重搭头链 |
| `scripts/head_chain.py` | 上半身 / 头部链：认躯干骨、摆控件、连关节、颈上 IK、头骨复制旋转、标定 `pole_angle`、自检探针 |
| `scripts/verify_instrument_controls.py` | 独立验收：controller_root 跟随、控件齐全、无 test 残留、极向量、动作响应、rest 网格对照、**父子关系（parent inverse 必须为单位阵）**、上半身 / 头部链 |
| `scripts/wire_bellows_belt.py` | 手风琴左手背带：把手背曲线 Hook 到 `hand_back`（编辑模式绑定，无头可用），设 SMOOTH / 衰减半径，`--verify` 拖手掌量跟随位移 |
| `adapters/key_ripple.py` / `beat_bloom.py` / `fret_dance.py` / `bellows_pulse.py` / `zheng_drift.py` | 各乐器的 test→实际映射、controller_root 规则、head_chain 声明、动作样本、fallback 控件 |

两个入口脚本都支持 `--help`（`head_chain.py` 是被它们 import 的模块，没有命令行）；
核心判据和实测数字在本文件里，脚本只负责执行。
