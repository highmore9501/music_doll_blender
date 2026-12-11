"""按配置建重定向资产：每个动画源一套「目标 IK Rig + IK Retargeter」。

配置见同目录 config.example.json。脚本里没有任何工程专属路径，换项目只改配置。
幂等：同名资产复用，先清链、清 op 再重填，可以反复跑。

除了重定向链，还会给目标 IK Rig 补上源 rig 的 FullBodyIK（根骨、四肢 effector、各关节的
FullBodyIK bone settings），并把它接进 Retargeter 的 Run IK Rig op（含 Retarget IK Goals 子 op）。
没有 solver 的 IK Rig 在 UE 5.6+ 里是半成品：Run IK Rig op 无从执行，下游也没有 IK Goal 可用。

在 UE 里执行（投递器 / -run=pythonscript），结果写到 Saved/create_retarget_assets.json，
末尾的 result 里也有摘要。
"""
import json
import math
import os

import unreal

try:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    SCRIPT_DIR = None
CONFIG_PATH = os.environ.get("RETARGET_CONFIG") or os.path.join(SCRIPT_DIR or "", "config.json")
OUTPUT_NAME = "create_retarget_assets.json"

# 5.6+ 的 solver 是 UStruct（老的 UIKRigSolver 类已废弃），add_solver 收的是 UStruct 的完整路径。
SOLVER_TYPE_BY_CONTROLLER = {
    "IKRigFBIKController": "/Script/IKRig.IKRigFullBodyIKSolver",
    "IKRigLimbSolverController": "/Script/IKRig.IKRigLimbSolver",
    "IKRigPoleSolverController": "/Script/IKRig.IKRigPoleSolver",
    "IKRigStretchLimbSolverController": "/Script/IKRig.IKRigStretchLimbSolver",
}
FB_SOLVER_SETTINGS = ["iterations", "sub_iterations", "mass_multiplier", "allow_stretch",
                      "global_pull_chain_alpha", "max_angle", "over_relaxation"]
FB_GOAL_SETTINGS = ["chain_depth", "strength_alpha", "pull_chain_alpha", "pin_rotation"]
FB_BONE_FIELDS = ["rotation_stiffness", "position_stiffness",
                  "x", "min_x", "max_x", "y", "min_y", "max_y", "z", "min_z", "max_z",
                  "use_preferred_angles", "preferred_angles"]

# 与 UE「Auto Create IK」一致：根与锁骨加阻力，脚掌稍硬，肘/膝用 preferred angles 管弯曲方向。
STIFFNESS_ROOT = 0.95
STIFFNESS_CLAVICLE = 0.95
STIFFNESS_FOOT = 0.85
PREFERRED_ANGLE_DEGREES = 90.0
HINGE_CHAIN_WORDS = ("Arm", "Leg")

DEFAULT_FBIK = {
    "mode": "copy",                # copy | auto（调引擎 apply_auto_fbik）| off
    "solver_root": "skeleton",     # skeleton（retarget root 之上的骨架根）| pelvis | 具体骨名
    "limits": "copy",              # copy（照源 rig 的关节设置，轴按目标骨架重算）| hinge（只补肘/膝限位）| none（只加刚度）
    "root_behavior": "free",       # free（根骨不跟着跑）| pre-pull | pin
    "pull_alpha": 0.0,             # 求解器向 goal 拉整条链的力度；0 = 只拉链末端，不拽躯干
    "goals": "all",                # all（手+脚都建 goal）| legs（只建脚的）| arms | none
    "hinge_sign": "unified",       # unified（左右统一取左，跟源骨架同向）| side（每侧按自己几何算）| flip（整体取反）
    "retargeter_op": "disabled",   # disabled（与 UE 生成的重定向器一致，烘焙走纯 FK）| enabled（IK 参与烘焙，必须逐套验收）| untouched
}


# ---------------------------------------------------------------- 基础工具

def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def load_or_create(path, asset_class, factory):
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.load_asset(path), "reuse"
    package, name = path.rsplit("/", 1)
    asset = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, package, asset_class, factory)
    return asset, "created"


def get_field(settings, field):
    try:
        return settings.get_editor_property(field)
    except Exception:  # noqa: BLE001
        return getattr(settings, field, None)


def set_field(settings, field, value):
    try:
        settings.set_editor_property(field, value)
    except Exception:  # noqa: BLE001
        setattr(settings, field, value)


