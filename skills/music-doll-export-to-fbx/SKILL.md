---
name: music-doll-export-to-fbx
description: 把 MusicDoll 的演奏者 / 乐器 / 零配件导出成一组 fbx，供 Unreal 组装整个人物：先过「单位 0.01 米 + 骨架在原点」闸门，再把每个 mesh 分成「骨骼网格 / 带形态键的部件 / 普通部件」，判出它的真实父级（世界原点还是某根骨），烘焙到各自的导出空间，一个 fbx 一个部件，写一份 manifest.json 记录每个 fbx 要挂到哪儿，再写一份 rig.json 记下这个演奏者身上的约束（IK 链、复制旋转权重、骨↔控件对应）和数据文件路径；同时盘点每个导出网格上有什么材质、每个材质的贴图在哪（含打包进 .blend、原始路径已失效的 MMD 贴图），把用到的图另存成 textures/ 并记进清单，供 Unreal 侧放进资产同目录手工接材质；最后把这批 fbx 导回 Blender 逐顶点验收。当用户说「导出 fbx」「导到 Unreal」「把这套鼓导出去」「准备进 UE 的资产」「把模型拆成 fbx」「贴图在哪/贴图没带出去」时使用。English trigger phrases — "export this performer for Unreal", "one fbx per part with a manifest", "prepare the assets for UE", "why is the scale wrong after export", "split the model into fbx", "where did the textures go".
---

# MusicDoll 导出 FBX

## 这套东西解决什么

Blender 里的人物是一套控制体系：骨架、控制器方块、一堆中转空物体。UE 里没有这些——
**UE 的 mesh 不能挂到空物体上，只能挂到骨头上**。所以导出要做的事只有两件：

1. 把每个 mesh 的「真实父级」搞清楚：它到底是世界的固定物体（鼓台、凳子），还是跟着人物某根骨走
   （鼓棒跟手）；
2. 把每个 mesh 的坐标烘焙到对应的空间里，一个部件一个 fbx。这样 UE 那边按清单把 fbx 挂到骨头上（相对变换保持 0）
   或者直接摆原点，位置就都对得上。

**为什么要"烘焙"，不能原样导**：Blender 里鼓棒的父级是一个 8 顶点的控制器方块，方块又是空的子级。
这个父子关系进了 UE 没有对应物，会整条丢掉；而 mesh 自己的变换带着 100 倍缩放、父级逆矩阵这些东西，
原样导进去位置就飞了。烘焙就是把「它现在在世界里的样子」折进顶点，把物体变换清成单位矩阵。

**环境**：实测于 Blender 5.0（Windows），脚本只用 `bpy` 标准 API，不依赖本机路径；命令行示例见「跑脚本」一节。

## 什么时候别用它

- **单位还不是 0.01 米、骨架还没改造过**：先跑 `music-doll-rig`（它负责单位 + 缩放 + IK + 朝向）。本 skill 只检查，
  不替你改文件。
- **想连动画一起导**：这里明确不导动画（`bake_anim=False`）。演奏动画归别的流程。
- **场景里有第二个演奏者**：用 `--armature` 指定这一份导谁，不要一次导两个。
- **只想看结构、不动文件**：直接跑 `fbx_analyze.py`，它只读。

## 第 0 步：闸门（人先改，脚本不替人改文件）

导出前必须满足下面五条，任何一条不过脚本就直接退出（不写 fbx）：

| 闸门 | 判据 | 不过怎么办 |
|---|---|---|
| `unit_0.01m` | 单位系统 Metric、单位比例 0.01、长度 Meters | 属性编辑器 → 场景属性 → 单位，改成 Metric / 0.01 / Meters |
| `armature_resolved` | 场景里恰好一套骨架（或 `--armature` 指定） | 多套骨架时用 `--armature <名字>` |
| `armature_at_origin` | 骨架的位置 / 旋转 / 缩放都是 0 / 0 / 1 | 选中骨架，侧栏物体属性归零；有父级先 `alt+p` 清父级 |
| `skeletal_mesh_identity` | 骨骼网格自己的物体变换是单位矩阵 | 骨骼网格应当以骨架为父级且自身变换归零；**不要对它单独应用变换**（会破坏绑定） |
| `parent_binding_sane` | 每个有父级的物体：**父级世界矩阵 × 本地变换 = 真实世界位置**（自身约束能解释的不算错） | 先用 `parent_binding_check.py` 定位，再清父级逆矩阵、按旧逆矩阵重算演奏者数据；见下 |

为什么卡单位：场景单位 0.01 米时 1 个单位 = 1 厘米，网格数字（身高 177）进 FBX 就是 177 cm，
UE 按厘米读正好 1.77 m。单位是 1.0 的话，同一份网格会被当成 177 米——这不是"偏一点"，是完全没法用。
实测 `辛焱_D_export.blend` 就是单位 1.0，闸门直接拒了（exit 2）。

为什么卡骨架原点：骨头的世界矩阵是「导出空间」的原点。骨架不在原点，导出的骨头坐标整体平移，
绑上去的鼓棒就跟着偏。

为什么卡父级绑定：Blender 算世界位置时是 `父级 × 父级逆矩阵 × 本地`，而**引擎和导出端只算 `父级 × 本地`**。
用「保留变换」挂过父级的物体，父级逆矩阵会留下父级当时的世界矩阵的逆——Blender 里看着一切正常，
到了只认「父级 × 本地」的地方（UE 的 Control Rig、演奏者数据文件、按本地变换重建的导出流程）
就会整体错位。米娅那把小提琴就是这么坏的：控制器显示在琴上，数据文件里却差了一米多。

