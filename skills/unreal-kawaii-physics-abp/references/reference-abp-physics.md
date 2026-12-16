# 现有 Kawaii ABP 的参考数据（2026-12-15 盘点）

用 `scripts/ue_inspect_kawaii_abps.py` 扫 `/Game/MyCharacters` 得到。盘点时有 **25 个带 KawaiiPhysics 的参考 ABP、共 523 个 Kawaii 节点**（之后新建的 `ABP_大肥鱼` 另有 6 个节点）。**2026-12-15 按用户决定，这 25 个全部原地转成了后处理型**：添加 `InputPose`（InPose）接进 `LocalToComponent.LocalPose`，原 `Slot("DefaultSlot")` 节点断开保留；Kawaii 节点和参数没动，所以下面 523 个节点的统计仍然有效。

- 现在 26 个 Kawaii ABP 都是 InputPose 后处理图：`InputPose(InPose) -> LocalToComponent -> KawaiiPhysics x N -> ComponentToLocal -> Output Pose`。25 个旧图里残留的 Slot 节点不接线、不影响编译；判断挂法看 `LocalToComponent.LocalPose` 的输入源。
- 25 个 mesh 的 `post_process_anim_blueprint` 已设好；16 张引用关卡的组件旧 `AnimClass` 已清空（共 97 个组件）。
- 普遍 `DummyBoneLength=0`、`SimulationSpace=ComponentSpace`、`Gravity=(0,0,0)`、`EnableWind=False`，没有 spherical/capsule/box limit 或 bone constraint。多数 `BoneForwardAxis` 是 `X_POSITIVE`，优菈、灵梦有部分链用 `Y_POSITIVE`。
- 一个节点通常只管一条链的根（一个 RootBone）；也可以把多条同材质的链根放进 `AdditionalRootBones` 合并成一个节点，参数共用。

## 最常用的几组参数

统计单位是 KawaiiPhysics 节点数（共 523 个）：

| 节点数 | Damping | Stiffness | Radius | WorldDampingLocation / Rotation | LimitAngle |
|---:|---:|---:|---:|---:|---:|
| 158 | 0.1 | 0.05 | 3 | 0.8 / 0.8 | 0 |
| 82 | 0.1 | 0.2 | 3 | 0.8 / 0.8 | 0 |
| 58 | 0.1 | 0.3 | 3 | 0.8 / 0.8 | 0 |
| 37 | 0.2 | 0.2 | 3 | 0.8 / 0.8 | 0 |
| 34 | 0.5 | 0.2 | 3 | 0.8 / 0.8 | 0 |
| 30 | 0.2 | 0.1 | 3 | 0.8 / 0.8 | 0 |
| 14 | 0.3 | 0.2 | 3 | 0.8 / 0.8 | 0 |
| 13 | 0.6 | 0.5 | 3 | 0.8 / 0.8 | 0 |

还有少量其他取值，仅作“项目里出现过”的参考：

- 迪卢克：裙摆 `下襬_*`、飘带 `帶1_*` 是 `d=0.1, s=0.3`；荧：`裙子_*` / `发_*` 也是 `d=0.1, s=0.3`。
- 达达利亚：`衣_*` `d=0.1, s=0.5`；`巾_*` `d=0.1, s=0.1`。
- 胡桃：多数发束 `d=0.2, s=0.2`。
- 芙宁娜：`F_0_1_L/R` `d=0.2, s=0.2`。
- 夜兰：`CF_*`、`后F_*` 等 `d=0.15, s=0.4`。
- 阿蕾奇诺：`QB_*`、`Q_*` `d=0.2, s=0.2`。
- 神里绫华：`Q_*` `d=0.6, s=0.5`；瓦列里：`qb_*` `d=0.5, s=0.2`。
- 凯亚：`pf_*` `d=0.2, s=0.1`；茜特拉莉：`Q_*` `d=0.2, s=0.1`，且这些节点用 `Radius=5`（其他绝大多数是 3）。

**规律**：头发、丝带、轻薄挂饰多用 `d=0.1~0.2, s=0.05~0.2`；裙摆等较重的布多用 `d=0.1, s=0.3`；更挺的衣物/配件会到 `s=0.5`。这只是一份起点，最终以用户看实际播放的效果为准。

## 大肥鱼这次用的值（`ABP_大肥鱼`，后处理蓝图，6 个节点）

所有节点：`WorldDampingLocation=0.8, WorldDampingRotation=0.8, Radius=3, LimitAngle=0, DummyBoneLength=0, SimulationSpace=ComponentSpace, BoneForwardAxis=X_POSITIVE`。

| 节点 | 覆盖 | 链根数 | Damping | Stiffness |
|---|---|---:|---:|---:|
| 0 | backHair 背发 | 25 | 0.1 | 0.05 |
| 1 | sideHair + frontHair + ahoge 侧发/前发/呆毛 | 17 | 0.1 | 0.05 |
| 2 | Skirt 裙摆 | 16 | 0.1 | 0.3 |
| 3 | apron 围裙 | 8 | 0.1 | 0.2 |
| 4 | neck_ribbon + tail_ribbon 颈/尾丝带 | 8 | 0.1 | 0.05 |
| 5 | tail 尾巴 | 1 | 0.1 | 0.05 |

合计 **75 个链根**（根骨 + AdditionalRootBones）。没有选 `ear_L_001` / `ear_R_001`（耳朵不算头发衣物；以后要让它也动，可以加第 7 个 group，或者并进一个现有 group）。链根取自 Blender rig 的层级：根是每个部件里最靠上的那根骨，把它的整条子骨链都纳入模拟；**不是**链尾的末梢骨。

## 挂法：2026-12-15 起全项目统一后处理

- `KR_Dafeiyu_Seq` 里 `大肥鱼_Body` 的轨道只有 `MovieSceneControlRigParameterTrack`，没有 `MovieSceneSkeletalAnimationTrack`，组件 `anim_class=None`，mesh 后处理 = `ABP_大肥鱼_C`。PIE 实测：`get_anim_instance()` 是 `ControlRigLayerInstance`，打开后处理时发束相对根骨最多转 5°～20°，把后处理关掉对照是 0.000°（头仍在被 Control Rig 带着转）。所以只靠 ControlRig 是真的能驱动后处理 Kawaii 的。
- 有 Sequencer animation 轨道的舞台一样吃后处理：主方位（UAnimSequencerInstance / ControlRigLayerInstance）先算动画与 Control Rig，后处理 ABP 在之后拿最终姿势。顺序是 animation → Control Rig → ABP。
- 以前这里写过“有 animation 才能用 Slot 主 ABP / 只有 Control Rig 必须后处理”的选型说法，已被用户否定并废止。现在只做后处理，组件 `AnimClass` 留空。
- 25 个旧 Slot ABP 改后处理后，如果仍被当 `AnimClass` 使用，引擎会因 PostProcess 类 == AnimClass 而把后处理实例置空（没效果）。因此 16 张引用关卡（BigCollection、Band、ClassicMusic、Jeht、KR_HarpSolo、KR_Nocturne_Stage、KR_PianoSolo、KR_RockBand(+EnvBackup)、KR_StringQuartet(+EnvBackup)、KR_TestStage_Furina、KR_ZhengSolo(+EnvBackup)、RocknRoll、drummer）的 97 个组件 AnimClass 已全部清空并保存。