def vector_to_list(vector):
    return [round(vector.x, 3), round(vector.y, 3), round(vector.z, 3)]


def serialize_bone_setting(value):
    if isinstance(value, unreal.Vector):
        return vector_to_list(value)
    if isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def solver_type_name(solver_controller):
    return type(solver_controller).__name__


def find_solver(rig_controller, wanted_type):
    for index in range(rig_controller.get_num_solvers()):
        controller = rig_controller.get_solver_controller(index)
        if solver_type_name(controller) == wanted_type:
            return index, controller
    return None, None


def chain_bones_between(mesh, start_bone, end_bone):
    """从 end 沿父级走到 start，返回 [start, ..., end]；不成链返回 []。"""
    path = [end_bone]
    current = end_bone
    while current != start_bone:
        parent = str(mesh.get_bone_parent(unreal.Name(current)))
        if not parent or parent == "None" or parent in path:
            return []
        path.append(parent)
        current = parent
    return list(reversed(path))


def chain_bone_list(rig_controller, mesh, chain_name):
    start = str(rig_controller.get_retarget_chain_start_bone(unreal.Name(chain_name)))
    end = str(rig_controller.get_retarget_chain_end_bone(unreal.Name(chain_name)))
    return chain_bones_between(mesh, start, end)


def skeleton_root_bone(mesh, retarget_root):
    root = retarget_root
    for _ in range(64):
        parent = str(mesh.get_bone_parent(unreal.Name(root)))
        if not parent or parent == "None":
            break
        root = parent
    return root


def resolve_solver_root(mesh, retarget_root, mode):
    if mode in (None, "skeleton"):
        return skeleton_root_bone(mesh, retarget_root)
    if mode == "pelvis":
        return retarget_root
    return str(mode)


def set_solver_root(rig_controller, root_bone, solver_index):
    """set_root_bone 在 5.6 起改名为 set_start_bone，两个都试。"""
    for method_name in ("set_start_bone", "set_root_bone"):
        method = getattr(rig_controller, method_name, None)
        if method is None:
            continue
        try:
            if method(unreal.Name(root_bone), solver_index):
                return True
        except TypeError:
            continue
    return False


# ---------------------------------------------------------------- 读源 rig 的 FullBodyIK

def read_source_fbik(source_rig):
    info = {"found": False}
    if source_rig is None:
        return info
    controller = unreal.IKRigController.get_controller(source_rig)
    solver_index, solver_controller = find_solver(controller, "IKRigFBIKController")
    if solver_controller is None:
        return info
    mesh = controller.get_skeletal_mesh()
    settings = solver_controller.get_solver_settings()
    solver = {"root_bone": str(get_field(settings, "root_bone")),
              "settings": {field: get_field(settings, field) for field in FB_SOLVER_SETTINGS}}

    chain_of_goal = {}
    for chain in controller.get_retarget_chains():
        chain_name = str(chain.get_editor_property("chain_name"))
        goal_name = str(controller.get_retarget_chain_goal(chain_name))
        if goal_name and goal_name != "None":
            chain_of_goal[goal_name] = chain_name
    goals = []
    for goal in controller.get_all_goals():
        goal_name = str(get_field(goal, "goal_name"))
        goal_settings = solver_controller.get_goal_settings(unreal.Name(goal_name))
        goals.append({"goal": goal_name,
                      "bone": str(get_field(goal, "bone_name")),
                      "chain": chain_of_goal.get(goal_name),
                      "settings": {field: get_field(goal_settings, field) for field in FB_GOAL_SETTINGS}
                      if goal_settings is not None else {}})

    bones = []
    skeleton = mesh.get_editor_property("skeleton")
    for bone_name in [str(name) for name in skeleton.get_reference_pose().get_bone_names()]:
        bone_settings = solver_controller.get_bone_settings(unreal.Name(bone_name))
        if bone_settings is None:
            continue
        row = {"bone": bone_name, "chain": None, "depth": None}
        for field in FB_BONE_FIELDS:
            row[field] = get_field(bone_settings, field)
        bones.append(row)
    # 记录每根骨落在哪条链、链内第几根，供映射用
    chains = {}
    for chain in controller.get_retarget_chains():
        chain_name = str(chain.get_editor_property("chain_name"))
        chains[chain_name] = chain_bone_list(controller, mesh, chain_name)
        for depth, bone_name in enumerate(chains[chain_name]):
            for row in bones:
                if row["bone"] == bone_name and row["chain"] is None:
                    row["chain"] = chain_name
                    row["depth"] = depth
    return {"found": True, "mesh": mesh, "solver": solver, "goals": goals, "bones": bones, "chains": chains}


