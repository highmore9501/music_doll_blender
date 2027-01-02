# beat_bloom/config.py
"""BeatBloom 乐器模块 —— 配置与控件创建

基础控件：手掌 × 2、IK Pivot × 2、脚部 × 2、
特殊朝向（Middle_Hand / Look_At / Head_Control）× 3。
辅助控件（只在摆姿势时用，不参与 Rust 端计算）：
- 左右鼓槌控制器（stick_ctrl_L / stick_ctrl_R，分别挂在手掌 H_L/H_R 下）
- 左右手五指控制器 + ext 辅助控件（挂在手掌 H_L/H_R 下）、
  各手指 pole target（挂在对应 ext 下，命名与 Unreal 端一致：T_pole_L / I_pole_L 等）
- 左右脚 pole target（FP_L / FP_R，与脚控件同级）
肩部链（只在摆姿势时用，不参与 Rust 端计算）：upper_body 跟随人物上半身骨（默认优先匹配
上半身2 / 上半身，骨名不同的模型由组装 agent 现场识别后调整）；左右 shoulder 是固定锚点；
左右 ext_shoulder 取肩部锚点与同侧手掌的中点；HP_L / HP_R 挂在对应 ext_shoulder 下，
继续作为手臂 IK 的极向量。HP 只在导出/导入时各记录一次当前位置，不逐状态保存。
这些辅助控件的位置/朝向随演奏者数据导出导入（见 io.py 的 ik_controllers /
other_controllers 两段），所以换端时不用重新摆一遍。
- ik_controllers：双手全部手指（含拇指）的 IK 末端控件
- other_controllers：只需设定一次的定位 / pole target 控件（含 head 记录器和 HP_L / HP_R）
所有控件名带演奏者后缀（<短名>_<suffix>），通过 obj_name / obj 方法访问。
"""

import json

import bpy  # type: ignore
from mathutils import Matrix  # type: ignore

from ..common import performer_utils as _pu
from ..common import object_utils
from ..common import ext_utils

from .enums import LIMB_CONTROLLERS


# 骨骼自定义属性键
DRUMKIT_KEY = "beat_bloom_drumkit_config"

# 五指短名主体（手指 / ext / pole 命名共用）
FINGER_BASES = ["T", "I", "M", "R", "P"]