判据只看「本地变换能不能还原出真实位置」，所以带 delta transform 的物体不会误报；
自身挂着复制/跟踪约束的物体（那类差异是约束造成的、UE 侧由 Control Rig 复现）也不计入。
**父级逆矩阵的浮点级脏値按单位阵处理**（偏差小于 `PARENT_INVERSE_NEGLIGIBLE`，实测在 1e-5 级、
位置差不足 0.01 mm）：这类存盘/桥接留下的尾巴不影响任何结果，不报、不修；
真正的「保留变换」误绑是 1e-1 以上，两者差四个数量级，不会混。
单独检查任意文件：

```bash
blender -b -P scripts/parent_binding_check.py -- "某个演奏者.blend"          # 单个文件
blender -b -P scripts/parent_binding_check.py -- "演奏者目录" --json 报告.json # 整个目录
```

它和导出闸门用同一份判据（`fbx_common.parent_binding_offenders`），所以「本地查过是干净的」
就等于「导出闸门会放行」。

### 导出骨架前：先禁用全部约束，再查依赖循环

**硬性要求：从 Blender 导出骨架（骨骼网格）时，导出前必须先暂时把人物身上所有约束都禁用——所有物体的约束和所有姿势骨上的约束，逐个 `mute = True`；然后再把骨架切到 `REST` 导出；导出结束后必须逐个恢复原来的 mute 状态（原本就禁用的保持禁用，原本启用的重新启用）。**

为什么：Blender 5.0 的 FBX 导出器写骨骼节点变换时读的是**原始骨架对象**的姿势缓存，不是求值副本。骨架里有循环依赖时，直接切 `REST` 可能只刷新了求值副本，原始骨架的个别骨仍留着旧姿势（实测婕德是 `MCH_ひじ.L/R`，原始骨架偏差 8.46 / 15.81，求值副本 0 偏差）。这个旧姿态会被写进 FBX 的骨骼节点，UE 导入时又把它当作参考姿势，于是 2 根 MCH 骨连同子孙共 8 根骨的 rest 全错。

**只 mute 还不够**：实测在 `POSE` 下禁用全部约束后，必须先 `bpy.context.view_layer.update()` 一次，再切 `REST` 并再 update，原始骨架的缓存才会归位；mute 完立刻切 `REST` 仍会残留旧姿态。

可单独检查某个文件是否吃这一套（不保存文件，只读）：`blender -b "<模型.blend>" -P scripts/check_rest_with_constraints_muted.py -- --armature <骨架名>`，输出的 `deviations_after_mute_then_rest=0` 且 `restored=yes` 才算通过；场景只有一套骨架时可省略 `--armature`。

`fbx_export.py` 已自动执行这一整套：导出前 `mute_all_constraints`（场景内所有物体约束 + 骨骼约束）→ 在 `POSE` 下更新视图层 → 切 `REST` 并更新 → 逐个导出 → `finally` 恢复原 `pose_position` 和每个约束原来的 mute 状态（中途失败也会恢复）。它只临时 mute，不删除也不改写约束，不保存源 `.blend`。**不要绕开 `fbx_export.py` 直接 `bpy.ops.export_scene.fbx` 导骨架**；若手点或自己写导出脚本，必须照这个顺序禁用和恢复。

这一条不在上面五条的自动闸门里，但**导出 fbx 之前仍必须先检查**：骨架的约束里有没有依赖循环
（一条约束要读某根骨的结果，而那根骨的结果又反过来依赖这条约束或它的受动骨）。

怎么查：Blender 打开或求值文件时，如果存在循环会在日志里打印
`WARNING Dependency cycle detected:`，结尾还有汇总 `WARNING Detected N dependency cycles`。
跑 `fbx_analyze.py` / `fbx_export.py` 时 Blender 的启动输出里也会出现这两句——检查完整日志，
不要只看脚本最后几行或退出码。也可以先在终端用 `blender -b "某个演奏者.blend"` 打开看一眼。

发现循环之后：

1. **先告诉用户，不要当成没事直接导出。** 把日志里循环展开说清楚：哪套骨架、哪些骨、哪几条约束成环。
   `Dependency cycle detected` 后面会逐行列出 `OB<骨架名>/<骨名>/...` 以及通过什么关系依赖
   （`via 'Copy Rotation'`、`via 'IK Solver Result'` 等），照这些行说明即可。
2. **建议用户先修复依赖循环，再导出 fbx。** 循环会让姿态求值依赖求解顺序，Rest Position 或切换模式时
   可能残留旧姿态矩阵。实测 `神里绫华-花时来信.blend`：`腕.L/R` 上的 `Copy Rotation`（抄 `手首.L/R`
   的局部 Y 旋转，影响 0.2）与 `ひじ.L/R` 上的 IK 互相成环（12 个循环），切 Rest Position 后骨架明明已归位，
   蒙皮仍被残留的肘部姿态矩阵拉歪手臂 186 个顶点，最大约 32.7 cm；删掉成环约束后 REST 才恢复干净。
   上述禁用约束的做法能保证导出的 rest 是干净的，但循环本身仍会让 UE 侧的约束复现和行为存在风险。
   本 skill 不自动删除或改写约束；导出时只临时 mute、导出后原样恢复。怎么修（删约束、拆掉反馈依赖等）由用户决定。
3. 用户明确表示「知道了，先照导」之后再继续导出，并在交付说明里保留循环数和涉及对象；导出走 `fbx_export.py` 的自动禁用/恢复流程，不要因为已做禁用就跳过汇报。

## 材质与贴图：导出前先盘一遍