def locked_axes(row):
    return [axis for axis in ("x", "y", "z") if "FREE" not in str(row.get(axis))]


def preferred_magnitude(row):
    values = row.get("preferred_angles")
    if values is None:
        return 0.0
    numbers = [values.x, values.y, values.z] if hasattr(values, "x") else list(values)
    return max(abs(float(number)) for number in numbers)


def has_meaningful_bone_settings(row):
    if row.get("rotation_stiffness") or row.get("position_stiffness") or row.get("use_preferred_angles"):
        return True
    for axis in ("x", "y", "z"):
        if "FREE" not in str(row.get(axis)):
            return True
    return False


# ---------------------------------------------------------------- 建目标 rig 的 FullBodyIK

def find_hinge(rig_controller, mesh, chain_name, joint_index=1):
    """按目标 rig 自己的 retarget pose 求某个关节（默认链上第 2 根骨）的弯曲轴。

    只照抄源 rig 的轴不行：Mannequin 的肘膝都绕 Z 弯，MMD 的膝绕 X 弯，锁错轴等于把关节焊死。
    算法：上段方向 × 下段方向 = 弯曲轴（世界空间），再转到该骨的局部空间取主轴。

    注意：这里算出的「符号」只能说明重定向姿势往哪边弯，不能直接当 preferred angle 的符号用
    （左右两侧常常相反，而同一副骨架的关节朝向通常同向）。符号由 unify_hinge_signs 统一。
    """
    bones = chain_bone_list(rig_controller, mesh, chain_name)
    if len(bones) < 3 or joint_index < 1 or joint_index + 1 >= len(bones):
        return {"chain": chain_name, "joint": joint_index, "error": "这个位置没有可用的铰链"}
    first = rig_controller.get_ref_pose_transform_of_bone(unreal.Name(bones[joint_index - 1])).translation
    middle = rig_controller.get_ref_pose_transform_of_bone(unreal.Name(bones[joint_index])).translation
    last = rig_controller.get_ref_pose_transform_of_bone(unreal.Name(bones[joint_index + 1])).translation
    upper = unreal.Vector(middle.x - first.x, middle.y - first.y, middle.z - first.z)
    lower = unreal.Vector(last.x - middle.x, last.y - middle.y, last.z - middle.z)
    axis = unreal.Vector(upper.y * lower.z - upper.z * lower.y,
                         upper.z * lower.x - upper.x * lower.z,
                         upper.x * lower.y - upper.y * lower.x)
    length = math.sqrt(axis.x ** 2 + axis.y ** 2 + axis.z ** 2)
    if length < 1e-4:
        return {"chain": chain_name, "joint": joint_index, "hinge_bone": bones[joint_index],
                "error": "重定向姿势里这条链是直的，求不出弯曲轴"}
    axis = unreal.Vector(axis.x / length, axis.y / length, axis.z / length)
    rotation = rig_controller.get_ref_pose_transform_of_bone(unreal.Name(bones[joint_index])).rotation
    local = rotation.unrotate_vector(axis)
    components = {"x": local.x, "y": local.y, "z": local.z}
    hinge_axis = max(components, key=lambda key: abs(components[key]))
    return {"chain": chain_name, "joint": joint_index, "hinge_bone": bones[joint_index],
            "axis_local": {key: round(value, 3) for key, value in components.items()},
            "hinge_axis": hinge_axis, "sign": 1 if components[hinge_axis] >= 0 else -1}


def preferred_angle_vector(axis, sign, magnitude=PREFERRED_ANGLE_DEGREES):
    degrees = float(magnitude) * sign
    if axis == "x":
        return unreal.Vector(degrees, 0.0, 0.0)
    if axis == "y":
        return unreal.Vector(0.0, degrees, 0.0)
    return unreal.Vector(0.0, 0.0, degrees)


def hinge_type_of(chain_name):
    if "Arm" in chain_name:
        return "Arm"
    if "Leg" in chain_name:
        return "Leg"
    return None