class BeatBloomConfig:
    """BeatBloom 配置：命名表 + 控件创建 + setup（多演奏者命名空间）"""

    def __init__(self, performer_suffix: str = "",
                 target_skeleton=None):
        self.suffix: str = performer_suffix
        self.target_skeleton = target_skeleton
        self.instruments_name: str = "beat_bloom"

        self.hand_controllers = {
            "left_hand_controller":          "H_L",
            "right_hand_controller":         "H_R",
            "left_hand_ik_pivot":            "HP_L",
            "right_hand_ik_pivot":           "HP_R",
        }

        self.foot_controllers = {
            "left_foot_controller":          "F_L",
            "right_foot_controller":         "F_R",
        }

        # 左右手五指控制器（辅助控件，只在摆姿势时用，不参与 Rust 端计算）
        self.finger_controllers = {
            "left_thumb":   "T_L",
            "left_index":   "I_L",
            "left_middle":  "M_L",
            "left_ring":    "R_L",
            "left_little":  "P_L",
            "right_thumb":  "T_R",
            "right_index":  "I_R",
            "right_middle": "M_R",
            "right_ring":   "R_R",
            "right_little": "P_R",
        }

        # 鼓槌控制器：分别挂在左右手掌下，鼓槌之后绑定到这两个控制器上；
        # 自身局部位置+旋转随人物数据导出/导入
        self.stick_controllers = {
            "left_stick": "stick_ctrl_L",
            "right_stick": "stick_ctrl_R",
        }

        # 左右脚 pole target（与脚控件同级，只在摆姿势时用，不参与 Rust 端计算）
        self.foot_pole_controllers = {
            "left_foot_pole":    "FP_L",
            "right_foot_pole":   "FP_R",
        }

        # Middle_Hand：双手中点（位置由动画关键帧提供，不挂驱动器）
        # Look_At 挂 Middle_Hand，Head_Control 挂 TrackTo
        self.special_controllers = {
            "middle_hand":  "Middle_Hand",
            "look_at":      "Look_At",
            "head_control": "Head_Control",
        }

        # 肩部链（只在摆姿势时用，不参与 Rust 端计算）
        self.shoulder_controllers = {
            "upper_body":          "upper_body",
            "left_shoulder":       "left_shoulder",
            "right_shoulder":      "right_shoulder",
            "left_ext_shoulder":   "ext_left_shoulder",
            "right_ext_shoulder":  "ext_right_shoulder",
        }

    # ── 命名辅助 ─────────────────────────────────────────────────

    def obj_name(self, short: str) -> str:
        """短名 → 完整对象名（带演奏者后缀）"""
        return _pu.resolve(short, self.suffix)

    def obj(self, short: str):
        """按短名取对象（带演奏者后缀）"""
        return bpy.data.objects.get(self.obj_name(short))

    def limb_controller_shorts(self, limb: str) -> list[str]:
        """肢体名 → 该肢体的控制器短名列表"""
        return LIMB_CONTROLLERS.get(limb, [])

    # ── 手指 / ext / pole 命名 ──────────────────────────────────

    def finger_shorts_for_hand(self, hand: str) -> list[str]:
        """手缩写（L/R）→ 该手 5 个手指控制器短名，如 'L' → ['T_L','I_L','M_L','R_L','P_L']"""
        return [f"{base}_{hand}" for base in FINGER_BASES]

    def ext_short(self, finger_short: str) -> str:
        """手指短名 → ext 辅助控件短名：'T_L' → 'ext_T_L'"""
        return f"ext_{finger_short}"

    def finger_pole_short(self, finger_short: str) -> str:
        """手指短名 → pole target 短名（与 Unreal 端一致）：'T_L' → 'T_pole_L'，'I_L' → 'I_pole_L'"""
        return f"{finger_short[0]}_pole_{finger_short[2:]}"

    def get_pole_controller_shorts(self) -> list:
        """手指 pole 短名（挂在 ext 下，与 Unreal 端一致）"""
        shorts = []
        for hand in ["L", "R"]:
            for finger_short in self.finger_shorts_for_hand(hand):
                shorts.append(self.finger_pole_short(finger_short))
        return shorts

    # ── Drumkit 配置读取 ─────────────────────────────────────────

    def drumkit_config(self) -> dict | None:
        """从骨骼自定义属性读取 drumkit 配置，返回 dict；缺失返回 None"""
        if self.target_skeleton is None:
            return None
        raw = self.target_skeleton.get(DRUMKIT_KEY)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None

    def set_drumkit_config(self, drumkit_dict: dict) -> None:
        """将 drumkit 配置序列化写入骨骼自定义属性"""
        if self.target_skeleton is None:
            return
        self.target_skeleton[DRUMKIT_KEY] = json.dumps(
            drumkit_dict, ensure_ascii=False)

    # ── 控件创建 ─────────────────────────────────────────────────

    def setup_all_objects(self) -> None:
        """创建/更新基础控件 + 辅助控件（手指/ext/pole），并完成集合层级、ext 驱动和特殊约束设置"""
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        # 旧文件里每个状态都存过一份 HP 位置；Setup 时顺手清掉，
        # 之后 HP 只在导出/导入时各记录一次。
        from .state import clean_legacy_pivots
        clean_legacy_pivots(self.target_skeleton)

        addons_coll = performer_utils_find_addons(self.suffix)
        if addons_coll is None:
            print("[ERROR] 未找到 addons 目录，请先新建角色（初始化角色）。")
            return

        controllers_coll = object_utils.get_or_create_collection(
            _pu.resolve("Controllers", self.suffix), addons_coll)

        hand_coll = object_utils.get_or_create_collection(
            _pu.resolve("Hand_Controllers", self.suffix), controllers_coll)
        foot_coll = object_utils.get_or_create_collection(
            _pu.resolve("Foot_Controllers", self.suffix), controllers_coll)
        special_coll = object_utils.get_or_create_collection(
            _pu.resolve("Special_Controllers", self.suffix), controllers_coll)

        controller_root = object_utils.create_or_update_object(
            self.obj_name("controller_root"), "sphere", controllers_coll)

        pivot_shorts = {
            self.hand_controllers["left_hand_ik_pivot"],
            self.hand_controllers["right_hand_ik_pivot"],
        }
        for short in self.hand_controllers.values():
            obj = object_utils.create_or_update_object(
                self.obj_name(short), "cube", hand_coll)
            if obj and short not in pivot_shorts:
                object_utils.parent_to(controller_root, obj)

        for short in self.foot_controllers.values():
            obj = object_utils.create_or_update_object(
                self.obj_name(short), "cube", foot_coll)
            if obj:
                object_utils.parent_to(controller_root, obj)

        for short in self.special_controllers.values():
            obj = object_utils.create_or_update_object(
                self.obj_name(short), "cube", special_coll)
            if obj:
                object_utils.parent_to(controller_root, obj)

        # 鼓槌控制器（挂在 H_L / H_R 下）
        self.add_stick_controllers(hand_coll)

        # 辅助控件：手指 + ext + pole（只在摆姿势时用，不参与 Rust 端计算）
        self.add_finger_ext_and_poles(hand_coll)
        self.add_foot_poles(foot_coll)
        self.add_ext_drivers()
        self.add_head_recorders()

        self._organize_performer_root()
        self.add_shoulder_controls(special_coll)
        self._setup_special_constraints()
        object_utils.normalize_parent_inverses(addons_coll)
        print("✓ BeatBloom 控件已就绪")

    def _setup_special_constraints(self) -> None:
        """设置 BeatBloom 特殊朝向链：

        Middle_Hand：双手中点，位置由动画关键帧提供（不挂驱动器），
        X 轴始终指向 controller_root 并锁定 Z 轴
        Look_At 挂 Middle_Hand，Head_Control TrackTo Look_At
        """
        middle = self.obj("Middle_Hand")
        look_at = self.obj("Look_At")
        head = self.obj("Head_Control")
        controller_root = self.obj("controller_root")

        if not all([middle, look_at, head]):
            print("  ✗ 找不到特殊控制器对象，跳过约束设置")
            return

        # 旧版的中点辅助控件与正前方参考点：先把子级摘出来，再删除
        self._remove_legacy_special_controls(middle)

        # 中点改由动画关键帧驱动
        self._remove_location_drivers(middle)

        # Look_At 与中点重合
        object_utils.parent_to(middle, look_at)
        look_at.location = (0.0, 0.0, 0.0)

        if controller_root is not None:
            for special_object in (middle, head):
                object_utils.parent_to(controller_root, special_object)

        # Middle_Hand 的朝向：X 轴指向 controller_root，Z 轴锁定。
        # 它只依赖 controller_root，不能再指向 Head_Control，否则
        # Head_Control → Look_At → Middle_Hand 会形成依赖环。
        for middle_constraint in list(middle.constraints):
            middle.constraints.remove(middle_constraint)
        if controller_root is not None:
            middle_track = middle.constraints.new('LOCKED_TRACK')
            middle_track.name = "Locked Track"
            middle_track.target = controller_root
            middle_track.track_axis = 'TRACK_X'
            middle_track.lock_axis = 'LOCK_Z'
            middle_track.target_space = 'WORLD'
            middle_track.owner_space = 'WORLD'

        # Head_Control 清除旧约束并添加 TrackTo
        for c in list(head.constraints):
            head.constraints.remove(c)
        track = head.constraints.new('TRACK_TO')
        track.name = "Track_Look_At"
        track.target = look_at
        track.track_axis = 'TRACK_Z'
        track.up_axis = 'UP_Y'
        track.use_target_z = False
        track.target_space = 'WORLD'
        track.owner_space = 'WORLD'
        track.influence = 1.0
        print("  ✓ 特殊朝向控制器约束已设置，Look_At 现在为 Middle_Hand 子级")

    # ── 肩部链（只在摆姿势时用，不参与 Rust 端计算）──────────────

    def add_shoulder_controls(self, special_coll) -> None:
        """创建/修正肩部链：upper_body、左右锚点、左右 ext_shoulder 与 HP 挂接。"""
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        root_obj = self._get_or_create_shoulder_root(special_coll)
        if root_obj is None:
            return
        self._configure_upper_body_follow(root_obj)

        side_specs = (
            ("L", "left_shoulder", "ext_left_shoulder", "H_L", "HP_L"),
            ("R", "right_shoulder", "ext_right_shoulder", "H_R", "HP_R"),
        )
        ext_by_pivot = {}
        for side, anchor_short, ext_short, hand_short, pivot_short in side_specs:
            anchor_was_missing = self.obj(anchor_short) is None
            anchor_obj = self._get_or_create_shoulder_object(
                anchor_short, special_coll)
            ext_was_missing = self.obj(ext_short) is None
            ext_obj = self._get_or_create_shoulder_object(
                ext_short, special_coll)
            if anchor_obj is None or ext_obj is None:
                continue

            if anchor_was_missing:
                self._ensure_local_parent(anchor_obj, root_obj)
            else:
                self._reparent_preserve_world(anchor_obj, root_obj)
            if anchor_was_missing:
                self._place_shoulder_anchor(anchor_obj, side)

            if ext_was_missing:
                self._ensure_local_parent(ext_obj, root_obj)
                ext_obj.location = anchor_obj.location.copy()
                ext_obj.rotation_euler = anchor_obj.rotation_euler.copy()
            else:
                self._reparent_preserve_world(ext_obj, root_obj)

            hand_obj = self.obj(hand_short)
            if hand_obj is None:
                print(f"  • 手掌 {self.obj_name(hand_short)} 不存在，"
                      f"{self.obj_name(ext_short)} 的指向约束跳过")
            else:
                self._configure_shoulder_ext(
                    ext_obj, anchor_obj, hand_obj, root_obj)
            ext_by_pivot[pivot_short] = ext_obj

        bpy.context.view_layer.update()
        for pivot_short, ext_obj in ext_by_pivot.items():
            pivot_obj = self.obj(pivot_short)
            if pivot_obj is None:
                print(f"  • 极向量 {self.obj_name(pivot_short)} 不存在，"
                      "无法挂到肩部 ext 控件")
                continue
            pivot_world = _effective_world_matrix(pivot_obj)
            ext_world = ext_obj.matrix_world.copy()
            pivot_obj.parent = ext_obj
            pivot_obj.parent_type = "OBJECT"
            pivot_obj.parent_bone = ""
            pivot_obj.matrix_parent_inverse = Matrix.Identity(4)
            pivot_obj.matrix_basis = ext_world.inverted() @ pivot_world
        bpy.context.view_layer.update()
        print("  ✓ 肩部链已就绪：upper_body → shoulder → ext_shoulder → HP")

    def _get_or_create_shoulder_root(self, special_coll):
        """取现有 upper_body；兼容旧文件里带历史后缀的 upper_body 名字。"""
        root_obj = bpy.data.objects.get(self.obj_name("upper_body"))
        if root_obj is None:
            for short in ("left_shoulder", "right_shoulder"):
                anchor_obj = self.obj(short)
                if (anchor_obj is not None and anchor_obj.parent is not None
                        and anchor_obj.parent.name.startswith("upper_body_")):
                    root_obj = anchor_obj.parent
                    break
        if root_obj is None:
            root_obj = object_utils.create_or_update_object(
                self.obj_name("upper_body"), "axes", special_coll,
                rotation_mode="XYZ", scale=100.0)
            root_obj.parent = None
            root_obj.parent_type = "OBJECT"
            root_obj.parent_bone = ""
            root_obj.matrix_parent_inverse = Matrix.Identity(4)
            root_obj.location = (0.0, 0.0, 0.0)
            root_obj.rotation_euler = (0.0, 0.0, 0.0)
            root_obj.scale = (1.0, 1.0, 1.0)
        else:
            if special_coll not in root_obj.users_collection:
                object_utils.move_object_to_collection(root_obj, special_coll)
            if root_obj.parent is not None:
                self._reparent_preserve_world(root_obj, None)
            else:
                self._ensure_local_parent(root_obj, None)
        return root_obj

    def _configure_upper_body_follow(self, root_obj) -> None:
        """让 upper_body 用世界空间 Copy Location / Copy Rotation 跟随上半身骨。"""
        for constraint in list(root_obj.constraints):
            if constraint.type in {"COPY_LOCATION", "COPY_ROTATION"}:
                root_obj.constraints.remove(constraint)

        skeleton = self.target_skeleton
        if skeleton is None or skeleton.type != "ARMATURE":
            print("  • 未指定目标骨架，upper_body 跟随约束未建立")
            return
        bone_name = ""
        for candidate in ("上半身2", "上半身"):
            if skeleton.pose.bones.get(candidate) is not None:
                bone_name = candidate
                break
        if not bone_name:
            print("  • 骨架中找不到 上半身2 / 上半身，upper_body 跟随约束未建立")
            return

        copy_location = root_obj.constraints.new("COPY_LOCATION")
        copy_location.name = "Copy Location"
        copy_location.target = skeleton
        copy_location.subtarget = bone_name
        copy_location.target_space = "WORLD"
        copy_location.owner_space = "WORLD"
        copy_location.influence = 1.0
        copy_location.use_offset = False
        copy_location.use_x = True
        copy_location.use_y = True
        copy_location.use_z = True
        copy_location.head_tail = 0.0

        copy_rotation = root_obj.constraints.new("COPY_ROTATION")
        copy_rotation.name = "Copy Rotation"
        copy_rotation.target = skeleton
        copy_rotation.subtarget = bone_name
        copy_rotation.target_space = "WORLD"
        copy_rotation.owner_space = "WORLD"
        copy_rotation.influence = 1.0
        copy_rotation.use_offset = False
        copy_rotation.use_x = True
        copy_rotation.use_y = True
        copy_rotation.use_z = True
        copy_rotation.mix_mode = "REPLACE"

    def _get_or_create_shoulder_object(self, short: str, special_coll):
        obj = self.obj(short)
        if obj is None:
            obj = object_utils.create_or_update_object(
                self.obj_name(short), "axes", special_coll,
                rotation_mode="XYZ", scale=100.0)
            obj.parent = None
            obj.parent_type = "OBJECT"
            obj.parent_bone = ""
            obj.matrix_parent_inverse = Matrix.Identity(4)
            obj.location = (0.0, 0.0, 0.0)
            obj.rotation_euler = (0.0, 0.0, 0.0)
            obj.scale = (1.0, 1.0, 1.0)
            return obj
        if special_coll not in obj.users_collection:
            object_utils.move_object_to_collection(obj, special_coll)
        return obj

    def _place_shoulder_anchor(self, anchor_obj, side: str) -> None:
        """把新建的肩部锚点放到上半身骨局部空间里的肩关节位置。"""
        skeleton = self.target_skeleton
        if skeleton is None or skeleton.type != "ARMATURE":
            return
        upper_bone = skeleton.data.bones.get("上半身2") or skeleton.data.bones.get("上半身")
        if upper_bone is None:
            return
        upper_rest_world = skeleton.matrix_world @ upper_bone.matrix_local
        joint_local = None
        for bone_name, at_tail in ((f"肩.{side}", True), (f"腕.{side}", False)):
            bone = skeleton.data.bones.get(bone_name)
            if bone is None:
                continue
            joint_world = skeleton.matrix_world @ (
                bone.tail_local if at_tail else bone.head_local)
            joint_local = upper_rest_world.inverted() @ joint_world
            break
        if joint_local is not None:
            anchor_obj.location = joint_local
        other_anchor = self.obj(
            "right_shoulder" if side == "L" else "left_shoulder")
        if other_anchor is not None and other_anchor != anchor_obj:
            anchor_obj.rotation_euler = other_anchor.rotation_euler

    def _configure_shoulder_ext(self, ext_obj, anchor_obj, hand_obj, root_obj) -> None:
        """重建 ext_shoulder 的位置驱动、半权重 Copy Location 与 Locked Track。"""
        ext_utils.clear_ext_location_drivers(ext_obj)
        for axis_index, axis_char in enumerate(("X", "Y", "Z")):
            driver = ext_obj.driver_add("location", axis_index).driver
            driver.type = "SCRIPTED"
            shoulder_variable = driver.variables.new()
            shoulder_variable.name = "var"
            shoulder_variable.type = "TRANSFORMS"
            shoulder_target = shoulder_variable.targets[0]
            shoulder_target.id = anchor_obj
            shoulder_target.data_path = ""
            shoulder_target.bone_target = ""
            shoulder_target.transform_type = f"LOC_{axis_char}"
            shoulder_target.transform_space = "LOCAL_SPACE"
            driver.expression = "var"

        for constraint in list(ext_obj.constraints):
            ext_obj.constraints.remove(constraint)

        copy_location = ext_obj.constraints.new("COPY_LOCATION")
        copy_location.name = "Copy Location"
        copy_location.target = hand_obj
        copy_location.subtarget = ""
        copy_location.target_space = "WORLD"
        copy_location.owner_space = "WORLD"
        copy_location.influence = 0.5
        copy_location.use_offset = False
        copy_location.use_x = True
        copy_location.use_y = True
        copy_location.use_z = True
        copy_location.head_tail = 0.0

        locked_track = ext_obj.constraints.new("LOCKED_TRACK")
        locked_track.name = "Locked Track"
        locked_track.target = root_obj
        locked_track.subtarget = ""
        locked_track.target_space = "WORLD"
        locked_track.owner_space = "WORLD"
        locked_track.influence = 1.0
        locked_track.track_axis = "TRACK_X"
        locked_track.lock_axis = "LOCK_Z"

    @staticmethod
    def _ensure_local_parent(obj, parent_obj) -> None:
        """父级已正确时，只把父级逆矩阵归零，不改变本地变换。"""
        if obj.parent != parent_obj or obj.parent_type != "OBJECT" or obj.parent_bone:
            obj.parent = parent_obj
            obj.parent_type = "OBJECT"
            obj.parent_bone = ""
        obj.matrix_parent_inverse = Matrix.Identity(4)

    @staticmethod
    def _reparent_preserve_world(obj, parent_obj) -> None:
        """改挂父级并保持世界变换，父级逆矩阵固定为单位阵。"""
        if obj is None:
            return
        bpy.context.view_layer.update()
        world_matrix = _effective_world_matrix(obj)
        obj.parent = parent_obj
        obj.parent_type = "OBJECT"
        obj.parent_bone = ""
        obj.matrix_parent_inverse = Matrix.Identity(4)
        if parent_obj is not None:
            obj.matrix_basis = parent_obj.matrix_world.inverted() @ world_matrix
        else:
            obj.matrix_basis = world_matrix
        bpy.context.view_layer.update()

    def _remove_legacy_special_controls(self, middle) -> None:
        """删除旧版的特殊朝向辅助控件。

        Invert_Middle_Hand / Virtul_Middle_Hand 只在场景里实时切换中点位置，
        Head_Forward 只用于判断中点在前还是在后；现在这两件事都由生成动画时算好。
        """
        for short in ("Virtul_Middle_Hand", "Invert_Middle_Hand", "Head_Forward"):
            legacy_object = self.obj(short)
            if legacy_object is None:
                continue
            for child in list(legacy_object.children):
                # 旧父级本来就挂在 Middle_Hand 附近，改挂时保持世界位置并清父级逆矩阵
                object_utils.reparent_preserve_world(middle, child)
            bpy.data.objects.remove(legacy_object, do_unlink=True)
            print(f"  ✓ 已删除旧控件 {self.obj_name(short)}")

    @staticmethod
    def _remove_location_drivers(control_object) -> None:
        """摘掉位置驱动器，保留关键帧动画。"""
        animation = control_object.animation_data
        if animation is None:
            return
        for axis_index in range(3):
            if animation.drivers.find("location", index=axis_index) is not None:
                control_object.driver_remove("location", axis_index)

    # ── 手指 / ext / pole 辅助控件（只在摆姿势时用，不参与 Rust 端计算）──

    def add_stick_controllers(self, hand_coll) -> None:
        """创建/更新鼓槌控制器（stick_ctrl_L / stick_ctrl_R，分别挂在 H_L / H_R 下）"""
        hand_objects = {"H_L": self.obj("H_L"), "H_R": self.obj("H_R")}
        for hand_short, stick_short in (("H_L", self.stick_controllers["left_stick"]),
                                        ("H_R", self.stick_controllers["right_stick"])):
            stick_obj = object_utils.create_or_update_object(
                self.obj_name(stick_short), "cube", hand_coll)
            hand_obj = hand_objects[hand_short]
            if stick_obj and hand_obj is not None:
                object_utils.parent_to(hand_obj, stick_obj)

    def add_finger_ext_and_poles(self, hand_coll) -> None:
        """创建左右手五指控制器 + ext 辅助控件 + 各手指 pole target：

        - 手指控制器与 ext 辅助控件都挂在手掌（H_L / H_R）下
        - 每个手指的 pole target 挂在对应的 ext 控件下
        """
        print("\n添加手指 ext 辅助控件与 pole target...")
        for hand in ["L", "R"]:
            palm = self.obj(f"H_{hand}")
            if palm is None:
                print(f"  • 手掌 H_{hand} 不存在，跳过该手")
                continue
            for finger_short in self.finger_shorts_for_hand(hand):
                # 手指控制器（挂在手掌下）
                finger_obj = object_utils.create_or_update_object(
                    self.obj_name(finger_short), "cube", hand_coll)
                if finger_obj:
                    object_utils.parent_to(palm, finger_obj)

                # ext 辅助控件（挂在手掌下，与手指同级，略小以便区分）
                ext_short = self.ext_short(finger_short)
                ext_obj = object_utils.create_or_update_object(
                    self.obj_name(ext_short), "cube", hand_coll, scale=0.7)
                if ext_obj:
                    object_utils.parent_to(palm, ext_obj)

                # pole target（挂在对应 ext 下）
                pole_short = self.finger_pole_short(finger_short)
                pole_obj = object_utils.create_or_update_object(
                    self.obj_name(pole_short), "circle", hand_coll)
                if pole_obj:
                    object_utils.parent_to(ext_obj, pole_obj)
                    pole_obj.location = (0, 0, 1.0)
                    print(
                        f"  ✓ {self.obj_name(pole_short)} → {self.obj_name(ext_short)}")
        print("  ✓ 手指 ext 辅助控件与 pole target 创建完成")

    def add_foot_poles(self, foot_coll) -> None:
        """创建左右脚 pole target（FP_L / FP_R，与脚控件同级）"""
        print("\n添加脚部 pole target...")
        controller_root = self.obj("controller_root")
        for short in self.foot_pole_controllers.values():
            obj = object_utils.create_or_update_object(
                self.obj_name(short), "circle", foot_coll)
            if obj and controller_root is not None:
                object_utils.parent_to(controller_root, obj)
        print("  ✓ 脚部 pole target 创建完成")

    def add_ext_drivers(self) -> None:
        """为每个手指的 ext 辅助控件添加位置驱动 +「+X 轴指向手掌」约束（幂等）

        手指与 ext 都挂在手掌下（手掌就是手指的父级）→ 位置驱动 `ext = 2 × 手指`。
        """
        print("\n添加手指 ext 控制器驱动...")
        for hand in ["L", "R"]:
            for finger in FINGER_BASES:
                ext_utils.add_ext_driver(self, hand, finger, hand_is_parent=True)
        print("  ✓ 手指 ext 控制器驱动设置完成")

    def add_head_recorders(self) -> None:
        """为左右手五指建立/更新挂在手掌 H_* 下的大关节记录器 head_*（幂等）。"""
        print("\n添加手指大关节 head_* 记录器...")
        finger_shorts = [finger_short for hand in ("L", "R")
                         for finger_short in self.finger_shorts_for_hand(hand)]
        ext_utils.add_finger_head_recorders(self, finger_shorts)

    def _organize_performer_root(self) -> None:
        """把 BeatBloom 的 controller_root 挂到音乐人根对象 BB_<suffix> 上。"""
        if not self.suffix:
            return
        performer = _pu.get_performer(self.suffix)
        if performer is None:
            return
        root_obj = _pu.get_or_create_performer_root(
            performer, performer.collection)
        controller_root = self.obj("controller_root")
        if controller_root is None:
            return
        object_utils.parent_to(root_obj, controller_root)

        top_level_targets = list(self.hand_controllers.values()) + \
            list(self.foot_controllers.values()) + \
            list(self.foot_pole_controllers.values()) + \
            list(self.special_controllers.values())
        pivot_shorts = {
            self.hand_controllers["left_hand_ik_pivot"],
            self.hand_controllers["right_hand_ik_pivot"],
        }
        top_level_targets = [
            short for short in top_level_targets if short not in pivot_shorts]
        for short in top_level_targets:
            obj = self.obj(short)
            if obj is not None:
                object_utils.parent_to(controller_root, obj)


def performer_utils_find_addons(suffix: str):
    """获取演奏者的 addons 集合（无后缀时回退到全局 addons）"""
    if suffix:
        return _pu.find_addons_collection(suffix)
    return object_utils.get_or_create_collection("addons")


def _effective_world_matrix(obj):
    """读取对象的语义世界矩阵；隐藏对象的 matrix_world 可能停在零矩阵。"""
    if obj is None:
        return None
    hidden_by_eye = False
    try:
        hidden_by_eye = bool(obj.hide_get())
    except RuntimeError:
        hidden_by_eye = False
    if not bool(getattr(obj, "hide_viewport", False)) and not hidden_by_eye:
        return obj.matrix_world.copy()
    if obj.parent is not None:
        return obj.parent.matrix_world @ obj.matrix_parent_inverse @ obj.matrix_basis
    return obj.matrix_basis.copy()
