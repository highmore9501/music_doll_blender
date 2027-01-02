# Mavuika 吉他：bend 形态键不生效，Skeleton 缺 114 条曲线元数据

2027-01-01 在渲染机（192.168.31.99）的 KeyRipple 工程上排查并修复。
本文件记录当时读到的数字和验证范围，供以后遇到「网格有形态键、rig 有曲线、序列有键，
但播放时不动」时对照。

## 资产

| 作用 | `/Game/...` 路径 |
| --- | --- |
| 网格 | `/Game/MusicInstructment/hippo_guitar/Mavuika_guitar` |
| Skeleton | `/Game/MusicInstructment/hippo_guitar/Mavuika_guitar_Skeleton` |
| Control Rig | `/Game/MusicInstructment/hippo_guitar/CR_hippoGuitar_Asset` |
| 序列 | `/Game/KR_MachineGun_Mavuika_Seq`（磁盘路径 `D:/KeyRipple/Content/KR_MachineGun_Mavuika_Seq.uasset`） |

- 网格文件时间：2026-12-22 13:56:25；本机工程里修复前的 Skeleton 文件时间：2026-06-16 15:52:55。
- 文件时间只与「网格后来加了 bend 形态键，Skeleton 没跟着更新」这一解释相容，
  不能单独证明因果关系；根因结论来自下面的数据读数。

## 症状

- 吉他手的 bend（推拉弦）不生效；up / down 正常。
- 在 Skeletal Mesh 预览里手动拉 Morph Target 权重是能变形的，所以不是形态键几何没生成。

## 排查读数（修复前）

### Mesh

- 共有 **368 个 Morph Target**，其中名字以 `bend` 结尾的是 **114 个**。
- 网格自身的 `AnimCurveMetaData_0` 对象存在，但里面**是空的**（Asset Registry 的 `CurveNameList` 为 0 个名字）。
  这验证了「对象存在 ≠ 有元数据」。

### Skeleton

- `get_num_curve_meta_data()` = **254**；名字数也是 254。
- 254 条的 Morph Target 标记**全部已经是 true**，但其中 `bend` 曲线是 **0 条**。
  也就是说 114 个 bend 名字根本没有元数据条目，谈不上标记。

### Control Rig

- 运行时 Control Rig 资产：**368 条曲线 / 369 个 control**，其中 bend 曲线 114 条。
- 节点执行顺序：`BeginExecution → FloatChannelsToCurves → _1 → _2`。
- 三个 `ItemArray` 常量：126 条 up、126 条 down、114 条 bend。
- `MaximumArraySize = 2048`，没有 RigVM 报错。数量上也没有越界，排除了「数组上限」这一类怀疑。

### 序列

- bend 通道 114 条，其中 **21 条带关键帧**，共 **999 个 key**；键范围 0–42313（60 fps）。
- 关键帧存在，因此不是「序列里没做 bend」。
- 无头 `-nullrhi` 编辑器中读 Control Rig 曲线值一直是 0，连原先正常工作的曲线也是 0。
  所以这次没有把无头读数当成播放结果；最终推弦画面留给作者在正常编辑器播放确认。

## 根因

Skeleton 曲线元数据里缺了 114 个 bend 名字。引擎按 `bMorphtarget` 判断哪些曲线值应流入 Morph Target 权重，
这些曲线没被标成 Morph Target，就不会进入 Morph Target 权重通道。

这与「Control Rig 图没接」或「序列没键」不同：两侧原有的 up / down 数据都在，Control Rig 和序列也覆盖
bend；断点在 Skeleton 这一层。

## 修复

通过 UE 原生 Python 接口修 Skeleton，没有编辑 `.uasset` 二进制：

1. 对 114 个缺失名字逐一调用 `skeleton.add_curve_meta_data(name, False)`；
2. 对需要修复的名字调用 `skeleton.set_curve_meta_data_morph_target(name, True)`；
3. 回读检查后保存 Skeleton。

这是 FBX / Interchange 导入器给 Morph Target 曲线写标记的同一条原生路径。
`saved = true`，保存时间 **2027-01-01 05:09:23**。

| 项目 | 修复前 | 修复后 |
| --- | ---: | ---: |
| 曲线元数据条目 | 254 | 368 |
| 其中 bend | 0 | 114 |
| Morph Target 标记为 true | 254 | 368 |
| Skeleton 文件大小 | 70,307 字节 | 98,503 字节 |