def unify_hinge_signs(hinge_rows, info):
    """左右肘/膝的 preferred angle 符号必须一致。

    这条是实测踩出来的：从重定向姿势算出来的符号，右肘和左肘会相反；照它写下去，
    右肘会被 preferred angle 拽着往反方向弯，重定向结果直接从 5° 崩到 61°。
    同一副骨架的左右骨朝向并不总是镜像的（MMD 关节普遍同向），所以按「同类关节取同一个符号」，
    优先用带 Left 的那一侧定符号。
    """
    groups = {}
    for hinge in hinge_rows:
        if hinge.get("error") or not hinge.get("hinge_bone"):
            continue
        hinge_kind = hinge_type_of(hinge["chain"])
        if hinge_kind is None:
            continue
        groups.setdefault(hinge_kind, []).append(hinge)
    for hinge_kind, rows in groups.items():
        reference = next((row for row in rows if "Left" in row["chain"]), rows[0])
        sign = reference["sign"]
        for row in rows:
            row["sign"] = sign
        info.setdefault("hinge_sign_source", {})[hinge_kind] = reference["chain"]


def clear_bone_settings(rig_controller, solver_controller, solver_index, mesh):
    """清掉 solver 里已有的关节设置（solver 创建时会自动给所有骨加默认设置）。"""
    skeleton = mesh.get_editor_property("skeleton")
    removed = 0
    for bone_name in skeleton.get_reference_pose().get_bone_names():
        if solver_controller.get_bone_settings(bone_name) is None:
            continue
        if rig_controller.remove_bone_setting(bone_name, solver_index):
            removed += 1
    return removed


def apply_bone_settings(rig_controller, solver_controller, solver_index, bone_name, values):
    # 已有设置的骨 add_bone_setting 会返回 False，但设置本身还在，照样往下写
    rig_controller.add_bone_setting(unreal.Name(bone_name), solver_index)
    bone_settings = solver_controller.get_bone_settings(unreal.Name(bone_name))
    if bone_settings is None:
        return False
    for field, value in values.items():
        set_field(bone_settings, field, value)
    solver_controller.set_bone_settings(unreal.Name(bone_name), bone_settings)
    return True


def map_chain_depth(source_depth, source_length, target_length):
    """把源链上的第几根骨映射到目标链上的第几根骨（按链内相对位置，不按绝对序号）。

    两条链骨数不同时（源 4 根、目标 3 根），肘/膝这种「关节」仍然落在目标链的同一个相对位置。
    源链只有 1 根骨（锁骨常见）时，映射到目标链的最后一根——那才是承重的那根。
    """
    if target_length <= 0:
        return None
    if source_length <= 1:
        return target_length - 1
    fraction = float(source_depth) / float(source_length - 1)
    return max(0, min(target_length - 1, int(round(fraction * (target_length - 1)))))


def is_hinge_joint(row, target_length, depth_index):
    """这个位置该不该写单轴限位。

    只有链「中间」的关节才是铰链（肘、膝）：第 0 根是肩/髋，末端是手/脚，它们都要能自由转。
    源 rig 用两种方式表达「这是铰链」：锁两轴留一轴（mixamo 源），或者只给一个 90° 的
    preferred angle（人偶源）。两种都算，轴一律按目标骨架自己算。
    """
    if depth_index is None or depth_index < 1 or depth_index > target_length - 2:
        return False
    if len(locked_axes(row)) == 2:
        return True
    return preferred_magnitude(row) > 0.0


