# harp_glide/object_manager.py
"""HarpGlide 乐器模块 —— 对象管理（控件创建 + 弦位置标记 + 特殊约束）"""

import bpy  # type: ignore

from ..common import performer_utils
from ..common import object_utils
from ..common import ext_utils
from .config import HarpConfig


class HarpObjectManager(HarpConfig):
    """控件创建、弦位置标记、集合层级、演奏者组织"""

    # ── 公共集合辅助 ─────────────────────────────────────────────

    def _get_addons_collection(self):
        if self.suffix:
            return performer_utils.find_addons_collection(self.suffix)
        return object_utils.get_or_create_collection("addons")

    def _get_or_create_coll(self, short_name: str, parent):
        full = performer_utils.resolve(short_name, self.suffix)
        return object_utils.get_or_create_collection(full, parent)

    def _make(self, short: str, obj_type: str, coll, scale: float = 1.0):
        return object_utils.create_or_update_object(
            self.obj_name(short), obj_type, coll, scale=scale)

    def _parent(self, child_short: str, parent_short: str):
        child = self.obj(child_short)
        parent = self.obj(parent_short)
        object_utils.parent_to(parent, child)

    def _parent_obj(self, child_short: str, parent_obj):
        child = self.obj(child_short)
        object_utils.parent_to(parent_obj, child)

    # ── add_controllers ──────────────────────────────────────────

    def add_controllers(self) -> None:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        addons = self._get_addons_collection()
        if addons is None:
            print("[ERROR] 未找到 addons 目录，请先初始化角色。")
            return

        ctrl_coll = self._get_or_create_coll("Controllers", addons)
        root_coll = self._get_or_create_coll("controller_root", ctrl_coll)
        body_coll = self._get_or_create_coll("Body_Controllers", root_coll)
        hand_coll = self._get_or_create_coll("Hand_Controllers", root_coll)
        lh_coll = self._get_or_create_coll("Left_Hand", hand_coll)
        rh_coll = self._get_or_create_coll("Right_Hand", hand_coll)
        foot_coll = self._get_or_create_coll("Foot_Controllers", root_coll)
        pivot_coll = self._get_or_create_coll(
            "Harp_Pivot_Controllers", root_coll)
        tgt_coll = self._get_or_create_coll("Target_Controllers", ctrl_coll)

        # controller_root（空物体，固定乐器根）
        self._make("controller_root", "sphere", root_coll)

        # 身体控制器
        self._make("Head",         "cube", body_coll)
        self._make("Shoulder_Harp", "cube", body_coll)

        # 竖琴支点
        self._make("harp_pivot", "cube", pivot_coll)

        # 左手
        self._make("H_L",  "cube",   lh_coll)
        self._make("HP_L", "cube",   lh_coll)
        for s in self.left_finger_shorts:
            self._make(s, "sphere", lh_coll)
        # ext 辅助控件（0.7× 小方块，父级=H_L）
        for s in self.left_finger_shorts:
            self._make(f"ext_{s}", "cube", lh_coll, scale=0.7)
        # pole
        for s in self.left_finger_shorts:
            self._make(f"{s}_pole", "sphere", lh_coll)

        # 右手
        self._make("H_R",  "cube",   rh_coll)
        self._make("HP_R", "cube",   rh_coll)
        for s in self.right_finger_shorts:
            self._make(s, "sphere", rh_coll)
        for s in self.right_finger_shorts:
            self._make(f"ext_{s}", "cube", rh_coll, scale=0.7)
        for s in self.right_finger_shorts:
            self._make(f"{s}_pole", "sphere", rh_coll)

        # 脚部
        for short in self.foot_controllers.values():
            self._make(short, "cube", foot_coll)

        # 视线辅助（不挂 controller_root）
        self._make("Mid_Hand", "sphere",       tgt_coll)
        self._make("Look_At",  "single_arrow", tgt_coll)

        self._setup_hierarchy()
        print("✓ HarpGlide 控件已就绪")

    def _setup_hierarchy(self) -> None:
        """设置控件父子层级"""
        cr = self.obj("controller_root")
        # 手/脚/支点 → controller_root
        for short in ["H_L", "HP_L", "H_R", "HP_R",
                      "F_L", "FP_L", "F_R", "FP_R",
                      "harp_pivot"]:
            object_utils.parent_to(cr, self.obj(short))

        pivot = self.obj("harp_pivot")
        for short in ["Head", "Shoulder_Harp"]:
            object_utils.parent_to(pivot, self.obj(short))

        # 五指 → 手掌
        h_l = self.obj("H_L")
        h_r = self.obj("H_R")
        for s in self.left_finger_shorts:
            object_utils.parent_to(h_l, self.obj(s))
            object_utils.parent_to(h_l, self.obj(f"ext_{s}"))
        for s in self.right_finger_shorts:
            object_utils.parent_to(h_r, self.obj(s))
            object_utils.parent_to(h_r, self.obj(f"ext_{s}"))

        # pole → 对应 ext
        for s in self.left_finger_shorts + self.right_finger_shorts:
            ext = self.obj(f"ext_{s}")
            pole = self.obj(f"{s}_pole")
            object_utils.parent_to(ext, pole)

        # Shoulder_Harp → harp_pivot（覆盖 controller_root 父级）
        pivot = self.obj("harp_pivot")
        object_utils.parent_to(pivot, self.obj("Shoulder_Harp"))

        # Look_At → Mid_Hand
        object_utils.parent_to(self.obj("Mid_Hand"), self.obj("Look_At"))

    # ── add_string_markers ───────────────────────────────────────

    def add_string_markers(self, string_count: int,
                           double_string: bool = False) -> None:
        """创建弦位置标记（s{n}head / s{n}end），父级 = harp_pivot

        `double_string=True` 时额外创建 s0end_L —— 双排弦的左排基准点。
        左排与右排完全平行，只要这一个点就能推出整排左排弦的位置
        （Rust 端按 s0end → s0end_L 向量整体平移左手动画）。
        """
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        addons = self._get_addons_collection()
        if addons is None:
            print("[ERROR] 未找到 addons 目录，请先初始化角色。")
            return

        rec_coll = self._get_or_create_coll("Recorders", addons)
        str_pos_coll = self._get_or_create_coll("String_Positions", rec_coll)
        pivot = self.obj("harp_pivot")

        for n in range(string_count):
            for suffix_part in ("head", "end"):
                short = f"s{n}{suffix_part}"
                obj = object_utils.create_or_update_object(
                    self.obj_name(short), "sphere", str_pos_coll)
                # 已存在的不重置 location，只确保父级正确
                if pivot:
                    object_utils.parent_to(pivot, obj)

        marker_count = string_count * 2
        if double_string:
            left_row_obj = object_utils.create_or_update_object(
                self.obj_name("s0end_L"), "sphere", str_pos_coll)
            if pivot:
                object_utils.parent_to(pivot, left_row_obj)
            marker_count += 1

        print(f"✓ 弦位置标记已就绪：{string_count} 根弦（{marker_count} 个标记）")
        if double_string:
            print("  • 已启用双排弦：请给 s0end_L 摆到左排弦的 s0 弦尾位置")

    # ── _setup_special_controllers ───────────────────────────────

    def _setup_special_controllers(self) -> None:
        """ext driver（先清后建）+ Mid_Hand driver（先清后建）"""
        self._setup_ext_drivers()
        self._setup_mid_hand_driver()

    def _setup_ext_drivers(self) -> None:
        """ext 位置驱动（2 × 手指）+「+X 轴指向手掌」约束（先清后建，幂等）

        手指与 ext 都挂在同侧手掌下（手掌就是手指的父级）→ `ext = 2 × 手指`。
        """
        for hand in ("L", "R"):
            for finger in self.finger_bases:
                ext_utils.add_ext_driver(self, hand, finger, hand_is_parent=True)

    def add_head_recorders(self) -> None:
        """为左右手五指建立/更新挂在手掌 H_* 下的大关节记录器 head_*（幂等）。"""
        print("\n添加手指大关节 head_* 记录器...")
        ext_utils.add_finger_head_recorders(
            self, self.left_finger_shorts + self.right_finger_shorts)

    def _setup_mid_hand_driver(self) -> None:
        """Mid_Hand = (H_L + H_R) / 2（WORLD_SPACE），先清后建"""
        h_l = self.obj("H_L")
        h_r = self.obj("H_R")
        mid = self.obj("Mid_Hand")
        if not all([h_l, h_r, mid]):
            print("  ✗ 缺少 Mid_Hand driver 所需物体，跳过")
            return

        if mid.animation_data:
            for axis in range(3):
                fc = mid.animation_data.drivers.find("location", index=axis)
                if fc:
                    mid.animation_data.drivers.remove(fc)

        for axis_idx, axis_char in enumerate(["X", "Y", "Z"]):
            drv = mid.driver_add("location", axis_idx).driver
            drv.type = "SCRIPTED"

            v_l = drv.variables.new()
            v_l.name = f"hl_{axis_char.lower()}"
            v_l.type = "TRANSFORMS"
            v_l.targets[0].id = h_l
            v_l.targets[0].transform_type = f"LOC_{axis_char}"
            v_l.targets[0].transform_space = "WORLD_SPACE"

            v_r = drv.variables.new()
            v_r.name = f"hr_{axis_char.lower()}"
            v_r.type = "TRANSFORMS"
            v_r.targets[0].id = h_r
            v_r.targets[0].transform_type = f"LOC_{axis_char}"
            v_r.targets[0].transform_space = "WORLD_SPACE"

            drv.expression = f"(hl_{axis_char.lower()} + hr_{axis_char.lower()}) / 2.0"

    # ── setup_all_objects ────────────────────────────────────────

    def setup_all_objects(self, string_count: int = 47,
                          double_string: bool = False) -> bool:
        addons = self._get_addons_collection()
        if self.suffix and addons is None:
            print("[ERROR] 未找到角色 addons 目录，请先初始化角色。")
            return False

        self._organize_body()
        self._organize_instrument()
        self.add_controllers()
        self.add_string_markers(string_count, double_string)
        self._setup_special_controllers()
        self.add_head_recorders()
        self._organize_performer_root()
        # 旧文件可能残留“保留变换”式挂父级；重跑 Setup 时统一折回真局部值
        object_utils.normalize_parent_inverses(addons)
        return True

    # ── 演奏者结构组织（同 fret_dance） ─────────────────────────

    def _get_performer_collection(self):
        if not self.suffix:
            return None
        return performer_utils.get_performer(self.suffix)

    def _organize_body(self):
        if not self.suffix:
            return
        p = self._get_performer_collection()
        if p is None:
            return
        body_coll = performer_utils.get_or_create_collection(
            self.suffix, "Body", parent=p.collection)
        skeleton = self.target_skeleton or p.target_skeleton
        if skeleton is None:
            return
        object_utils.move_object_to_collection(skeleton, body_coll)
        for child in list(skeleton.children):
            if child.type == "MESH":
                object_utils.move_object_to_collection(child, body_coll)

    def _organize_instrument(self):
        if not self.suffix:
            return
        inst = self.target_instrument
        if inst is None:
            return
        p = self._get_performer_collection()
        if p is None:
            return
        inst_coll = performer_utils.get_or_create_collection(
            self.suffix, "Instruments", parent=p.collection)
        object_utils.move_object_to_collection(inst, inst_coll)

    def _organize_performer_root(self):
        if not self.suffix:
            return
        p = self._get_performer_collection()
        if p is None:
            return
        root_obj = performer_utils.get_or_create_performer_root(
            p, p.collection)
        skeleton = self.target_skeleton or p.target_skeleton
        object_utils.parent_to(root_obj, skeleton)
        object_utils.parent_to(root_obj, self.obj("controller_root"))