导出不只是把网格搬出去。UE 那边要手改材质，就必须知道两件事：**这些 mesh 上各有哪些材质**、
**每个材质的贴图原来在哪**。`fbx_analyze.py` 和 `fbx_export.py` 都会打印这张盘点表；
导出时再把图另存成 `textures/*.png`、把来源写进 manifest。

盘的是**要导出的那些 mesh**（`plan.json` 的 `units`），不是场景里全部物体：

| 看什么 | 在哪看 | 说明 |
|---|---|---|
| 每个部件有哪些材质 | `== 材质与贴图 ==` 表 | 一行一个材质；「着色」分 MMD toon / 标准 PBR / 其它 |
| 每张图在这份材质里干什么 | 同一张表的「各贴图的用途」列 | `base_color=衣服.png`、`toon=toon2.png`、`sphere=mc3.png`；标准材质显示接的输入口（Base Color / Normal / Roughness…） |
| 贴图的原始文件在哪 | `== 贴图来源 ==` 表 | 原始路径、尺寸、被哪些材质共用；标出「已打包进 .blend」「原始文件不在盘上」 |
| 文件到底带不带得走 | manifest 的 `material_textures` / `textures` | 见下面「输出」两节 |

**不能只扫顶层节点。** mmd_tools 的 toon 材质有的把贴图直接放在顶层（`mmd_base_tex` /
`mmd_toon_tex` 这类节点），也有塞进节点组里的；只扫 `material.node_tree.nodes` 会漏掉后者。
`fbx_common.material_texture_report` 是沿 GROUP 节点递归找的，每张图还记了 `group`（在哪个组里）。

**原始路径经常是假的。** MMD 转换来的模型几乎都是「图打包进 .blend、`filepath` 指向一个早就不存在
的 raw 目录」。这不是错，像素数据还在，`image.save()` 能另存出 png。所以清单里同时记：
`filepath`（.blend 里写的）、`resolved`（解析后的绝对路径）、`exists`（盘上还在不在）、`packed`。
看到「原始文件不在盘上」不要慌，只要 `textures/` 里导出了就行。

**这一步的结论要带到 UE 导入**：导入完成后，贴图要放进**网格资产所在的同一个 Content 目录**
（不是 `Textures` 子目录），且**不替作者接材质**——具体接法因模型而异（MMD toon、PBR 的多通道图、
单通道粗糙度…），自动接只会接错。作者拿到同目录的贴图后自己挑。做法见组装技能
`music-doll-assemble-in-unreal` 的第 0 步。

## 三类 mesh
`fbx_analyze.py` 先按结构判类，不靠名字：

| 类别 | 判据 | 怎么导 |
|---|---|---|
| **骨骼网格** | 带 `ARMATURE` 变形器、目标就是这套骨架 | 骨架 + 所有这类网格，一起导成**一个** fbx；先临时禁用人物全部约束，骨架切 `REST` 导出，导出后恢复约束 |
| **带形态键的部件** | 有 shape key（Basis 之外还有别的键） | 单导网格，另配**一根根骨**（骨头在原点、全权重）；形态键原样带走，进 UE 就是骨骼网格。**UE 侧还要显式打开 `import_morph_targets`，默认是关的** |
| **普通部件** | 其它 mesh（乐器零件、凳子、鼓台…） | 单导网格，位置按「真实父级」烘焙 |

除了这三类，**其它一律不导**：空物体、灯光、摄像机、控制器方块。控制器方块也是 mesh（8 顶点、
没材质、在 `*Controllers_*` 集合里、常挂 Track To），不排掉它们会跟着混进 fbx——这就是为什么分类要走证据：

```
排除（实测：米娅那份文件排掉 29 个）
  · 在控制器集合里（集合名含 controller）                       → F_L / H_L / HP_L / I_L / ext_* / Head_Control …
  · 又小又光 + 挂跟踪/复制约束                                  → ext_* / Middle_Hand / Look_At
保留
  · 有材质 / 顶点多 / 有形态键 / 有变形器 / 有顶点组            → body / drum_kit / stool / stick_L / stick_R
```

集合名和「小方块」两个证据互相印证；只有其中一个时按部件保留，并在输出的「提醒」里点名，让人来看。

## 真实父级怎么判（这一步是整个 skill 的核心）

规则按顺序试，第一条命中就停：

1. **直接挂在骨上**（`parent_type == 'BONE'`）→ 就是那根骨。
2. **沿父链往上走，遇到一个物体的世界矩阵和某根骨重合** → 那根骨就是真实父级。
   这就是计划里说的「绑定到中转空物体、空物体再 copy location/rotation 到骨头」的情形：
   空物体和骨头的世界矩阵几乎相等，一比对就出来。
   实测两条路都验过：鼓棒直接挂在控制器方块 `H_L_Mia` 上 → 认出骨 `左手首`（误差 0.009 mm）；
   把鼓棒改挂到一个「Copy Location + Copy Rotation 自 `左手首`」的空物体上 → 仍然认出 `左手首`（误差 0.0001 mm）。
   阈值：平移 ≤ 1 mm 且旋转 ≤ 0.5°。
3. 父链走到顶都没有重合，且停在一个单位矩阵的物体上 → **世界原点**（鼓台、凳子就是这一类）。
4. 都不是 → 记为 `unresolved`，闸门不过，让人来改。