def copy_source_chain_settings(rig_controller, mesh, info, source, target_chains, applied, hinge_rows):
    """把源 rig 每条链上的关节设置搬到目标链的同位置骨上。

    搬的三样东西：
    - 刚度（rotation / position stiffness）——照数值搬；
    - 单轴限位（两个轴锁死、一个轴自由）——**轴不照搬**：源骨架的肘膝绕哪个轴弯，跟目标骨架无关，
      按目标 rig 自己的 retarget pose 重新算（find_hinge），否则等于把关节焊死；
    - preferred angle 的**角度大小**照搬（一般 90°），符号左右统一（见 unify_hinge_signs）。
    """
    source_rows_by_chain = {}
    for row in source["bones"]:
        if row["chain"] is None or row["depth"] is None:
            continue
        if not has_meaningful_bone_settings(row):
            continue
        source_rows_by_chain.setdefault(row["chain"], []).append(row)

    copied = []
    for chain_name, rows in source_rows_by_chain.items():
        if chain_name not in target_chains:
            info.setdefault("skipped_bones", []).append(
                {"chain": chain_name, "reason": "目标 rig 没有这条链"})
            continue
        target_bones = chain_bone_list(rig_controller, mesh, chain_name)
        source_bones = (source.get("chains") or {}).get(chain_name) or []
        if not target_bones:
            continue
        for row in rows:
            depth_index = map_chain_depth(row["depth"], len(source_bones), len(target_bones))
            if depth_index is None:
                continue
            target_bone = target_bones[depth_index]
            values = {}
            if row.get("rotation_stiffness"):
                values["rotation_stiffness"] = row["rotation_stiffness"]
            if row.get("position_stiffness"):
                values["position_stiffness"] = row["position_stiffness"]
            applied.setdefault(target_bone, {}).update(values)

            if is_hinge_joint(row, len(target_bones), depth_index):
                hinge = find_hinge(rig_controller, mesh, chain_name, depth_index)
                hinge["source_bone"] = row["bone"]
                hinge["magnitude"] = preferred_magnitude(row) or PREFERRED_ANGLE_DEGREES
                hinge_rows.append(hinge)
                info.setdefault("hinges", []).append(hinge)
            copied.append({"source_bone": row["bone"], "target_bone": target_bone,
                           "depth": [row["depth"], depth_index], "locked": locked_axes(row)})
    info["copied_bone_settings"] = copied
    return copied


