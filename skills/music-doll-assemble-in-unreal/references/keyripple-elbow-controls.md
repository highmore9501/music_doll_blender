# KeyRipple（钢琴）新版肘部控件链与演奏者组装

本文适用于当前版本的 KeyRipple（钢琴）演奏者。新版控件链把肘部位置纳入录制和动画，`.avatar`
数据升到 `control_schema_version=2`。组装新钢琴演奏者、给已有演奏者补这五个控件、或改 Unreal
Control Rig 之前，先读这份文档；常规的网格导入、演员、序列、生成动画仍按
[keyripple.md](keyripple.md) 做。

## 1. 新版链条长什么样

Blender 侧的新控件对象名带演奏者后缀，例如 `pelvis_Dafeiyu`、`left_elbow_Dafeiyu`、
`right_elbow_Dafeiyu`、`ext_left_elbow_Dafeiyu`、`ext_right_elbow_Dafeiyu`。
Unreal 插件侧的控件名固定用通用名（`pelvis`、`left_elbow`、`right_elbow`、`ext_left_elbow`、
`ext_right_elbow`），不带后缀。下表用通用短名：Blender 侧实际加 `_<后缀>`，Unreal 侧照写。

| 控件 | 父级 | 作用 / 接线 |
| --- | --- | --- |
| `pelvis` | `controller_root` | 世界空间 Copy Location + Copy Rotation，目标为当前角色的上半身骨；不参与六状态录制 |
| `left_elbow` / `right_elbow` | `pelvis` | 初始局部位置放在对应肘骨的 bone head，局部旋转为单位四元数；**不进任何约束**，这是手肘位置的录制源 |
| `ext_left_elbow` / `ext_right_elbow` | `pelvis` | 位置由 driver 取同侧 elbow 的局部位置；再加 0.5 的 Copy Location（世界目标为同手中指控件 `2_L` / `7_R`，`use_offset=False`）和 `TRACK_X` 的 Damped Track 指向同一中指；不录制 |
| `HP_L` / `HP_R` | 对应 `ext_elbow` | 迁移时保持世界位置；保留原隐藏 driver。退出六状态和 `.animation`，只留在 `.avatar` 的 `hand_pivots` 当前快照 |

要点：

- `controller_root` 是不随动画移动/旋转的根，**不要归零或整体移动它**。Furina 的 Blender 根有固定平移
  `(0.454211860895, -0.380659043789, 0.556053876877)`；Unreal Rinmu 的根有固定位置和约 80° X 旋转。
  这些非单位根要原样保留。
- 角色的键盘、H、手指样本和肘部 `location_in_controller_root` 必须在同一个 `controller_root` 局部空间。
  Blender 用 `controller_root.matrix_world.inverted() @ elbow.matrix_world.translation`，UE 用
  `inverse(root.global) * elbow.global` 求根内位置；根内坐标不等于世界坐标。
- 肘部本地位置进六状态；world 位置、根内位置和局部位置不要混用。加载状态只恢复 elbow 的局部
  位置和旋转，不写根内字段。

## 2. 先找对角色和骨

目录里的 `.blend` 不止一个 armature。只看 `Performers` 集合里
`md_instrument == "key_ripple"` 的登记角色，主骨架取它的 `md_skeleton`。不要拿
`bpy.data.objects` 里的第一个 armature，也不要用 `MCH_*`、`ひじ回転` 之类的辅助骨当肘骨。

当前六个 Blender 角色的已核对结果：

| 文件 | 后缀 | 上半身骨 | 肘骨（左 / 右） |
| --- | --- | --- | --- |
| `博丽灵梦_keyboard.blend` | Rinmu | `上半身` | `ひじ.L` / `ひじ.R` |
| `大肥鱼_钢琴.blend` | Dafeiyu | `上半身` | `左ひじ` / `右ひじ` |
| `东风谷早苗.blend` | Sanae | `上半身` | `ひじ.L` / `ひじ.R` |
| `芙宁娜_keyboard.blend` | Furina | `上半身` | `ひじ.L` / `ひじ.R` |
| `米娅-星彩_钢琴.blend` | Mia | `上半身` | `左ひじ` / `右ひじ` |
| `Kinich_keyboard.blend` | Kinich | `上半身` | `ひじ.L` / `ひじ.R` |

Unreal 里的骨名和 Blender 不一样，也没有内置对照表：**agent 应该自行判断人物肘关节骨骼，并将
elbow 控件移动到对应位置**。装配时直接读当前 Runtime Asset 的骨架层级（结合手臂 IK 链、父级和
蒙皮权重）认出上半身骨和左右肘骨；插件只按默认控件流程创建 `pelvis`、`left_elbow`、`right_elbow`、
`ext_left_elbow`、`ext_right_elbow`，不认角色、不查骨名，也不负责初始摆放。agent 建好控件后，
把左右 elbow 控件挪到判断出的肘骨位置，`pelvis` 的跟随目标和 rig 图里引用的上半身骨都用同一次识别结果。