**例外：真实父级是控件，而骨架里没有对应的骨（琴弓）。** 米娅-星彩的琴弓挂在 `Bow_Controller_Mia`
下面——这个控件本身就是「弓在哪」，它不和任何骨重合，按上面第 3/4 条会变成「世界原点」，进 UE 后弓
不会跟手。处理办法是在骨架上**加一根根骨** `bow`（无父级、`use_deform=True`），让它的
`matrix_local` 等于 `Bow_Controller_Mia.matrix_world`，再给琴弓加 `Copy Location` + `Copy Rotation`
（WORLD/WORLD）指向这个控件。这样 `bow` 就成了琴弓的真实父级，`B⁻¹T` 正好是单位矩阵，弓的顶点
是骨骼空间坐标；UE 里把弓的静态网格挂到 body 的 `bow` 骨、相对变换 0，运行时由 Control Rig 把
`Bow_Controller` 的全局变换写给 `bow` 骨。

这不是「给弓随便找根骨」：骨头的**静止位置就是控件当前的姿势**，所以烘焙前后顶点不变；运行时弓的位置
完全由 `Bow_Controller` 的动画决定，静止姿势在哪都无所谓。

比对的是**当前姿势下的世界矩阵**，所以这一步必须在「骨真的跟着控制器走」的状态下算——
脚本会先把骨架切成 `POSE` 再算（文件原来是什么姿势不影响结果）。

**顺带会量一件很重要的事：这个部件是不是真的刚性跟着这根骨。** 同一个关系矩阵在两个不同帧上各算一次，
两帧之差就是漂移量（实测米娅的鼓棒 0.000 mm / 0.000°；超过 2 mm 就报「漂移！」）。
一个部件如果只是"大概在手上"，进了 UE 会随动画越走越远，必须在 Blender 里先修。

**一个必须报警的情况**：父链上有带变换的物体（比如某个控制器），却没有和任何骨重合。
这时脚本按「世界原点」处理并在「提醒」里点名——因为那通常是绑定的骨头被删了/改名了。
实测 `夜兰_D.blend` 的 `stick_R_yelan` 就是这样，Blender 自己也报
`Failed to add relation "Bone Parent" … Could not find op_from: ComponentKey(OBH_R_yelan, BONE, '手首.R')`。
这种 fbx 导出去，鼓棒进 UE 不会跟手，等于废的——必须在 Blender 里先把父级修好。

## 烘焙：两种空间，一个矩阵

对每个部件算一个「烘焙矩阵」，把它设成副本的物体矩阵，再应用进顶点：

| 真实父级 | 烘焙矩阵 | 应用后顶点坐标的含义 |
|---|---|---|
| 世界原点 | 网格自己的世界矩阵 `T` | 世界坐标 |
| 某根骨 | `B⁻¹ · T`（`B` = 那根骨的世界矩阵，`T` = 网格世界矩阵） | **骨骼空间**：原点在骨头、朝向是骨头的朝向 |

**为什么骨骼空间这条要乘上骨头的逆**：鼓棒的位置是"控制器在哪它就在哪"，而控制器和手骨在每一帧都重合
（实测 0.009 mm）。所以 `B⁻¹·T` 正好把姿势约掉了，不管当前在第几帧、手摆在哪，算出来的都是
「鼓棒相对这根骨的位置」这个不变量。实测跨 5 帧（1 / 100 / 5000 / 12730 / 15600）这个矩阵只动了
0.0001 mm 级——它就是常数。

进 UE 之后，把 mesh 挂到那根骨、相对变换留 0，位置就和 Blender 里一模一样。这就是清单里
`"attach": "socket_zero_offset"` 的意思。

琴弓这类「骨是照着控制器现造的」部件，`B` 就是控制器的世界矩阵，所以 `B⁻¹T` 是**单位矩阵**：
manifest 里 `bake_deviation_mm` 应接近 0，导出的 fbx 物体变换也应是单位矩阵。如果验收报
「物体变换 = 骨头位置」或「逐顶点最大偏差几万 mm」，先查复制品是不是还带着源物体的
`Copy Location` / `Copy Rotation`——约束会在求值时把副本拉回控件的位置，物体矩阵和顶点就对不上。

## 手动做（GUI 里怎么走这一遍）

脚本做的是同一件事，想手点一遍或者核对脚本行为就照这个走。以「鼓棒挂在 `H_L_Mia` 上」为例：

1. 骨架切 `REST`（姿态模式 → 骨架属性 → 姿势位置 = Rest Position）；
2. 在姿态模式里选中 `H_L_Mia`，看它的世界坐标——它跟骨 `左手首` 是重合的（骨头的头就在那儿）；
3. 新建一个空物体，加 `Copy Location` + `Copy Rotation`，目标选骨架、子目标选骨 `左手首`
   → 空物体和这根骨对齐（也可以直接 copy 控制器 `H_L_Mia`，两者重合，结果一样）；
4. 选中鼓棒，`ctrl+p` → **Keep Transform Without Inverse**（父级换成这个空物体，此时位置不变）；
5. 把空物体上的两条约束禁用，再把空物体的位置 / 旋转 / 缩放归零——鼓棒会跟着跳一次，这是对的；
6. 选中鼓棒 `ctrl+a` → 应用 Location / Rotation / Scale。此时鼓棒的原点在骨头、顶点是骨骼坐标，
   物体变换是单位矩阵；
7. 导出这一个网格；
8. 还原：约束重新启用、鼓棒用 `ctrl+p` → Keep Transform Without Inverse 挂回原来的父级、删掉临时空物体。

**手点导出骨架另有一道**：导出骨骼网格那一个 fbx 之前，先把人物身上所有约束禁用（所有物体约束 + 所有姿势骨约束），再切 `REST` 导出，导出结束恢复它们原来的启用状态。原因、为什么禁用后要先 update 一次、脚本里的自动做法见上一节「导出骨架前：先禁用全部约束，再查依赖循环」。