def build_fbik(rig_controller, mesh, character, source_rig, options):
    """给目标 IK Rig 补 FullBodyIK：goal + solver + 每根骨的设置。返回报告。"""
    source = read_source_fbik(source_rig)
    info = {"mode": options["mode"], "source_has_fbik": source["found"]}

    if options["mode"] == "auto":
        created = bool(rig_controller.apply_auto_fbik())
        info["apply_auto_fbik"] = created
        if created:
            info["solver_action"] = "apply_auto_fbik"
            info["bone_settings_count"] = len(rig_controller.get_all_goals())
            return info

    # ---- goals：源 rig 有就沿用名字，没有就按臂/腿链的末端骨自己造
    existing_goals = {str(goal.get_editor_property("goal_name")) for goal in rig_controller.get_all_goals()}
    target_chains = [str(chain.get_editor_property("chain_name")) for chain in rig_controller.get_retarget_chains()]
    goal_mode = options.get("goals", "all")
    goal_words = {"all": ("Arm", "Leg"), "legs": ("Leg",), "arms": ("Arm",), "none": ()}[goal_mode]
    if source["found"] and source["goals"]:
        goal_specs = [{"goal": goal["goal"], "chain": goal["chain"], "settings": goal["settings"]}
                      for goal in source["goals"]]
    else:
        goal_specs = []
        for chain_name in target_chains:
            if not any(word in chain_name for word in goal_words):
                continue
            end_bone = str(rig_controller.get_retarget_chain_end_bone(unreal.Name(chain_name)))
            goal_specs.append({"goal": end_bone + "_Goal", "chain": chain_name, "settings": {}})
    if goal_words != ("Arm", "Leg"):
        filtered = []
        for spec in goal_specs:
            chain_name = spec.get("chain") or ""
            if any(word in chain_name for word in goal_words) or not goal_words:
                filtered.append(spec)
        goal_specs = filtered

    goal_rows = []
    for spec in goal_specs:
        chain_name = spec["chain"]
        if not chain_name or chain_name not in target_chains:
            info.setdefault("skipped_goals", []).append(
                {"goal": spec["goal"], "reason": "目标 rig 没有链 %s" % chain_name})
            continue
        end_bone = str(rig_controller.get_retarget_chain_end_bone(unreal.Name(chain_name)))
        if spec["goal"] not in existing_goals:
            rig_controller.add_new_goal(unreal.Name(spec["goal"]), unreal.Name(end_bone))
        rig_controller.set_retarget_chain_goal(unreal.Name(chain_name), unreal.Name(spec["goal"]))
        goal_rows.append({"goal": spec["goal"], "chain": chain_name, "bone": end_bone,
                          "source_settings": spec["settings"]})
    info["goals"] = goal_rows

    # ---- solver
    solver_index, solver_controller = find_solver(rig_controller, "IKRigFBIKController")
    if solver_controller is None:
        solver_index = rig_controller.add_solver(SOLVER_TYPE_BY_CONTROLLER["IKRigFBIKController"])
        solver_controller = rig_controller.get_solver_controller(solver_index)
        info["solver_action"] = "created"
    else:
        info["solver_action"] = "reuse"
    info["solver_index"] = solver_index
    info["solver_class"] = solver_type_name(solver_controller)

    root_bone = resolve_solver_root(mesh, character["retarget_root"], options.get("solver_root"))
    info["solver_root"] = root_bone
    info["solver_root_set"] = set_solver_root(rig_controller, root_bone, solver_index)

    settings = unreal.IKRigFBIKSettings()
    settings.iterations = 20
    settings.mass_multiplier = 1.0
    settings.global_pull_chain_alpha = 1.0
    settings.max_angle = 30.0
    settings.over_relaxation = 1.3
    # 源 rig 的 root 骨不是目标骨架的骨，root_behavior 也照抄的话容易让整个人被拖着走，
    # 所以只有标量设置跟源 rig 走，root_behavior 用配置里的（默认 PrePull）。
    if source["found"]:
        for field in FB_SOLVER_SETTINGS:
            value = source["solver"]["settings"].get(field)
            if value is not None:
                set_field(settings, field, value)
    # 拉链力度单独可配：源 rig 的 pull 是按它自己骨架调的，换到目标骨架常常把躯干一起拽歪
    if options.get("pull_alpha") is not None:
        set_field(settings, "global_pull_chain_alpha", float(options["pull_alpha"]))
    set_field(settings, "root_behavior", {
        "pre-pull": unreal.PBIKRootBehavior.PRE_PULL,
        "pin": unreal.PBIKRootBehavior.PIN_TO_INPUT,
        "free": unreal.PBIKRootBehavior.FREE,
    }[options.get("root_behavior", "pre-pull")])
    solver_controller.set_solver_settings(settings)
    info["solver_settings"] = {field: str(get_field(settings, field)) for field in FB_SOLVER_SETTINGS}
    info["solver_settings"]["root_behavior"] = str(get_field(settings, "root_behavior"))

    for row in goal_rows:
        row["connected"] = rig_controller.connect_goal_to_solver(unreal.Name(row["goal"]), solver_index)
        if row["source_settings"]:
            goal_settings = solver_controller.get_goal_settings(unreal.Name(row["goal"]))
            if goal_settings is not None:
                for field, value in row["source_settings"].items():
                    set_field(goal_settings, field, value)
                solver_controller.set_goal_settings(unreal.Name(row["goal"]), goal_settings)
                row["goal_settings_copied"] = True
        row.pop("source_settings", None)

    # ---- 每根骨的设置
    # solver 一建好就会给每根骨自动加一条默认设置；改配置重跑时旧值不会自己消失，先清干净。
    info["bone_settings_cleared"] = clear_bone_settings(rig_controller, solver_controller, solver_index, mesh)

    applied = {}
    hinge_rows = []

    # ---- 1) 照抄源 rig 每条链上的关节设置（按「链内相对位置」对齐，不按骨名）
    if options["limits"] == "copy" and source["found"]:
        copy_source_chain_settings(rig_controller, mesh, info, source, target_chains, applied, hinge_rows)

    # ---- 2) 兜底刚度：源 rig 没覆盖到的位置也要有（根、锁骨末端、脚掌末端）
    applied.setdefault(root_bone, {})["rotation_stiffness"] = STIFFNESS_ROOT
    for chain_name in target_chains:
        end_bone = str(rig_controller.get_retarget_chain_end_bone(unreal.Name(chain_name)))
        if "Clavicle" in chain_name:
            applied.setdefault(end_bone, {}).setdefault("rotation_stiffness", STIFFNESS_CLAVICLE)
        elif "Leg" in chain_name:
            applied.setdefault(end_bone, {}).setdefault("rotation_stiffness", STIFFNESS_FOOT)

    # ---- 3) limits: "hinge" 时源 rig 没给限位的关节也补上（按目标骨架自己的弯曲轴）
    if options["limits"] == "hinge":
        for chain_name in target_chains:
            if not any(word in chain_name for word in HINGE_CHAIN_WORDS):
                continue
            hinge = find_hinge(rig_controller, mesh, chain_name)
            if any(row.get("hinge_bone") == hinge.get("hinge_bone") for row in hinge_rows):
                continue
            hinge_rows.append(hinge)
            info.setdefault("hinges", []).append(hinge)

    if options.get("hinge_sign", "side") == "unified":
        unify_hinge_signs(hinge_rows, info)
    elif options.get("hinge_sign") == "flip":
        for hinge in hinge_rows:
            if hinge.get("hinge_bone") and not hinge.get("error"):
                hinge["sign"] = -hinge["sign"]
    for hinge in hinge_rows:
        if not hinge.get("hinge_bone") or hinge.get("error"):
            continue
        values = {axis: (unreal.PBIKLimitType.FREE if axis == hinge["hinge_axis"]
                         else unreal.PBIKLimitType.LOCKED) for axis in ("x", "y", "z")}
        values["use_preferred_angles"] = True
        values["preferred_angles"] = preferred_angle_vector(
            hinge["hinge_axis"], hinge["sign"], hinge.get("magnitude") or PREFERRED_ANGLE_DEGREES)
        applied.setdefault(hinge["hinge_bone"], {}).update(values)

    failed = []
    for bone_name, values in applied.items():
        if not apply_bone_settings(rig_controller, solver_controller, solver_index, bone_name, values):
            failed.append(bone_name)
    info["bone_settings_count"] = len(applied) - len(failed)
    info["bone_settings_failed"] = failed
    info["bone_settings"] = {
        bone_name: {field: serialize_bone_setting(value) for field, value in values.items()}
        for bone_name, values in list(applied.items())[:40]
    }
    return info


