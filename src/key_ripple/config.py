# key_ripple/config.py
"""KeyRipple 乐器模块 —— 配置（迁移自 key_ripple_blender/key_ripple_config.py）

命名接演奏者后缀（<短名>_<后缀>）；集合/物体创建改调 common.object_utils。
"""
from enum import Enum

import bpy  # type: ignore
from mathutils import Matrix  # type: ignore

from ..common import performer_utils
from ..common import object_utils
from ..common import ext_utils


def get_effective_world_matrix(obj):
    """读取对象的语义世界矩阵（不改变对象状态）。

    隐藏对象的 ``matrix_world`` 可能不参与依赖图更新而停在零矩阵。没有约束的控件
    （HP_L/R、左右 elbow）可以从父级世界矩阵、父级逆矩阵与本地矩阵拼出同一世界变换；
    可见对象仍直接使用 Blender 求值后的 ``matrix_world``。
    """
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


class HandType(Enum):
    LEFT = 'L'
    RIGHT = 'R'


class KeyType(Enum):
    WHITE = 'white'
    BLACK = 'black'


class PositionType(Enum):
    HIGH = 'high'
    LOW = 'low'
    MIDDLE = 'middle'


class KeyRipple:
    """当前blender中使用的配置文件（KeyRipple 钢琴）"""

    def __init__(self, one_hand_finger_number: int, leftest_position: int,
                 left_position: int, middle_left_position: int,
                 middle_right_position: int, right_position: int,
                 rightest_position: int, min_key: int, max_key: int,
                 hand_range: int, performer_suffix: str = "",
                 target_skeleton=None, target_instrument=None,
                 performer_name=None, upper_body_bone_name: str = "",
                 left_elbow_bone_name: str = "",
                 right_elbow_bone_name: str = ""):
        # 键盘的基本设置
        self.one_hand_finger_number = one_hand_finger_number
        self.leftest_position = leftest_position
        self.left_position = left_position
        self.middle_left_position = middle_left_position
        self.middle_right_position = middle_right_position
        self.right_position = right_position
        self.rightest_position = rightest_position
        self.min_key = min_key
        self.max_key = max_key
        self.hand_range = hand_range

        # 演奏者后缀与目标（多演奏者命名空间 / 无状态化）
        self.suffix: str = performer_suffix
        self.target_skeleton = target_skeleton
        self.target_instrument = target_instrument
        self.performer_name: str = performer_name or (
            performer_suffix if performer_suffix else "Performer")
        self.instruments_name: str = "key_ripple"
        # 三个骨骼名只是初始化脚本一次性的定位参数，不进入面板属性或 key_ripple_config。
        self.upper_body_bone_name: str = (upper_body_bone_name or "").strip()
        self.left_elbow_bone_name: str = (left_elbow_bone_name or "").strip()
        self.right_elbow_bone_name: str = (right_elbow_bone_name or "").strip()

        # 手指控制器信息
        self.finger_controllers = {}
        for finger_number in range(one_hand_finger_number):
            self.finger_controllers[finger_number] = f"{finger_number}_L"
        for finger_number in range(one_hand_finger_number, 2*one_hand_finger_number):
            self.finger_controllers[finger_number] = f"{finger_number}_R"

        # 手掌控制器信息（H 参与状态录制/动画；HP 只保留为 export 当前快照）
        self.hand_controllers = {
            "left_hand_controller": "H_L",
            "right_hand_controller": "H_R",
        }
        self.hand_pivots = {
            "left_hand_pivot_controller": "HP_L",
            "right_hand_pivot_controller": "HP_R",
        }
        # 肘部与骨盆控制器
        self.pelvis_controller = "pelvis"
        self.elbow_controllers = {
            "left_elbow_controller": "left_elbow",
            "right_elbow_controller": "right_elbow",
        }
        self.ext_elbow_controllers = {
            "left_ext_elbow_controller": "ext_left_elbow",
            "right_ext_elbow_controller": "ext_right_elbow",
        }

        # 脚部控制器信息
        self.foot_controllers = {
            "left_foot_controller": "F_L",
            "left_foot_pole": "FP_L",
            "right_foot_controller": "F_R",
            "right_foot_pole": "FP_R",
        }

        # 键盘基准点信息
        self.key_board_positions = {
            "black_key_position": "black_key",
            "highest_white_key_position": "highest_white_key",
            "lowest_white_key_position": "lowest_white_key",
            "lowest_white_key_position_end": "lowest_white_key_end",
            "normal_hand_expand_position": "normal_hand_expand_position",
            "wide_expand_hand_position": "wide_expand_hand_position"
        }

        # 接下来是一些辅助线
        self.guidelines = {
            "press_key_direction": "press_key_direction",
        }

        # 辅助目标点
        self.target_points = {
            "mid_hand_target": "Mid_Hand",
            "look_at_target": "Look_At",
            "head_control_target": "Head_Control"
        }

    # ── 后缀化命名 ──────────────────────────────────────────

    def obj_name(self, short: str) -> str:
        """短名 → 完整对象名（带演奏者后缀）"""
        return performer_utils.resolve(short, self.suffix)

    def obj(self, short: str):
        """按短名取对象"""
        return bpy.data.objects.get(self.obj_name(short))

    # ── 集合/物体创建（改调 common） ────────────────────────

    def get_or_create_collection(self, name, parent_collection=None):
        """获取或创建集合（自动按演奏者后缀拼接完整集合名）"""
        full_name = self.obj_name(name)
        return object_utils.get_or_create_collection(full_name, parent_collection)

    def create_or_update_object(self, obj_name, obj_type="sphere",
                                collection=None, rotation_mode='QUATERNION',
                                scale=1.0):
        """创建或更新物体的通用方法（控件统一为球形空物体）"""
        if hasattr(self, 'pre_obj_names') and obj_name in self.pre_obj_names:
            self.pre_obj_names.remove(obj_name)
        return object_utils.create_or_update_object(
            obj_name, obj_type, collection, rotation_mode, scale=scale)

    def move_object_to_collection(self, obj, collection):
        """将对象移动到指定集合"""
        object_utils.move_object_to_collection(obj, collection)

    def _resolve_elbow_skeleton(self):
        """取本次建立 pelvis / elbow 控制链所用的主骨架；找不到时返回 None。"""
        skeleton = self.target_skeleton
        if skeleton is None and self.suffix:
            performer = self._get_performer_collection()
            if performer is not None:
                skeleton = performer.target_skeleton
        return skeleton if skeleton is not None and skeleton.type == "ARMATURE" else None

    @staticmethod
    def _pelvis_constraint_bone_name(pelvis_obj, skeleton):
        """读取现有 pelvis 约束指向的上半身骨，供重复 Setup 时沿用。"""
        if pelvis_obj is None or skeleton is None:
            return ""
        for constraint in pelvis_obj.constraints:
            if constraint.type not in {"COPY_LOCATION", "COPY_ROTATION"}:
                continue
            if constraint.target != skeleton:
                continue
            bone_name = constraint.subtarget or ""
            if bone_name and skeleton.data.bones.get(bone_name) is not None:
                return bone_name
        return ""

    def _bone_name_in_skeleton(self, skeleton, bone_name):
        """骨名在给定骨架上存在时返回原名，否则返回空串。"""
        if skeleton is None or not bone_name:
            return ""
        return bone_name if skeleton.data.bones.get(bone_name) is not None else ""

    def _reparent_preserve_world(self, obj, parent_obj):
        """把对象改挂到新父级，同时保持其世界变换。"""
        if obj is None or parent_obj is None:
            return False
        bpy.context.view_layer.update()
        world_matrix = get_effective_world_matrix(obj)
        if obj.parent != parent_obj or obj.parent_type != "OBJECT" or obj.parent_bone:
            obj.parent = parent_obj
            obj.parent_type = "OBJECT"
            obj.parent_bone = ""
        obj.matrix_parent_inverse = Matrix.Identity(4)
        obj.matrix_basis = parent_obj.matrix_world.inverted() @ world_matrix
        bpy.context.view_layer.update()
        return True

    def _configure_pelvis_constraints(self, pelvis_obj, skeleton, upper_body_bone_name):
        """重建 pelvis 的上半身跟随约束（世界空间复制位置与旋转）。"""
        for constraint in list(pelvis_obj.constraints):
            if constraint.type in {"COPY_LOCATION", "COPY_ROTATION"}:
                pelvis_obj.constraints.remove(constraint)

        copy_location = pelvis_obj.constraints.new("COPY_LOCATION")
        copy_location.name = "Copy Location"
        copy_location.target = skeleton
        copy_location.subtarget = upper_body_bone_name
        copy_location.target_space = "WORLD"
        copy_location.owner_space = "WORLD"
        copy_location.influence = 1.0
        copy_location.use_offset = False
        copy_location.use_x = True
        copy_location.use_y = True
        copy_location.use_z = True
        copy_location.head_tail = 0.0

        copy_rotation = pelvis_obj.constraints.new("COPY_ROTATION")
        copy_rotation.name = "Copy Rotation"
        copy_rotation.target = skeleton
        copy_rotation.subtarget = upper_body_bone_name
        copy_rotation.target_space = "WORLD"
        copy_rotation.owner_space = "WORLD"
        copy_rotation.influence = 1.0
        copy_rotation.use_offset = False
        copy_rotation.use_x = True
        copy_rotation.use_y = True
        copy_rotation.use_z = True
        copy_rotation.mix_mode = "REPLACE"

    def _configure_elbow_ext(self, ext_obj, elbow_obj, finger_obj):
        """给 ext_elbow 重装位置驱动、半权重 Copy Location 与指向中指的 Damped Track。"""
        if ext_obj.animation_data and ext_obj.animation_data.drivers:
            for axis_index in range(3):
                existing_driver = ext_obj.animation_data.drivers.find(
                    "location", index=axis_index)
                if existing_driver is not None:
                    ext_obj.animation_data.drivers.remove(existing_driver)

        for axis_index, axis_char in enumerate(("X", "Y", "Z")):
            driver = ext_obj.driver_add("location", axis_index).driver
            driver.type = "SCRIPTED"
            elbow_variable = driver.variables.new()
            elbow_variable.name = "elbow"
            elbow_variable.type = "TRANSFORMS"
            elbow_target = elbow_variable.targets[0]
            elbow_target.id = elbow_obj
            elbow_target.data_path = ""
            elbow_target.bone_target = ""
            elbow_target.transform_type = f"LOC_{axis_char}"
            elbow_target.transform_space = "LOCAL_SPACE"
            driver.expression = "elbow"

        for constraint in list(ext_obj.constraints):
            ext_obj.constraints.remove(constraint)

        copy_location = ext_obj.constraints.new("COPY_LOCATION")
        copy_location.name = "Copy Location"
        copy_location.target = finger_obj
        copy_location.subtarget = ""
        copy_location.target_space = "WORLD"
        copy_location.owner_space = "WORLD"
        copy_location.influence = 0.5
        copy_location.use_offset = False
        copy_location.use_x = True
        copy_location.use_y = True
        copy_location.use_z = True
        copy_location.head_tail = 0.0

        damped_track = ext_obj.constraints.new("DAMPED_TRACK")
        damped_track.name = "Damped Track"
        damped_track.target = finger_obj
        damped_track.subtarget = ""
        damped_track.target_space = "WORLD"
        damped_track.owner_space = "WORLD"
        damped_track.influence = 1.0
        damped_track.track_axis = "TRACK_X"

    def add_elbow_controls(self, reset_elbows_to_bones: bool = False) -> bool:
        """创建或修正 pelvis、左右 elbow、ext_elbow，并把 HP 无损改挂到 ext_elbow 下。

        可单独调用（只改动本条控制链，不重建手指驱动或整理其它物体）。
        reset_elbows_to_bones=True 时把左右 elbow 摆到各自肘骨头的当前位置，
        供首次迁移初始化使用；重复 Setup 默认不覆盖已经摆好的肘部。
        未提供骨名时仍建立 pelvis / ext_elbow 的约束（目标留空，或沿用已有有效目标）。
        """
        bpy.context.view_layer.update()

        hp_objects = {}
        hp_world_before = {}
        for pivot_short in self.hand_pivots.values():
            pivot_obj = self.obj(pivot_short)
            if pivot_obj is None:
                print(f"[ERROR] 枢轴控制器 {self.obj_name(pivot_short)} 不存在，"
                      "无法迁移到 ext_elbow")
                return False
            hp_objects[pivot_short] = pivot_obj
            hp_world_before[pivot_short] = get_effective_world_matrix(pivot_obj)

        skeleton = self._resolve_elbow_skeleton()
        existing_pelvis = self.obj(self.pelvis_controller)
        upper_body_bone_name = (
            self.upper_body_bone_name
            or self._pelvis_constraint_bone_name(existing_pelvis, skeleton))
        valid_upper_body_bone_name = self._bone_name_in_skeleton(
            skeleton, upper_body_bone_name)
        if upper_body_bone_name and not valid_upper_body_bone_name:
            print(
                f"[WARN] 上半身骨 {upper_body_bone_name!r} 不在主骨架中；"
                "pelvis 的 Copy Location / Copy Rotation 先保留空目标")
        upper_body_bone_name = valid_upper_body_bone_name

        side_specs = (
            {
                "elbow_short": self.elbow_controllers["left_elbow_controller"],
                "ext_short": self.ext_elbow_controllers["left_ext_elbow_controller"],
                "collection_key": "Left_Hand_Controllers",
                "bone_name": self.left_elbow_bone_name,
                "finger_short": self.finger_controllers.get(2),
                "pivot_short": self.hand_pivots["left_hand_pivot_controller"],
            },
            {
                "elbow_short": self.elbow_controllers["right_elbow_controller"],
                "ext_short": self.ext_elbow_controllers["right_ext_elbow_controller"],
                "collection_key": "Right_Hand_Controllers",
                "bone_name": self.right_elbow_bone_name,
                "finger_short": self.finger_controllers.get(
                    self.one_hand_finger_number + 2),
                "pivot_short": self.hand_pivots["right_hand_pivot_controller"],
            },
        )
        for side_spec in side_specs:
            finger_short = side_spec["finger_short"]
            finger_obj = self.obj(finger_short) if finger_short else None
            if finger_obj is None:
                print(
                    f"[WARN] 找不到同手中指控制器 {self.obj_name(finger_short or '')}；"
                    "ext_elbow 的 Copy Location / Damped Track 先保留空目标")
            side_spec["finger_obj"] = finger_obj

        main_collection = self._get_addons_collection()
        if main_collection is None:
            print("[ERROR] 未找到 addons 目录，请先新建角色（初始化角色）。")
            return False
        controllers_collection = self.get_or_create_collection(
            "Controllers", main_collection)
        controller_root = self.obj("controller_root")
        if controller_root is None:
            print(f"[ERROR] 找不到控制器根 {self.obj_name('controller_root')}")
            return False

        pelvis_obj = self.create_or_update_object(
            self.obj_name(self.pelvis_controller), "sphere", controllers_collection)
        pelvis_obj.parent = controller_root
        pelvis_obj.parent_type = "OBJECT"
        pelvis_obj.parent_bone = ""
        pelvis_obj.matrix_parent_inverse = Matrix.Identity(4)
        pelvis_obj.matrix_basis = Matrix.Identity(4)
        self._configure_pelvis_constraints(
            pelvis_obj, skeleton, upper_body_bone_name)
        bpy.context.view_layer.update()

        ext_by_pivot = {}
        for side_spec in side_specs:
            hand_collection = self.get_or_create_collection(
                side_spec["collection_key"], controllers_collection)
            elbow_full_name = self.obj_name(side_spec["elbow_short"])
            elbow_was_missing = elbow_full_name not in bpy.data.objects
            elbow_obj = self.create_or_update_object(
                elbow_full_name, "sphere", hand_collection)
            if elbow_was_missing or reset_elbows_to_bones:
                bone_name = self._bone_name_in_skeleton(skeleton, side_spec["bone_name"])
                if bone_name:
                    bone_head_world = (
                        skeleton.matrix_world
                        @ skeleton.pose.bones[bone_name].head)
                    elbow_obj.parent = pelvis_obj
                    elbow_obj.parent_type = "OBJECT"
                    elbow_obj.parent_bone = ""
                    elbow_obj.matrix_parent_inverse = Matrix.Identity(4)
                    elbow_obj.rotation_mode = "QUATERNION"
                    local_bone_head = (
                        pelvis_obj.matrix_world.inverted() @ bone_head_world)
                    # 肘部没有独立旋转自由度：局部位置放到骨头，局部旋转固定为单位四元数，
                    # 让世界朝向跟随上半身（pelvis）。
                    elbow_obj.matrix_basis = Matrix.Translation(local_bone_head)
                else:
                    if reset_elbows_to_bones:
                        print(
                            f"[WARN] 未找到 {elbow_full_name} 对应的肘骨；沿用其当前位置")
                    self._reparent_preserve_world(elbow_obj, pelvis_obj)
            else:
                self._reparent_preserve_world(elbow_obj, pelvis_obj)

            ext_obj = self.create_or_update_object(
                self.obj_name(side_spec["ext_short"]), "sphere",
                hand_collection, rotation_mode="QUATERNION", scale=0.7)
            ext_obj.parent = pelvis_obj
            ext_obj.parent_type = "OBJECT"
            ext_obj.parent_bone = ""
            ext_obj.matrix_parent_inverse = Matrix.Identity(4)
            ext_obj.matrix_basis = Matrix.Identity(4)
            self._configure_elbow_ext(
                ext_obj, elbow_obj, side_spec["finger_obj"])
            ext_by_pivot[side_spec["pivot_short"]] = ext_obj

        bpy.context.view_layer.update()
        for pivot_short, pivot_obj in hp_objects.items():
            ext_obj = ext_by_pivot[pivot_short]
            pivot_obj.parent = ext_obj
            pivot_obj.parent_type = "OBJECT"
            pivot_obj.parent_bone = ""
            pivot_obj.matrix_parent_inverse = Matrix.Identity(4)
            pivot_obj.matrix_basis = (
                ext_obj.matrix_world.inverted()
                @ hp_world_before[pivot_short])
        bpy.context.view_layer.update()

        print("  ✓ pelvis / left_elbow / right_elbow / ext_elbow 已校验；"
              "HP_L、HP_R 已挂到对应 ext_elbow 并保持世界变换")
        return True

    def add_controllers(self):
        # 确保在对象模式下操作
        if bpy.context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        # 获取主集合（addons 目录；角色未初始化时为空）
        main_collection = self._get_addons_collection()
        if main_collection is None:
            print("[ERROR] 未找到 addons 目录，请先新建角色（初始化角色）。")
            return False

        # 创建控制器集合
        controllers_collection = self.get_or_create_collection(
            "Controllers", main_collection)

        # 创建控制器根节点（空物体；钢琴固定不动，不需要 controller_root_offset）
        self.create_or_update_object(
            self.obj_name("controller_root"), "sphere", controllers_collection)

        # 创建左右手子集合
        left_hand_controller_collection = self.get_or_create_collection(
            "Left_Hand_Controllers", controllers_collection)
        right_hand_controller_collection = self.get_or_create_collection(
            "Right_Hand_Controllers", controllers_collection)
        foot_controller_collection = self.get_or_create_collection(
            "Foot_Controllers", controllers_collection)

        # 创建手指控制器（球形空物体）
        for finger_number, controller_name in self.finger_controllers.items():
            if finger_number < self.one_hand_finger_number:
                self.create_or_update_object(
                    self.obj_name(controller_name), "sphere", left_hand_controller_collection)
            else:
                self.create_or_update_object(
                    self.obj_name(controller_name), "sphere", right_hand_controller_collection)

        # 创建手指辅助控件（ext_ 前缀，球形空物体）
        for finger_number, controller_name in self.finger_controllers.items():
            ext_name = self.obj_name(f"ext_{controller_name}")
            if finger_number < self.one_hand_finger_number:
                self.create_or_update_object(
                    ext_name, "sphere", left_hand_controller_collection, scale=0.7)
            else:
                self.create_or_update_object(
                    ext_name, "sphere", right_hand_controller_collection, scale=0.7)

        # 创建手掌控制器与极点控件（球形空物体）
        palm_and_pivot_names = (
            list(self.hand_controllers.values()) + list(self.hand_pivots.values())
        )
        for controller_name in palm_and_pivot_names:
            if controller_name.endswith("_L"):
                collection = left_hand_controller_collection
            else:
                collection = right_hand_controller_collection
            self.create_or_update_object(
                self.obj_name(controller_name), "sphere", collection)

        # 创建脚部控制器与 pole target（球形空物体）
        for controller_name in self.foot_controllers.values():
            self.create_or_update_object(
                self.obj_name(controller_name), "sphere", foot_controller_collection)

        # 将手指控制器和 ext 控件设置为对应手掌控制器的子级
        for finger_number, controller_name in self.finger_controllers.items():
            if finger_number < self.one_hand_finger_number:
                palm_name = self.hand_controllers["left_hand_controller"]
            else:
                palm_name = self.hand_controllers["right_hand_controller"]

            palm_obj = bpy.data.objects.get(self.obj_name(palm_name))
            if palm_obj is None:
                continue

            finger_obj = bpy.data.objects.get(self.obj_name(controller_name))
            if finger_obj:
                object_utils.parent_to(palm_obj, finger_obj)

            ext_obj = bpy.data.objects.get(
                self.obj_name(f"ext_{controller_name}"))
            if ext_obj:
                object_utils.parent_to(palm_obj, ext_obj)

        # 手掌 → controller_root；HP/elbow/ext_elbow 由 add_elbow_controls 统一建链
        controller_root = self.obj("controller_root")
        for name in ["H_L", "H_R"]:
            self._set_parent(name, controller_root)
        for name in ["F_L", "FP_L", "F_R", "FP_R"]:
            self._set_parent(name, controller_root)

        # 创建键盘基准点，并挂到 controller_root 下（钢琴固定，随 body 整体移动）
        positions_collection = self.get_or_create_collection(
            "Keyboard_Positions", controllers_collection)
        for position_name, obj_name in self.key_board_positions.items():
            self.create_or_update_object(
                self.obj_name(obj_name), "sphere", positions_collection)
        for obj_name in self.key_board_positions.values():
            self._set_parent(obj_name, controller_root)

        # 创建特殊的目标控制器（Mid_Hand / Look_At / Head_Control）
        # —— 对应 Rust 侧头部朝向动画（resolve/mid_hand.rs 读 *_Head_Control 记录器）、
        #    以及动画生成时需保留驱动/关键帧的 Mid_Hand（make_animation 专门跳过它）。
        #    原版历史版本在 add_controllers 里创建这些控件；当前 Rust 原版与旧移植版
        #    都丢了这段，导致三个控件从未被创建、Head_Control 状态无法保存。
        target_collection = self.get_or_create_collection(
            "Target_Controllers", controllers_collection)
        # 目标/朝向控制器（Mid_Hand / Look_At / Head_Control）用球形空物体，
        # 轻量且便于拾取，不占真实 mesh
        for target_key, target_name in self.target_points.items():
            self.create_or_update_object(
                self.obj_name(target_name), "sphere", target_collection)

        # Mid_Hand 加 XYZ 驱动（居中于 H_L/H_R）；Look_At 挂到 Mid_Hand 下
        mid_hand = self.obj("Mid_Hand")
        look_at = self.obj("Look_At")
        if mid_hand is not None:
            self.add_mid_hand_driver(mid_hand)
            if look_at is not None:
                self.set_look_at_parent(look_at, mid_hand)

        return self.add_elbow_controls()

    def _set_parent(self, child_name, parent_obj):
        """将子控制器挂到指定父对象下，父级逆矩阵归零（本地坐标即局部坐标）。"""
        full_child = self.obj_name(child_name)
        if parent_obj is None:
            print(f"  • 父对象不存在，跳过 {full_child} 的父子设置")
            return
        obj = bpy.data.objects.get(full_child)
        if obj is None:
            print(f"  • 控制器 {full_child} 不存在，跳过父子设置")
            return
        object_utils.parent_to(parent_obj, obj)
        print(f"  ✓ {full_child} → {parent_obj.name}")

    def add_mid_hand_driver(self, mid_hand_obj):
        """为 Mid_Hand 添加驱动，使其位置正好位于 H_L 和 H_R 的正中间"""
        if mid_hand_obj.animation_data:
            mid_hand_obj.animation_data_clear()
            print(f"已清除 {mid_hand_obj.name} 的动画数据")

        h_l_name = self.obj_name(
            self.hand_controllers["left_hand_controller"])  # H_L
        h_r_name = self.obj_name(
            self.hand_controllers["right_hand_controller"])  # H_R

        for axis_index, axis_name in enumerate(['x', 'y', 'z']):
            driver = mid_hand_obj.driver_add("location", axis_index).driver
            driver.type = 'SCRIPTED'

            var1 = driver.variables.new()
            var1.name = f"h_l_{axis_name}"
            var1.type = 'TRANSFORMS'
            target1 = var1.targets[0]
            target1.id = bpy.data.objects.get(h_l_name)
            target1.transform_type = f'LOC_{axis_name.upper()}'
            target1.transform_space = 'WORLD_SPACE'

            var2 = driver.variables.new()
            var2.name = f"h_r_{axis_name}"
            var2.type = 'TRANSFORMS'
            target2 = var2.targets[0]
            target2.id = bpy.data.objects.get(h_r_name)
            target2.transform_type = f'LOC_{axis_name.upper()}'
            target2.transform_space = 'WORLD_SPACE'

            driver.expression = f"(h_l_{axis_name} + h_r_{axis_name}) / 2"

        print(f"已为 {mid_hand_obj.name} 控制器添加 XYZ 轴驱动，表达式: (h_l + h_r) / 2")

    def set_look_at_parent(self, look_at_obj, mid_hand_obj):
        """将 Look_At 设为 Mid_Hand 的子级"""
        object_utils.parent_to(mid_hand_obj, look_at_obj)
        look_at_obj.location = (0, 0, 0)
        print(
            f"已将 {look_at_obj.name} 设为 {mid_hand_obj.name} 的子级，初始位置: [0, 0, 0]")

    def get_pole_controller_names(self) -> list:
        """生成所有手指 pole 短名（挂 ext 下，与 Unreal 端一致：pole_0, pole_1, ...）"""
        return [f"pole_{key}" for key in self.finger_controllers]

    def add_finger_pole_targets(self):
        """为所有手指控制器创建/更新 pole target（绑定在对应 ext 控件下）

        pole 按左右手分别归入 addons 下的 Left/Right_Hand_Controllers 目录。
        """
        print("\n添加手指Pole Targets...")

        # 获取左右手控制器集合（pole 按左右手归入对应目录）
        main_collection = self._get_addons_collection()
        controllers_collection = self.get_or_create_collection(
            "Controllers", main_collection)
        left_hand_collection = self.get_or_create_collection(
            "Left_Hand_Controllers", controllers_collection)
        right_hand_collection = self.get_or_create_collection(
            "Right_Hand_Controllers", controllers_collection)

        for controller_key, controller_name in self.finger_controllers.items():
            full_ctrl = self.obj_name(controller_name)
            if full_ctrl not in bpy.data.objects:
                print(f"  • 控制器 {full_ctrl} 不存在，跳过")
                continue

            ext_name = self.obj_name(f"ext_{controller_name}")
            if ext_name not in bpy.data.objects:
                print(f"  • ext 控件 {ext_name} 不存在，跳过")
                continue

            # 按左右手确定 pole 应归属的集合
            pole_collection = (left_hand_collection
                               if controller_key < self.one_hand_finger_number
                               else right_hand_collection)

            pole_target_name = self.obj_name(f"pole_{controller_key}")
            ext_obj = bpy.data.objects[ext_name]

            if pole_target_name not in bpy.data.objects:
                bpy.ops.object.empty_add(type='CIRCLE', radius=0.1)
                pole_target = bpy.context.active_object
                pole_target.name = pole_target_name
                object_utils.parent_to(ext_obj, pole_target)
                pole_target.location = (0, 0, 1.0)
                self.move_object_to_collection(pole_target, pole_collection)
                print(
                    f"  • 已为 {full_ctrl} 创建 pole target: {pole_target_name} -> {ext_name}（{pole_collection.name}）")
            else:
                pole_target = bpy.data.objects[pole_target_name]
                # 确保归入正确的左右手目录（幂等）
                if pole_target.name not in pole_collection.objects:
                    self.move_object_to_collection(
                        pole_target, pole_collection)
                    print(f"  • {pole_target_name} 已归入 {pole_collection.name}")
                if pole_target.parent != ext_obj:
                    object_utils.parent_to(ext_obj, pole_target)
                    print(f"  • {pole_target_name} 已重新绑定到 {ext_name} 下方")
                else:
                    # 父级没变也要归零历史父级逆矩阵，保证本地坐标是真局部值
                    object_utils.parent_to(ext_obj, pole_target)
                    print(f"  • {pole_target_name} 已存在且绑定正确，跳过")

    def add_ext_drivers(self):
        """为每个手指的 ext 辅助控件添加位置驱动 +「+X 轴指向手掌」约束（幂等）

        手指与 ext 都挂在同侧手掌下（手掌就是手指的父级）→ 位置驱动 `2 × 手指`，
        朝向由 Damped Track 约束锁成「+X 轴指向同侧手掌」。
        """
        print("\n添加手指 ext 控制器驱动...")

        for finger_number in self.finger_controllers:
            hand = ("L" if finger_number < self.one_hand_finger_number else "R")
            ext_utils.add_ext_driver(self, hand, str(finger_number),
                                     hand_is_parent=True)

    def add_head_recorders(self) -> None:
        """为左右手所有手指建立/更新挂在手掌 H_* 下的大关节记录器 head_*（幂等）。"""
        print("\n添加手指大关节 head_* 记录器...")
        ext_utils.add_finger_head_recorders(
            self, list(self.finger_controllers.values()))

    def setup_all_objects(self):
        """一次性设置所有控制器和记录器（幂等）。

        有后缀时要求角色已初始化（addons_<后缀> 存在）；否则提示先新建角色并中止。
        返回 True 表示成功，False 表示因角色未初始化而中止。
        """
        # 有后缀：先确认角色已初始化（addons 目录必须存在），否则提示先新建角色
        if self.suffix and performer_utils.find_addons_collection(self.suffix) is None:
            print("[ERROR] 未找到角色 addons 目录，请先在「角色选择器」新建角色（初始化角色）后重试。")
            return False

        # 整理演奏者 Body（骨骼/Mesh 归位）与乐器目录（幂等；角色初始化已做，这里兜底）
        self._organize_body()
        self._organize_instrument()

        # 记录添加控件前 addons 目录及其子集合中的所有物体名称（仅本演奏者）
        self.pre_obj_names = []
        addons_collection = self._get_addons_collection()
        if addons_collection is None:
            print("[ERROR] 未找到角色 addons 目录，请先新建角色（初始化角色）。")
            return False
        collections_to_check = [addons_collection]
        for coll in addons_collection.children_recursive:
            collections_to_check.append(coll)
        for coll in collections_to_check:
            for obj in coll.objects:
                self.pre_obj_names.append(obj.name)

        # 添加控制器和记录器
        if not self.add_controllers():
            return False
        self.add_finger_pole_targets()
        self.add_ext_drivers()
        self.add_head_recorders()

        # 演奏者根 <缩写>_<名称>（挂接骨骼 / controller_root；乐器不挂根）
        self._organize_performer_root()
        # 旧文件可能残留“保留变换”式挂父级；重跑 Setup 时统一折回真局部值
        object_utils.normalize_parent_inverses(addons_collection)

        # 打印未使用的控件名称
        if self.pre_obj_names:
            print("\n未使用的控件:")
            for obj_name in self.pre_obj_names:
                print(f"  • {obj_name}")
        else:
            print("\n没有发现未使用的控件")
        return True

    # ── 演奏者结构与根 ───────────────────────────────────────

    def _get_performer_collection(self):
        """获取当前演奏者集合（仅后缀模式；角色未初始化返回 None）"""
        if not self.suffix:
            return None
        return performer_utils.get_performer(self.suffix)

    def _get_addons_collection(self):
        """获取本演奏者的 addons 目录。

        - 有后缀：只查找角色初始化时创建的 addons_<后缀>；找不到返回 None
        - 无后缀（兼容旧场景）：全局根下的 addons（找不到时按需创建）
        """
        if self.suffix:
            return performer_utils.find_addons_collection(self.suffix)
        return self.get_or_create_collection("addons")

    def _organize_body(self):
        """把目标骨骼和它的 Mesh 归位到 Body_<后缀>（仅后缀模式）"""
        if not self.suffix:
            return
        performer = self._get_performer_collection()
        if performer is None:
            return
        body_coll = performer_utils.get_or_create_collection(
            self.suffix, "Body", parent=performer.collection)
        skeleton = self.target_skeleton or performer.target_skeleton
        if skeleton is None:
            print("  • 未指定目标骨骼，跳过 Body 归位")
            return
        self.move_object_to_collection(skeleton, body_coll)
        for child in list(skeleton.children):
            if child.type == 'MESH':
                self.move_object_to_collection(child, body_coll)
                object_utils.parent_to(skeleton, child)
        print(f"  ✓ 骨骼 {skeleton.name} 及其 Mesh 已归位到 {body_coll.name}")

    def _organize_instrument(self):
        """把目标乐器物体归位到 Instruments_<后缀>（仅后缀模式）"""
        if not self.suffix:
            return
        inst = self.target_instrument
        if inst is None:
            return
        performer = self._get_performer_collection()
        if performer is None:
            return
        inst_coll = performer_utils.get_or_create_collection(
            self.suffix, "Instruments", parent=performer.collection)
        self.move_object_to_collection(inst, inst_coll)
        print(f"  ✓ 乐器 {inst.name} 已归位到 {inst_coll.name}")

    def _organize_performer_root(self):
        """创建演奏者根空物体 <乐器缩写>_<名称>，作为骨骼 / controller_root 的父级（仅后缀模式）

        钢琴固定不动：乐器（键盘）由用户手动绑定到 controller_root；不挂根。
        """
        if not self.suffix:
            return
        performer = self._get_performer_collection()
        if performer is None:
            return
        root_obj = performer_utils.get_or_create_performer_root(
            performer, performer.collection)

        # 子级：骨骼（body）与控制器根；乐器由用户手动绑定到 controller_root
        skeleton = self.target_skeleton or performer.target_skeleton
        self._parent_to(root_obj, skeleton)
        self._parent_to(root_obj, self.obj("controller_root"))
        print(
            f"  ✓ 演奏者根 {root_obj.name} 就绪（骨骼/controller_root 已挂到其下；乐器请手动绑定到 controller_root）")

    def _parent_to(self, parent_obj, child_obj):
        object_utils.parent_to(parent_obj, child_obj)

    def check_objects_status(self):
        """检查Blender场景中所有控制器的状态（仅当前演奏者命名空间）"""
        expected_objects = set()

        for controller_name in self.finger_controllers.values():
            expected_objects.add(self.obj_name(controller_name))
        for controller_name in self.hand_controllers.values():
            expected_objects.add(self.obj_name(controller_name))
        for controller_name in self.hand_pivots.values():
            expected_objects.add(self.obj_name(controller_name))
        for controller_name in self.elbow_controllers.values():
            expected_objects.add(self.obj_name(controller_name))
        for controller_name in self.ext_elbow_controllers.values():
            expected_objects.add(self.obj_name(controller_name))
        expected_objects.add(self.obj_name(self.pelvis_controller))
        for obj_name in self.key_board_positions.values():
            expected_objects.add(self.obj_name(obj_name))
        for obj_name in self.target_points.values():
            expected_objects.add(self.obj_name(obj_name))

        actual_objects = set()
        addons_collection = self._get_addons_collection()
        if addons_collection is None:
            print("[ERROR] 未找到角色 addons 目录，请先在「角色选择器」新建角色（初始化角色）。")
            return
        collections_to_check = [addons_collection]
        collections_to_check.extend(addons_collection.children_recursive)
        for coll in collections_to_check:
            for obj in coll.objects:
                actual_objects.add(obj.name)

        existing_objects = expected_objects.intersection(actual_objects)
        missing_objects = expected_objects.difference(actual_objects)
        unexpected_objects = actual_objects.difference(expected_objects)

        print("=" * 50)
        print("KeyRipple 对象状态报告")
        print("=" * 50)
        print(f"\n✓ 存在的对象: {len(existing_objects)}/{len(expected_objects)}")
        if existing_objects:
            for obj_name in sorted(existing_objects):
                print(f"    • {obj_name}")
        print(f"\n✗ 缺失的对象: {len(missing_objects)}")
        if missing_objects:
            for obj_name in sorted(missing_objects):
                print(f"    • {obj_name}")
        print(f"\n? 额外的对象: {len(unexpected_objects)}")
        if unexpected_objects:
            for obj_name in sorted(unexpected_objects)[:20]:
                print(f"    • {obj_name}")
            if len(unexpected_objects) > 20:
                print(f"    ... 还有 {len(unexpected_objects) - 20} 个对象")
        print("\n" + "=" * 50)