三个坑：

- **第 5 步跳一次是正常的**，跳完就是骨骼空间；别在半路"觉得不对"把位置拉回去。
- **还原顺序反了会错位**：约束要先启用，再换父级，最后删空物体。手点容易漏，所以脚本用的是
  另一条路——复制一份网格 → 把烘焙矩阵设给副本 → 应用变换 → 导出 → 删副本。源物体一个字节都不动。
- **父级是世界原点的部件不需要空物体**：直接 `ctrl+a` 全部应用（位置 / 旋转 / 缩放）就是世界坐标。

## 跑脚本

先按自己的环境填两个变量（后面三个命令都用它们）：

```powershell
$blender = "<Blender 可执行文件，如 ...\Blender 5.0\blender.exe>"
$skill   = "<仓库目录>\skills\music-doll-export-to-fbx\scripts"
```

```powershell
# 1) 只看：分几类、每个部件的真实父级、闸门过不过、每个网格有哪些材质和贴图来源（只读，不改文件）
& $blender -b --factory-startup -P "$skill\fbx_analyze.py" -- "<模型.blend>" --out "<输出目录>"

# 2) 导出：一个部件一个 fbx + manifest.json + textures/（贴图从 .blend 里另存）
& $blender -b --factory-startup -P "$skill\fbx_export.py" -- "<模型.blend>" --out "<输出目录>"

# 3) 验收：把这批 fbx 导回空场景，逐顶点 / 逐骨和源文件比
& $blender -b --factory-startup -P "$skill\fbx_verify.py" -- "<模型.blend>" --out "<输出目录>"
```