不要只按名字猜骨。新角色要先读主骨架的父级、手臂 IK 链和权重来确认上半身/肘骨。
一个已经踩过的例子：桑多涅没有 `上半身`，上半身控制骨是 `c_spine_01_x`，不是蒙皮的
`spine_01_x`；`forearm_l/r` 才是肘骨。确认后由初始化 agent 使用这些骨名，**不要把三个骨名
做成面板属性、`key_ripple_config` 或 UE `UPROPERTY`**。

芙宁娜文件里还有无骨架的 `lights` 子项，跳过；博丽灵梦文件里有其他未登记 armature，不能
认错主骨架。`大肥鱼_钢琴_头发摆动_烘焙_EEVEE.blend`、`米娅-星彩_钢琴_米单位原版.blend` 是
派生/工具文件，不是登记角色，不要顺手改。

## 3. Blender 初始化

- 三个骨名只在初始化时由 agent 识别，并作为 `KeyRipple(...)` 的一次性构造参数
  `upper_body_bone_name` / `left_elbow_bone_name` / `right_elbow_bone_name` 传入。它们不写进
  `key_ripple_config`，也不出现在 `KeyRippleProperties` 面板或 `common/i18n.py`。
- 初始化时传齐原配置的测量值后构造 `KeyRipple`，调用 `setup_all_objects()`；需要把已有肘控件重新
  摆到肘骨位置时用 `add_elbow_controls(reset_elbows_to_bones=True)`。新角色的 elbow 应落在对应
  elbow 骨的 head；`ext_elbow` 会自动接驱动和约束。
- 用户点面板的 `Setup All Objects` 时不会带骨名：它只保证五个控件和约束存在。已有 pelvis 约束上
  有有效上半身骨就沿用；已有肘控件保持原局部位置；找不到中指或目标骨时先留空目标约束，不报错
  阻断。**不要为了这个场景重新加回三个输入框**。新角色应由 agent 一次把初始位置摆对。
- 新控件都必须放进本演奏者的控制器集合，名称带后缀。对照迁移前/同角色旧版，控件数应多出 5 个
  （`pelvis`、左右 elbow、左右 ext_elbow）；不同角色总控件数本来就不完全相同，不要写死旧文档
  里的“50 个”。

## 4. 六状态与 `.avatar`（schema v2）

`key_ripple_state_data` 每条现在是 15 项：左右手指 5×2 + `H_L` / `H_R` + 左右 elbow +
`Head_Control`。**HP 不在状态里**，pelvis / ext_elbow 也不录。

- 肘部状态保存 `location`、`rotation_quaternion`、`rotation_mode` 和
  `location_in_controller_root`；加载只恢复局部位置/旋转。
- `.avatar` 必带 `control_schema_version: 2`。
- `hand_recorders` 仍按六状态保存 `{low|middle|high}_{white|black}_H_{L|R}`，不能有 `*_HP_*`。
- `elbow_recorders.left_elbow_recorders` / `right_elbow_recorders` 包含六个键
  `{low|middle|high}_{white|black}_{left_elbow|right_elbow}`，每项有 `location`、
  `rotation_quaternion`（`[w,x,y,z]`）、`rotation_mode`、`location_in_controller_root`。
- `hand_pivots` 只保存 `HP_L` / `HP_R` 的当前快照：`location` 和 `location_in_controller_root`。
- Rust 侧动画通道名是通用 `left_elbow` / `right_elbow`。Blender 插件会解析到带 `_<后缀>` 的真实
  控件；Unreal 插件直接用同名控件。不要改通用通道名。

**不要伪造最终数据**：升级现有角色时缺少肘部六状态，就先留初始位置占位/空记录器；必须由作者
用新版插件重新摆六种手位、保存状态并导出。`control_schema_version=1` 的旧 `.avatar` 和行为都由
导入端明确拒绝，不要为了兼容把它们悄悄读进来。官方 `asset/avatars/*.avatar` 文件也不由
组装 agent 改。

## 5. Unreal 这边的改动

常规导入和演员搭建在 [keyripple.md](keyripple.md)；新版必须在每个 Runtime Asset 的 Control Rig
里多做下面几件事。**C++ 插件不会自动改 RigVM 节点图**，图由 UE Python / `RigVMController`
编辑并保存。

### 5.1 控件与插件

- 每个 Runtime Asset 新建或确认五个通用名控件：`pelvis`、`left_elbow`、`right_elbow`、
  `ext_left_elbow`、`ext_right_elbow`；父级和 Blender 一样（pelvis ← controller_root，
  elbow/ext_elbow ← pelvis，HP ← ext_elbow）。不带演奏者后缀，控件数相对旧版应 +5
  （旧版实测 50–59，新版对应多 5）。