# ---------------------------------------------------------------- Retargeter 接线

def wire_ik_ops(rtg_controller, options, info):
    """把目标 rig 的 IK 接进 op 栈：Retarget IK Goals 子 op + Run IK Rig op 的启用状态。"""
    op_rows = {index: (str(rtg_controller.get_op_name(index)),
                       type(rtg_controller.get_op_controller(index)).__name__)
               for index in range(rtg_controller.get_num_retarget_ops())}
    run_index = next((index for index, (_, cls) in op_rows.items()
                      if cls == "IKRetargetRunIKRigController"), None)
    goal_index = next((index for index, (_, cls) in op_rows.items()
                       if cls == "IKRetargetIKChainsController"), None)
    if run_index is None:
        info["wired"] = False
        info["wired_error"] = "op 栈里没有 Run IK Rig op"
        return info
    run_name = op_rows[run_index][0]
    if goal_index is None:
        goal_index = rtg_controller.add_retarget_op("/Script/IKRig.IKRetargetIKChainsOp")
        goal_name = rtg_controller.get_op_name(goal_index)
        info["goal_op_created"] = str(goal_name)
        info["goal_op_parented"] = rtg_controller.set_parent_op_by_name(goal_name, unreal.Name(run_name))
        # 新 op 会插到 Run IK Rig 前面，序号变了，按名字重新找一遍
        run_index = rtg_controller.get_index_of_op_by_name(unreal.Name(run_name))
        goal_index = rtg_controller.get_index_of_op_by_name(unreal.Name(str(goal_name)))
    else:
        info["goal_op_created"] = None
        info["goal_op_parented"] = True

    run_settings = rtg_controller.get_op_controller(run_index).get_settings()
    info["run_ik_chains"] = [str(chain.target_chain_name) for chain in run_settings.chains]
    info["ik_rig_asset"] = str(run_settings.ik_rig_asset) if run_settings.ik_rig_asset else None
    goal_settings = rtg_controller.get_op_controller(goal_index).get_settings()
    info["ik_goals_chains"] = [str(chain.target_chain_name) for chain in goal_settings.chains_to_retarget]
    mode = options.get("retargeter_op", "disabled")
    if mode in ("enabled", "disabled"):
        rtg_controller.set_retarget_op_enabled(run_index, mode == "enabled")
    info["retargeter_op"] = {
        "mode": mode,
        "run_ik_enabled": rtg_controller.get_retarget_op_enabled(run_index),
        "goal_op_name": str(rtg_controller.get_op_name(goal_index)),
    }
    info["wired"] = bool(info["run_ik_chains"])
    return info


# ---------------------------------------------------------------- 主流程