`--out` 不写时默认落在 `<模型所在目录>\<模型名>_fbx\`。退出码：`0` 通过，`2` 闸门未过，`3` 验收未过。

`fbx_export.py` 导出时会自动临时禁用场景内所有物体约束和骨骼约束（记下原状态，导出结束或失败在 `finally` 里恢复），再在 `POSE` 下更新、切 `REST` 导出、恢复原来的 `pose_position`。源 `.blend` 不保存，所以文件里约束的启用状态不会变。若自己写脚本绕过它导出骨架，必须照上一节的顺序自己禁用和恢复。

> 命令是 PowerShell 写法（Windows）。在 bash / zsh 里把开头的 `&` 去掉、行尾反引号续行换成 `\`、
> 变量直接赋值即可；脚本只用 Blender 自带模块，跨平台。

参数（三个脚本通用）：

| 参数 | 作用 |
|---|---|
| `--out <dir>` | 输出目录（analyze 在这里落 `plan.json`，export 落 `manifest.json`，verify 落 `verify.json`） |
| `--prefix <名字>` | fbx 文件名前缀。默认从骨架名推：`米娅-星彩_arm_Mia` → `米娅-星彩`，于是 `米娅-星彩_stick_L.fbx` |
| `--frame <n>` | 在哪一帧上判关系。默认当前帧（关系是不变量，换帧不改结论，但换帧能暴露漂移） |
| `--armature <名字>` | 场景里有多套骨架时指定导哪一套 |
| `--include A,B` / `--exclude A,B` | 强制纳入 / 排除某些对象（分类判错时用） |
| `--tolerance-mm` / `--tolerance-deg` | 「祖先和骨重合」的判据，默认 1 mm / 0.5° |
| `--stability-mm` / `--stability-deg` | 「两帧漂移」的判据，默认 2 mm / 0.5° |
| `--no-stability` | 跳过两帧比对（文件很大、想要快一点时） |
| `--morph-with-armature` | 带形态键的部件**连人物骨架**一起导（旧写法；骨架不会给它蒙皮，UE 里仍是静态网格、形态键会丢） |
| `--no-morph-root-bone` | 关掉「给形态键部件配一根根骨」的默认行为（只在要一份纯静态网格时用） |
| `--unresolved fail\|world` | 父级判不出来时：失败（默认）还是硬按世界原点处理 |
| `--body-name <名字>` | 骨骼网格那个 fbx 的文件名，默认 `<前缀>_body` |
| `--dry-run` | 只演算不写文件 |

## 导出参数为什么是这几个值

| 参数 | 值 | 为什么 |
|---|---|---|
| `use_selection` | True | 一个部件一次导出，只导选中的东西 |
| `object_types` | `{ARMATURE, MESH}` | 就算误选，空物体 / 灯光 / 摄像机也不会进 fbx |
| `add_leaf_bones` | **False** | 不导出叶骨骼。开着会给每条链末端补一根 `<骨名>_end`（实测米娅 650 骨 → 799 根，多 149 根），UE 里多一层没用的层级 |
| `bake_anim` | **False** | 不导出动画。这个流程要的是 rest 状态的资产 |
| `apply_unit_scale` | True（Apply Unit） | 按场景单位写进 FBX：数字是厘米，元数据也是厘米，UE 读出来就是原尺寸 |
| `use_mesh_modifiers` | True | 普通修改器（细分、倒角…）在导出时应用；Armature 变形器由导出器自己处理，不会被烘死 |
| `embed_textures` | True | 贴图嵌进 fbx，不用另外拷图（实测鼓台 10 张图跟着进） |
| `mesh_smooth_type` | OFF | 不写平滑组，法线本身照常导出；UE 自己算法线 |
| `use_custom_props` / `use_tspace` | False | 不带自定义属性、不烘切线（UE 会重算） |
| 轴向 | 默认 `-Z forward / Y up` | Blender Z-up → FBX Y-up，UE 导入时再转 Z-up，标准组合 |

## 输出：manifest.json（这就是计划里要的「记录父级情况的文件」）

每个 fbx 一条，关键字段：

```json
{
  "file": "米娅-星彩_stick_L.fbx",
  "kind": "static",
  "parent": {"type": "bone", "bone": "左手首", "attach": "socket_zero_offset", "space": "bone_rest"},
  "meshes": [{
    "object": "stick_L_Mia",
    "parent_chain": ["stick_L_Mia", "H_L_Mia", "controller_root_Mia", "BB_Mia"],
    "resolution": {"type": "bone", "bone": "左手首", "matched_ancestor": "H_L_Mia",
                   "match_error_mm": 0.009, "match_rotation_deg": 0.0},
    "stability": {"frames": [12730, 14444], "translation_mm": 0.0, "rotation_deg": 0.0, "ok": true},
    "bake_matrix": [[...]],
    "bake_deviation_mm": 0.00006,
    "vertices": 77, "shape_keys": [], "materials": ["lambert1.001"],
    "material_textures": {
      "lambert1.001": {
        "shader": "principled",
        "images": ["lambert1_base.png"],
        "base_color": ["lambert1_base.png"],
        "exportable": true,
        "image_details": [{
          "image": "lambert1_base.png", "node": "Image Texture", "group": null,
          "role": "Base Color", "filepath": "//textures/lambert1_base.png",
          "resolved": "H:/.../textures/lambert1_base.png", "exists": true,
          "packed": false, "size": [1024, 1024], "colorspace": "sRGB"
        }]
      }
    }
  }],
  "bytes": 29468, "sha256": "…"
}
```

`material_textures` 是「这个 mesh 上有哪些材质、每个材质的贴图在哪」的权威记录：
`shader` 是 `mmd` / `principled` / `other`；`images` 是这个材质用到的图；`base_color` 是应该接
Base Color 的那几张（MMD 材质取 `mmd_base_tex`）；`exportable` 表示 FBX 能不能把贴图带进去
（只有标准 Principled 能）；`image_details` 每张图一条，含角色（`role`）、所在节点 / 节点组、
原始路径、是否打包、盘上还在不在、尺寸和色彩空间。顶层 `textures` 是「已经另存成 png 的图」，
`texture_failures` 是「想存但没存成」的图。

`parent.type` 只有三种，UE 那边的动作也就三种：

| `parent.type` | 意思 | 进 UE 怎么做 |
|---|---|---|
| `armature` | 人物本体，fbx 里带骨架 | 直接当 SkeletalMesh 导入，不要额外挂父级 |
| `bone` + `socket_zero_offset` | 顶点已经是骨骼空间坐标 | 挂到 `parent.bone`，**相对变换保持 0** |
| `world` + `place_at_origin` | 顶点已经是世界坐标 | 直接摆在原点 |

**例外：带形态键的部件**（`unit.root_bone` 字段存在时）虽然也摆原点，但它文件里多了一根根骨、整份网格全权重蒙在那根骨上。
UE 那边必须**按 SkeletalMesh 导入**（不能被它"看起来像仪器零件"误导去当静态网格导），否则形态键会丢。

还有 `armature` / `units` / `export_options` / `gates` / `warnings` / `assembly`（后者是给「拼装」那一步看的
现成说明：哪些 fbx 是本体、哪些挂哪根骨、哪些摆原点），以及 `performer` / `rig_file` / `textures`。

## 输出：rig.json（UE 复现约束的唯一依据）

同一个目录下还会写一份 `rig.json`。它记的不是网格，而是**这个演奏者身上有哪些约束、参数是多少**——
UE 的 Control Rig 要按它一条条复现，而不是拿别的乐手的图只换骨骼名。

| 段 | 内容 | UE 那边怎么用 |
|---|---|---|
| `ik_chains` | 每条 IK：末端骨、链上骨（根→末端）、几节、目标控件、极向量控件、极角 | 找对应 IK 节点，把链清单 / EndBone / ChainLength 改成这里的值 |
| `copy_rotations` | 31 条复制旋转：放哪根骨、抄谁、哪个轴、权重、哪个空间 | 分轴的那 20 条（`MD_Twist*`）在 UE 里各对应一个「复制旋转偏移」节点，权重照着填 |
| `bone_control_mapping` | 骨 ↔ 控件（由约束推出来，不是照抄别的乐手） | 直接写进 B/C mapping |
| `head_chain` | 上半身 IK + 头骨复制旋转 + Look_At | 头部朝向链 |
| `controls` | 每个控件的世界位置、父级、驱动哪根骨；没参与映射的单独列在 `notes` | 对照 / 排查「为什么这个控件不在映射表里」 |
| `performer` | 演奏者名、乐器、`.drummer` / `.beatbloom` 原路径 | 组装时按它找数据文件，不用再问人 |

映射为什么不能「按约束名硬套」：IK 的目标控件落在末端骨的**尾端**（`MD_IK_index.L` 的末端是 `左人指３`，
控件其实在它的尾端），而插件只能填骨名——尾端正好是下一根骨的头，所以映射要落到 `左人指３_tip`。
`controller_root` 这种只挂在原点、不受任何约束的控件**不进映射表**，不要为了凑满把它绑到 `全ての親` 上。

## 输出：textures/

用到多少张图就导出多少张 png，名字取 image datablock 的 basename（同名自动加 `_2`、`_3`，见坑 13）。
`manifest.json` 的 `textures` 段每张图记：`file`（`textures/xxx.png`）、`image`（Blender 里的名字）、
`materials`（哪些材质用）、`base_color_for`（哪些材质拿它当 Base Color）、`source`（原始文件路径）、
`packed`（是不是打包在 .blend 里）、`size`、`colorspace`。另存失败的不静默丢，进 `texture_failures`。

MMD 的 toon 材质走 `mmd_shader` 节点组，FBX 带不走；但图本身会被这套流程另存出来。UE 侧把
`textures/` 里的 png 导入到**网格资产同一个 Content 目录**，作者打开材质直接挑——不要指望 FBX
自带的材质，也不要在导入脚本里猜着接。

## 验收：把 fbx 导回来比

`fbx_verify.py` 会开一遍源文件把「每个部件在导出空间里该是什么坐标」算出来，再逐个 fbx 导回空场景比。
米娅这份文件的结果（92 项全过）：

| 检查 | 实测 |
|---|---|
| 骨名集合 | 650 根，一个不多一个不少（多出来的就是叶骨骼） |
| 骨骼 rest 矩阵 | 最大偏差 0.0057 mm（`左肩C`，float32 精度级别） |
| 骨骼网格逐顶点坐标 | 48550 点，最大偏差 0.0274 mm |
| 形态键 | 31 个名单一致；每个形态键的顶点坐标都单独比过，最大 0.126 mm |
| 蒙皮权重 | 48550 个顶点逐个比 (骨名, 权重)，组不匹配 0、最大权重差 0.00000 |
| 材质 / 贴图 | 32 个材质一致；标准材质的贴图都在（toon 材质的带不走，见坑 5） |
| 部件坐标 | 鼓棒 77 点最大 0.0277 mm；凳子 1266 点 0.0141 mm |
| 杂物 | 没有空物体 / 灯光 / 摄像机；`actions=0` |

0.03 mm 这个量级不是错，是 FBX 里顶点存 float32 的量化误差（坐标 100 左右，相对精度 1e-7）。
判据是 0.1 mm，正常都过。

## 踩过的坑（都实测过）

1. **叶骨骼**：`add_leaf_bones` 默认是 True，忘了关，每根链末端都会多一根 `_end` 骨
   （实测米娅 650 骨 → 799 根）。用骨名集合一验就现形。
2. **动画**：`bake_anim` 默认也是 True。忘了关，fbx 里会多出一堆 action，UE 导入时还要你选。
3. **姿势与约束**：导骨骼网格前先把人物身上所有约束临时禁用，再切 `REST`。不切 `REST`，视口里是当前帧的演奏姿势，导出的是 rest 之外的当前姿势；但只切 `REST` 不够——约束有依赖循环时，原始骨架的姿势缓存可能不刷新，旧姿态会被写进 FBX 的骨骼节点。顺序必须是：全部 mute → 在 `POSE` 下更新视图层 → 切 `REST` 并 update → 导出 → 恢复约束和原 `pose_position`。`fbx_export.py` 会自动做；手写导出漏掉这一步，UE 会把若干根骨的参考姿势写错（婕德实测 2 根 MCH 骨 + 子孙共 8 根）。
4. **形态键 + 修改器**：Blender 不能对带形态键的网格应用修改器。这种部件如果还挂着细分之类，
   导出时那个修改器会被跳过（`use_mesh_modifiers` 也救不了）。`fbx_analyze.py` 会在 `warning` 里点名。
5. **mmd_tools 的 toon 材质带不走贴图**：MMD 原装材质用的是 `mmd_shader` / `mmd_base_tex` 这类自建节点组，
   Blender 的 FBX 导出器找不到它们。实测米娅的 32 个身体材质、夜兰的 22 个全部如此，导出来的材质是纯色；
   而鼓台的 5 个材质是标准 `Principled BSDF + Image Texture`，10 张图正常带出。
   **这不是导出的 bug**，要带贴图得先把材质换成标准节点结构（或者进 UE 重做）。验收里对这类材质只报告、不判 FAIL。
6. **别用 `obj.bound_box` 判断位置**：它算的是**变形后**的包围盒。骨骼在姿势下，身体网格的 `bound_box` 是当前帧的
   样子（米娅在 12730 帧是 x[-24.8, 54.7]，而 rest 几何是 x[-60.3, 60.3]），拿它当基准会得出"导出错了"的错误结论。
   要比就比 `mesh.vertices` 的原始坐标。
7. **控制器方块会被当成部件**：它们是真 mesh。分类要靠「在控制器集合里 / 又小又光 / 挂约束」这几个证据，
   别只按名字（有的文件里方块叫 `H_L`，有的叫 `HP_L`，还有的叫 `Tar_Camera`）。
8. **父级断了的部件会静默变成静止物**：见前面 `夜兰_D.blend` 的 `stick_R_yelan`。一定看「提醒」那一节。
9. **一个 fbx 里不要混两类东西**：本体（带骨架）和乐器分开导。混在一起，UE 会把整个文件当一个骨骼网格处理。
10. **只有形态键、没有蒙皮的 fbx，进 UE 会被当静态网格**：形态键静默丢失（UE 5.8 实测）。
    判断文件里有没有蒙皮看两处：`modifiers` 里有没有 Armature 变形器、网格有没有顶点组。
    这个 skill 现在默认就给形态键部件配一根全权重的根骨，就是为了绕开这一点。
11. **复制品要清掉约束和动画**：`obj.copy()` 会把源物体的 `Copy Location/Rotation` 一起复制走。
    副本虽然把自己的 `matrix_world` 设成了烘焙矩阵，但求值时约束又把位置顶回控件——导出的 fbx
    物体变换是控件位置、顶点还是骨骼空间，两边一组就出现「几万 mm」的假 FAIL。烘焙副本建好后
    先 `constraints.clear()` + `animation_data_clear()`，再用烘焙矩阵。
12. **UE 的 `import_morph_targets` 默认是关的**：形态键在 fbx 里、Blender 回读也有，UE 导进来
    仍是 `morph_targets = 0`。要用 `FbxImportUI` 的
    `skeletal_mesh_import_data.import_morph_targets = True`（不是 `FbxImportUI` 本身的属性，
    它没有这个字段），否则只有数 `morph_targets` 才能发现。
13. **贴图同名不同内容**：同一套模型里 `Image_0.001/.002/.003` 的 basename 都是 `Image_0`，
    导入时按 `name` 命名资产会互相覆盖，最后三张贴图只剩一张。资产名要用**文件名**（导出器给的
    `Image_0.png` / `Image_0_2.png` / `Image_0_3.png` 本身是唯一的），材质再按 manifest 的
    `base_color` 逐条接。
14. **重试 `import_nodes_from_text` 会撞事件名**：目标 rig 上已经有一张图时，再导一遍同一份文本会报
    `An event named Forwards Solve already exists`；`remove_node` 清不干净事件。要重来就**删掉 rig
    资产、从网格重建**，不要在旧图上清节点——半途失败还会留下半张图（实测节点数从 132 涨到 267）。

## 与计划文档的差异（三条，都有实测依据）

1. **带形态键的部件，配一根根骨再导出（默认）。** 这一条是踩出来的：UE 5.8 的 FBX 导入器按「有没有蒙皮」
   决定导成骨骼网格还是静态网格。文件里只有形态键、没有蒙皮，UE 就把整个网格当静态网格导，**形态键一个都不留**
   （鼓的敲击形变全丢，而且不报错）。把部件以全权重蒙到一根位于原点的骨上，文件就成了真正的骨骼网格，
   形态键跟着进 UE，骨架也只有那一根，和作者手工导的 `辛焱_DrumKit.fbx`（1 骨 + 11 形态键）一致。
   顶点坐标不用动（骨头在原点、无旋转，蒙皮是刚性的），验收里逐顶点比对仍然是 0.03 mm 量级。
   要一份纯静态网格时加 `--no-morph-root-bone`。
2. **用副本烘焙，不改源文件再还原。** 计划里是「加临时空物体 → 改父级 → 应用 → 导完还原」，
   这对手点是对的，但手点的还原顺序很容易错（约束、父级、删空物体三步）。脚本复制一份网格干这件事，
   导完就删，源物体一个字节都不动。数学完全一样（副本的物体矩阵设成烘焙矩阵再应用）。
3. **分类和父级判定走结构证据，不走命名约定。** 米娅的骨叫 `左手首`，夜兰的骨叫 `手首.L`，
   控制器有的叫 `H_L_Mia` 有的叫 `H_L_yelan`——靠名字写死规则换个模型就废。现在的判据是
   「世界矩阵和哪根骨重合」+「在不在控制器集合里」，两套文件都能直接跑（米娅 5 个 fbx 全过，夜兰 7 个部件判定合理）。
4. **控件→mesh 的部件要补一根骨。** 琴弓不是「挂在骨上」，而是「控制器在哪它就在哪」，骨架里没有
   对应骨。这个 skill 不替人改源文件，而是在工作副本里加一根根骨 `bow`（姿势等于控件当前矩阵），
   把弓约束到控件上再导出。进 UE 后弓和鼓槌走同一条路：静态网格挂骨、相对变换 0；区别只是
   `bow` 骨由 Control Rig 每帧写入，而不是由人物动画驱动。

## 文件清单

```
skills/music-doll-export-to-fbx/
  SKILL.md
  scripts/
    fbx_common.py   闸门 / 分类 / 父级判定 / 父级绑定判据 / 材质贴图盘点 / 烘焙 / 导出约束临时禁用与恢复 / 写清单（三份脚本共用）
    fbx_rigspec.py  只读：约束 → rig.json（IK 链 / 复制旋转 / 骨↔控件映射 / 数据文件路径）
    fbx_analyze.py  只读体检：分类表 + 父级证据 + 材质与贴图表 + plan.json
    fbx_export.py   执行：临时禁用人物全部约束再切 REST → 烘焙 + 逐部件导出 → 恢复约束 + 贴图另存 + manifest.json + rig.json + textures/
    fbx_verify.py   验收：导回空场景逐项比 + verify.json
    parent_binding_check.py  只读：单独查父级绑定（单文件或整个目录），与导出闸门同一判据
    check_rest_with_constraints_muted.py  只读：单独验证“先禁用全部约束再切 REST”后原始骨架是否真的回到 rest
```

实测基准（一次真实导出：MMD 转换的架子鼓演奏者，650 骨 / 48550 顶点）：

| fbx | 大小 | 顶点 | 进 UE |
|---|---|---|---|
| `米娅-星彩_body.fbx` | 4.03 MB | 48550 + 650 骨 + 31 形态键 | 本体 SkeletalMesh |
| `米娅-星彩_drum_kit.fbx` | 2.80 MB | 35045 + 12 形态键 + 1 根根骨 | 摆原点，按 SkeletalMesh 导入 |
| `米娅-星彩_stick_L.fbx` | 29 KB | 77 | 挂骨 `左手首`，相对变换 0 |
| `米娅-星彩_stick_R.fbx` | 29 KB | 77 | 挂骨 `右手首`，相对变换 0 |
| `米娅-星彩_stool.fbx` | 132 KB | 1266 | 摆原点 |