Skeleton 文件 SHA256：

- 修复前：`08CE60D378C665698671DE2BE459809E1069367446B79104828560DF6FA92620`
- 修复后：`E158D8E8EF34C8C450985261592B7239FF80918E581BDE8E2D055CC98BD3F6FE`

这次修复没有动的资产，保存后的 SHA256：

- `Mavuika_guitar.uasset`：`E64BF6DD8CBCA2FA14C721F8BF56730FD30C3EE3DBA860170D36AC744A483FB7`
- `CR_hippoGuitar_Asset.uasset`：`57217D0D17799A2A1D4F798A51861D0207D415DC22FF9ACD30263B67DC0A0CBE`
- `KR_MachineGun_Mavuika_Seq.uasset`：`F0A2B396E3EDB8419E598F2A467E0C8230B5DFD39BDE66427B6DB63435BE0AF7`

备份位于渲染机 `D:\KeyRipple\_backup_20270101_skeleton_curve_meta\`，其中包括：
修复前的 Skeleton、网格、Control Rig 和序列。本机工程里的 Skeleton 也已同步为修复后版本，
SHA256 同样是 `E158D8...`。

## 落盘后重新加载验证

关掉执行修复的无头编辑器，另起一个全新无头编辑器，从磁盘重新加载后读到：

- Skeleton 曲线元数据 **368 条**，其中 **bend 114 条**；
- 368 条 Morph Target 标记全部为 true，false 0 条；
- Skeleton 的 368 个曲线名与网格 368 个 Morph Target 名完全一致，缺失 0、多余 0；
- 缺失的 bend 元数据 0 条，bend 的 false 标记 0 条；
- Skeleton 的 Asset Registry `CurveNameList`：**368 个名字，其中 bend 114 个**；
- Control Rig：**368 条 curve / 114 条 bend**，Control Rig 的 bend 全部能在元数据里找到。

修复后的 Skeleton 经本技能脚本（只读 `mode=check`）在渲染机当前编辑器里再核对一次，返回：
`ok=true`、`fully_ready=true`、`mesh.morph_target_count=368`、`skeleton.needs_fix_count=0`、
`errors=[]`、`warnings=[]`；报告写到 `D:/KeyRipple/Saved/MorphCurveSync/Mavuika_guitar.json`。

**未完成的部分**：没有做推弦画面的视觉验收。作者需在正常编辑器里打开序列，在带 bend 键的镜头
（例如 `s2fret14bend` 这类位置）播放确认。

## 和本技能脚本的关系

- 这次修复先由一次性脚本执行；脚本核心就是本技能 `scripts/morph_curve_sync.py` 的同一组原生 API 调用，
  且已在真实 UE 5.8 上验证过 `add_curve_meta_data`、`set_curve_meta_data_morph_target` 和保存成功。
- 之后把逻辑整理成技能脚本，用模拟 Unreal 对象跑了 35 项检查/修复用例（检查、修复、幂等、false 标记、
  期望名单缺失、空 Morph、rig 缺曲线、配置错误、保存失败、Skeleton 不匹配、报告写入），全部通过。
- 用本技能脚本在真实 UE 里跑的是**修复后的只读检查**；由于此时资产已经健康，`mode=fix` 的真实写入路径
  在这个脚本版本里没有再跑一遍（它会发现无需修复、不保存）。真实写入能力由上述一次性脚本的实际执行和
  单元测试共同支持，不能描述成「技能脚本真实执行过修复并完成视觉验收」。

## 这次最值得记住的几条

- 网格有 114 个 bend、rig 有 114 条 bend 曲线、序列有 114 条 bend 通道和键，仍可能因 Skeleton 的
  `bMorphtarget` 元数据缺失而全不生效。
- Skeleton 原本 254 条全是 true，说明不是「已有标记写错了」，而是「新名字没有条目」。
  新增条目和把条目标成 Morph Target 是两个不同的操作，要按顺序调。
- 不要拿 Skeletal Mesh 预览里的变形当链路验收；预览是直接写权重的。
- 无头 `-nullrhi` 的曲线读值不是可靠的播放验收。
- 修完记得冷启动从磁盘再查一次，并核对只有 Skeleton 的哈希该变。