def build_set(config, character, mesh, source_config):
    package = character["package"]
    suffix = "_" + source_config["name"]
    character_name = package.rsplit("/", 1)[-1]
    rig_path = f"{package}/IK_{character_name}{suffix}"
    rtg_path = f"{package}/RTG_{character_name}{suffix}"
    info = {"rig": rig_path, "retargeter": rtg_path, "source_rig": source_config["source_rig"]}

    source_rig = unreal.load_asset(source_config["source_rig"])
    if source_rig is None:
        info["error"] = "找不到源 IK Rig：" + source_config["source_rig"]
        return info

    rig, info["rig_action"] = load_or_create(rig_path, unreal.IKRigDefinition, unreal.IKRigDefinitionFactory())
    controller = unreal.IKRigController.get_controller(rig)
    controller.set_skeletal_mesh(mesh)
    controller.set_retarget_root(character["retarget_root"])
    for chain in list(controller.get_retarget_chains()):
        controller.remove_retarget_chain(str(chain.get_editor_property("chain_name")))
    for chain_name, start_bone, end_bone in source_config["chains"]:
        controller.add_retarget_chain(chain_name, start_bone, end_bone, "")
    info["chain_count"] = len(controller.get_retarget_chains())
    info["expected_chains"] = len(source_config["chains"])

    fbik_options = dict(DEFAULT_FBIK)
    fbik_options.update(config.get("fbik") or {})
    if fbik_options["mode"] != "off":
        info["fbik"] = build_fbik(controller, mesh, character, source_rig, fbik_options)
        unreal.EditorAssetLibrary.save_asset(rig_path)
    else:
        info["fbik"] = {"mode": "off"}

    retargeter, info["retargeter_action"] = load_or_create(rtg_path, unreal.IKRetargeter, unreal.IKRetargetFactory())
    rtg_controller = unreal.IKRetargeterController.get_controller(retargeter)
    rtg_controller.set_ik_rig(unreal.RetargetSourceOrTarget.SOURCE, source_rig)
    rtg_controller.set_ik_rig(unreal.RetargetSourceOrTarget.TARGET, rig)
    # add_default_ops 不幂等，已有 op 会再追加一套，先清空（参数是序号）
    while rtg_controller.get_num_retarget_ops() > 0:
        rtg_controller.remove_retarget_op(0)
    rtg_controller.add_default_ops()
    # 生成的 Root Motion op 里 Target Root 保持 None：这套资产不搬根运动，
    # 填了目标根骨会把位移传给没参与重定向的子骨（裙摆/飘带/配件骨）。见 SKILL.md 同名小节。
    if info["fbik"]["mode"] != "off":
        info["fbik"] = wire_ik_ops(rtg_controller, fbik_options, info["fbik"])
    rtg_controller.auto_map_chains(unreal.AutoMapChainType.CLEAR, True)
    rtg_controller.auto_map_chains(unreal.AutoMapChainType.EXACT, True)
    info["mapping"] = {
        str(chain.get_editor_property("chain_name")): str(
            rtg_controller.get_source_chain(str(chain.get_editor_property("chain_name"))))
        for chain in controller.get_retarget_chains()
    }
    info["unmapped"] = [name for name, source in info["mapping"].items() if source in ("None", "")]
    info["op_names"] = [str(rtg_controller.get_op_name(index))
                        for index in range(rtg_controller.get_num_retarget_ops())]
    try:
        if str(fbik_options.get("align", "auto")) == "skip":
            info["aligned"] = "skipped"
        else:
            rtg_controller.auto_align_all_bones(unreal.RetargetSourceOrTarget.TARGET,
                                                unreal.RetargetAutoAlignMethod.CHAIN_TO_CHAIN)
            info["aligned"] = True
    except Exception as exc:  # noqa: BLE001
        info["aligned"] = "error: %s" % exc
    unreal.EditorAssetLibrary.save_asset(rtg_path)
    return info


def main():
    config = load_config()
    character = config["character"]
    report = {"config": CONFIG_PATH, "character": character["package"], "sets": {}}

    mesh = unreal.load_asset(character["mesh"])
    if mesh is None:
        report["error"] = "找不到目标网格：" + character["mesh"]
        return report
    if character.get("output_folder"):
        unreal.EditorAssetLibrary.make_directory(character["output_folder"])

    for source_config in config["sets"]:
        report["sets"][source_config["name"]] = build_set(config, character, mesh, source_config)
    return report


# 被批量脚本 import 时（例如一次跑几十个角色）只取函数，不执行 main。
if not os.environ.get("RETARGET_IMPORT_ONLY"):
    result = main()
    out_path = unreal.Paths.combine([unreal.Paths.project_saved_dir(), OUTPUT_NAME])
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False, default=str)
    unreal.log("CREATE RETARGET DONE " + out_path)