- 插件侧不查演奏者身份，也没有骨名表或演奏者后缀属性：它只按默认控件流程创建这五个
  控件。**elbow 控件放在哪里由 agent 决定**：装配时读当前 Runtime Asset 的骨架层级，自行判断
  人物左右肘关节骨骼，再把 `left_elbow` / `right_elbow` 控件移动到对应肘骨位置。不要把骨名写回
  插件，也不要为骨名新增 UPROPERTY。
- 旧关卡里的 Actor 可能还在 `HandControllers` 里带 HP。`EnsureElbowControlSetup()` 会做惰性迁移：
  拆出 `HandPivots`、补 `ElbowControllers` / `ElbowRecorders`，不要覆盖 `RecorderTransforms` 里已有
  的录制值。

### 5.2 RigVM 图

每个资产加 4 个节点和 4 条链接（节点名可沿用现有资产的命名）：

1. `GetUpperBody`：每帧读取当前角色上半身骨的 global transform（骨名由 agent 读骨架后填）。
2. `SetPelvis`：把 `pelvis` 设成上半身 global，`Space=GlobalSpace`、`Weight=1`、
   `bPropagateToChildren=true`；必须在手臂 IK 之前。
3. `SetExtLeft` / `SetExtRight`：用 `SetExtControl` 把对应 `ext_elbow` 定位到肘部 0.5 → 中点方向。
   `OriginControl` 用同手中指（左 `2_L`、右 `7_R`），`MidpointControl` 用对应 elbow，
   `ExtControl` 用 ext_elbow，`Weight=0.5`，`PrimaryAxis=SecondAxis=(+1,0,0)`，
   `bPropagateToChildren=true`。不要照搬手指 `SetExtControl` 的 `Weight=2.0` 或 `(0,1,0)` 轴。
4. 执行顺序改为：先 `GetUpperBody → SetPelvis → SetExtLeft → SetExtRight`，再进原来的左臂 IK；
   这样肘部位置在手臂 IK 和 HP 求值之前就已更新。插入节点要重映射现有链接，不能删掉原有手指、
   头部、FloatChannelsToCurves 或原有 SetExtControl 节点。不同角色节点数/ pin 路径不同，按实际图读。

改完必须保存并重新加载资产，核对：五个新控件的名称/父级、节点数 +4、链接数 +4、旧节点仍在、
HP 世界位置保持。纯静态核对不等于编辑器运行时通过，也不等于视觉验收。

### 5.3 Unreal 端的坑

- C++ 源文件要求 UTF-8 **BOM + LF**；补丁工具可能会去掉 BOM，改完逐文件检查前 3 字节是
  `EF BB BF`，并确认没有 CRLF。Build 后用日志里的 `Total execution time` 且没有
  `error C` / `error :` 判断成功（如 `MusicDollAssemblyTools.cpp` 的 C4996 是无关警告，可记录）。
- 编译前确认 `UnrealEditor` 没在运行；Build 命令和 commandlet 模板见主 `SKILL.md` 与
  `keyripple.md`。commandlet 返回 0 不代表 Python 成功，要看完整 stdout 和 traceback；修改
  `.uasset` 前先备份，保存后重新加载核对。
- 插件不再内置骨名表或演奏者后缀映射：`SetupControllers` 只按默认控件流程创建控件。新角色
  不需要改插件源码；装配时由 agent 读当前骨架判断肘骨，并把 `left_elbow` / `right_elbow` 移动到
  对应位置。

## 6. 验收与交接

至少要自己跑并留证据：

1. Blender：`python -m py_compile` 相关文件、`python scripts/make_zip.py` 部署；无头重新加载
   `.blend`，确认 `keyripple_props` / `_CONFIG_FIELDS` / `key_ripple_config` 都没有三个骨名，
   `key_ripple_state_data` 每条 15 项且无 HP，`.avatar` 是 v2，旧格式导入被拒绝。
2. 新角色：`Setup All Objects` / 初始化脚本成功，pelvis 约束目标为已识别的上半身骨，elbow 在对应
   肘骨位置，ext 两条约束和 driver 有效，HP 已挂到 ext 且世界位姿保持。
3. Unreal：Build 成功；保存后重新加载检查控件/图表。没有真实进编辑器操作、没有逐帧求值或视觉
   检查时，交接里要明确写“未做”，不要写成已验收。
4. 六状态没有采集完时，如实写“肘部初始占位 / UE 记录器为空，待作者摆样采集”。Dafeiyu 的 HP
   迁到 ext 前离得过远是历史遗留，只保持世界位姿，等作者校准；不要在组装时顺手改。

历史细节与六人实测记录见 `H:\key_ripple_rust\docs\改造记录\2026-12.md` 的 §7.125、§7.126；
Blender 的迁移/验证脚本和结果在 `H:\key_ripple_rust\output\planning\blender_elbow\`，UE 的静态
核对与日志在 `output\planning\unreal_elbow_work\`。
