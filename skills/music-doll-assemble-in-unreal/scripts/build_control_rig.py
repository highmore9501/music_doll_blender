"""第 9–10 步（重写）：把控制图从同类乐手搬过来，然后**按 rig.json 逐条复现**，不是只换骨骼名。

    MODE = "copy"      只搬图表（源 rig → 目标 rig），不解释内容
    MODE = "reconcile" 按 rig.json 校正：IK 链长/链骨、分轴复制旋转的权重、去掉目标没有的骨
    MODE = "all"       先 copy 再 reconcile
    MODE = "verify"    只读：把「Blender 有的约束」和「Unreal 图里的节点」逐条对账

为什么要分 copy / reconcile 两步：导入节点后要重新取 controller、折叠图才登记好。
为什么要 reconcile：别的乐手的图表里记的是**他的**链长、极向量和旋转权重；
直接改骨骼名会把「他的参数」留在你的人物身上——IK 解出来是错的，手腕/手臂的扭转分配也不对。
"""

import json
import os
import re

import unreal

# ============================== CONFIG ==============================
MODE = "all"

PACKAGE_DIR = r"D:\kr_import\mia_fbx_20261129"
RIG_SPEC_PATH = os.path.join(PACKAGE_DIR, "rig.json")

SOURCE_PERFORMER_RIG = "/Game/MyCharacters/夜兰/夜兰_drummer_CtrlRig"
TARGET_PERFORMER_RIG = "/Game/MyCharacters/米娅鼓手/米娅_Drummer_CtrlRig"
SOURCE_KIT_RIG = "/Game/MusicInstructment/夜兰drumkit/夜兰_drumkit_CtrlRig"
TARGET_KIT_RIG = "/Game/MusicInstructment/米娅_drumkit/米娅_DrumKit_CtrlRig"

# 换乐器/换乐手时不用改这个文件：把要覆盖的键写进 JSON，用环境变量指过去。
# 支持覆盖 MODE / PACKAGE_DIR / SOURCE_PERFORMER_RIG / TARGET_PERFORMER_RIG /
# SOURCE_KIT_RIG / TARGET_KIT_RIG / MISSING_BONES / INSTRUMENT_CHANNEL_MODE。
CONFIG_OVERRIDE = os.environ.get("MD_BUILD_RIG_CONFIG")
if CONFIG_OVERRIDE and os.path.exists(CONFIG_OVERRIDE):
    with open(CONFIG_OVERRIDE, "r", encoding="utf-8") as handle:
        for key, value in json.load(handle).items():
            globals()[key] = value
    # rig.json 跟着导出包走：覆盖了 PACKAGE_DIR 就得重新拼一次路径，
    # 否则会拿上一个乐器（比如鼓手）的 rig.json 去校正提琴的链。
    RIG_SPEC_PATH = os.path.join(PACKAGE_DIR, "rig.json")

# 乐器 rig 的通道清单口径：beat = 只取 *_beat（鼓组）；all = 除根控件外的全部
# （提琴的 s0fret1… 这类）；keep = 不动。
INSTRUMENT_CHANNEL_MODE = globals().get("INSTRUMENT_CHANNEL_MODE", "beat")
MISSING_BONES = globals().get("MISSING_BONES", ["stick_L", "stick_R"])
# 源乐手的图表可能比目标多几条 CopyRotation（比如琴有左手捩3/2，米娅的 rig.json
# 里没有）。True 时把 rig.json 里没有的目标节点删掉，避免留着别人的权重。
PRUNE_EXTRA_TWIST = globals().get("PRUNE_EXTRA_TWIST", False)

# ====================================================================

library = unreal.EditorAssetLibrary

COPY_ROTATION_STRUCT = "/Script/MusicDollCommon.RigUnit_CopyRotation"
KIT_CHANNEL_PIN_TITLE = "常量 RigElementKey"

report = {"mode": MODE, "steps": {}}


def step(name, payload):
    report["steps"][name] = payload


def load_spec():
    with open(RIG_SPEC_PATH, "r", encoding="utf-8") as handle:
        return json.load(handle)


def strip_control_suffix(name, performer):
    suffix = "_" + (performer or "")
    if name.endswith(suffix):
        return name[:-len(suffix)]
    return name


def walk_pins(pin_list):
    for pin in pin_list:
        yield pin
        try:
            sub_pins = pin.get_sub_pins()
        except Exception:
            sub_pins = []
        for sub_pin in walk_pins(sub_pins):
            yield sub_pin


def pin_default(node, pin_name):
    for pin in node.get_pins():
        if str(pin.get_name()) == pin_name:
            try:
                return str(pin.get_default_value())
            except Exception:
                return None
    return None


def set_pin(node, pin_name, value, controller, results, note):
    for pin in node.get_pins():
        if str(pin.get_name()) != pin_name:
            continue
        path = str(pin.get_pin_path())
        try:
            controller.set_pin_default_value(path, value)
            results.append(f"{note}: {pin_name} = {value[:60]}")
            return True
        except Exception as error:
            results.append(f"{note}: {pin_name} 失败 {str(error)[:120]}")
            return False
    results.append(f"{note}: 找不到引脚 {pin_name}")
    return False


def element_key(kind, name):
    return '(Type=%s,Name="%s")' % (kind, name)


def parse_element_key(value):
    if not value:
        return None, None
    kind = None
    for candidate in ("Bone", "Control"):
        if "(Type=%s" % candidate in value and 'Name="' in value:
            kind = candidate
            break
    if kind is None:
        return None, None
    start = value.index('Name="') + 6
    end = value.index('"', start)
    return kind, value[start:end]


def node_links(model):
    """target pin path -> source pin path"""
    edges = {}
    for link in model.get_links():
        try:
            source = str(link.get_source_pin().get_pin_path())
            target = str(link.get_target_pin().get_pin_path())
        except Exception:
            continue
        edges[target] = source
    return edges


def source_node_name(pin_path, edges):
    source = edges.get(pin_path)
    if not source:
        return None
    return source.split(".", 1)[0]


def copy_graph(source_path, target_path, label):
    source = library.load_asset(source_path)
    target = library.load_asset(target_path)
    entry = {"source": source_path, "target": target_path}
    if source is None or target is None:
        entry["error"] = "资产缺失"
        return entry
    controller = rig_controller(source)
    nodes = rig_model(source).get_nodes()
    text = controller.export_nodes_to_text([str(node.get_name()) for node in nodes], True)
    imported = rig_controller(target).import_nodes_from_text(text, True)
    commit_rig(target)
    library.save_asset(target_path)
    entry["imported"] = len(imported or [])
    entry["nodes"] = len(rig_model(target).get_nodes())
    return entry


def rig_controller(rig):
    """蓝图取 get_controller()；运行时资产（ControlRigRuntimeAsset）没有这个方法，
    要经由它的编辑资产拿 RigVM 控制器。"""
    getter = getattr(rig, "get_controller", None)
    if getter is not None:
        try:
            return getter()
        except Exception:
            pass
    return rig.get_editor_asset().get_controller()


def rig_model(rig):
    getter = getattr(rig, "get_default_model", None)
    if getter is not None:
        return getter()
    return rig.get_editor_asset().get_default_model()


def rig_hierarchy(rig):
    getter = getattr(rig, "get_hierarchy", None)
    if getter is not None:
        return getter()
    return rig.get_editor_asset().get_hierarchy()


def commit_rig(rig):
    """蓝图要重编译；运行时资产走 RigVM 的 RecompileVM。"""
    if getattr(rig, "get_controller", None) is not None:
        unreal.BlueprintEditorLibrary.compile_blueprint(rig)
        return
    rig.get_editor_asset().recompile_vm()


def rig_models(rig):
    getter = getattr(rig, "get_all_models", None)
    if getter is not None:
        return getter()
    return rig.get_editor_asset().get_all_models()


def target_bones(rig):
    return {str(item.name) for item in rig_hierarchy(rig).get_all_keys()
            if item.type == unreal.RigElementType.BONE}


def target_controls(rig):
    return {str(item.name) for item in rig_hierarchy(rig).get_all_keys()
            if item.type == unreal.RigElementType.CONTROL}


# ---------------------------------------------------------------------------
# 1. 搬运 + 名字翻译（只翻译目标里真的存在的骨；目标没有的留作「待处理」）
# ---------------------------------------------------------------------------
def translate_bone_name(bone_name, bones):
    import re

    if bone_name in bones:
        return bone_name
    match = re.match(r"^(.*)_(L|R)$", bone_name)
    if match:
        part, side = match.groups()
        prefix = "左" if side == "L" else "右"
        for candidate in (prefix + part,):
            if candidate in bones:
                return candidate
    return None


def patch_bone_refs(rig, label):
    bones = target_bones(rig)
    controls = target_controls(rig)
    controller = rig_controller(rig)
    changed = {}
    unresolved = {}
    for model in rig_models(rig):
        for node in model.get_nodes():
            for pin in walk_pins(node.get_pins()):
                try:
                    cpp_type = str(pin.get_cpp_type())
                    default_value = str(pin.get_default_value())
                    pin_path = str(pin.get_pin_path())
                except Exception:
                    continue
                if "RigElementKey" not in cpp_type and "CachedRigElement" not in cpp_type:
                    continue
                kind, name = parse_element_key(default_value)
                if kind == "Bone":
                    if name in bones:
                        continue
                    new_name = translate_bone_name(name, bones)
                    if new_name is None:
                        unresolved.setdefault(name, 0)
                        unresolved[name] += 1
                        continue
                    try:
                        controller.set_pin_default_value(
                            pin_path, default_value.replace('Name="%s"' % name,
                                                            'Name="%s"' % new_name))
                        changed[name] = changed.get(name, 0) + 1
                    except Exception as error:
                        unresolved.setdefault(name + " :: " + str(error)[:80], 0)
                elif kind == "Control" and name not in controls:
                    unresolved.setdefault("control:" + name, 0)
                    unresolved["control:" + name] += 1
    commit_rig(rig)
    library.save_asset(rig.get_path_name().split(".")[0])
    return {"label": label, "changed": changed, "unresolved": unresolved}


# ---------------------------------------------------------------------------
# 2. 去掉目标没有对应物的节点（鼓槌骨：别的乐手有 stick_L/R 骨，米娅没有）
# ---------------------------------------------------------------------------
def remove_nodes_for_missing_bones(rig, missing_bones):
    controller = rig_controller(rig)
    model = rig_model(rig)
    removed = []
    feeder_control_names = set()
    for node in list(model.get_nodes()):
        for pin in walk_pins(node.get_pins()):
            try:
                kind, name = parse_element_key(str(pin.get_default_value()))
            except Exception:
                continue
            if kind != "Bone" or name not in missing_bones:
                continue
            for other_pin in node.get_pins():
                try:
                    if str(other_pin.get_name()) != "Item":
                        continue
                    other_kind, other_name = parse_element_key(str(other_pin.get_default_value()))
                    if other_kind == "Control":
                        feeder_control_names.add(other_name)
                except Exception:
                    pass
            try:
                controller.remove_node(node)
                removed.append(str(node.get_name()))
            except Exception as error:
                removed.append(str(node.get_name()) + " ERR:" + str(error)[:100])
            break

    # 这些节点只喂给刚删掉的那个节点，一并清掉
    edges = node_links(model)
    consumed = set(edges.values())
    for node in list(model.get_nodes()):
        for pin in node.get_pins():
            try:
                kind, name = parse_element_key(str(pin.get_default_value()))
            except Exception:
                continue
            if kind != "Control" or name not in feeder_control_names:
                continue
            if str(pin.get_pin_path()) in consumed:
                continue
            try:
                controller.remove_node(node)
                removed.append(str(node.get_name()))
            except Exception as error:
                removed.append(str(node.get_name()) + " ERR:" + str(error)[:100])
            break
    commit_rig(rig)
    return {"removed": removed}


# ---------------------------------------------------------------------------
# 3. IK：按 rig.json 的链，校正折叠节点里的骨骼清单
# ---------------------------------------------------------------------------
def reconcile_ik(rig, spec):
    controller = rig_controller(rig)
    model = rig_model(rig)
    edges = node_links(model)
    performer = spec.get("performer", {}).get("name")
    by_control = {}
    for chain in spec["ik_chains"]:
        control = strip_control_suffix(chain["effector_control"], performer)
        by_control[control] = chain

    results = []
    for node in model.get_nodes():
        title = str(node.get_node_title())
        class_name = node.get_class().get_name()
        if class_name != "RigVMUnitNode":
            continue
        struct_name = ""
        try:
            struct_name = str(node.get_script_struct().get_name())
        except Exception:
            pass
        if "ArcDistributedIK" not in struct_name and "BlenderStyleIK" not in struct_name:
            continue

        effector_pin = None
        for pin in node.get_pins():
            if str(pin.get_name()) == "EffectorTransform":
                effector_pin = str(pin.get_pin_path())
        control_node = source_node_name(effector_pin, edges) if effector_pin else None
        control_name = None
        if control_node:
            for candidate in model.get_nodes():
                if str(candidate.get_name()) != control_node:
                    continue
                kind, name = parse_element_key(pin_default(candidate, "Item"))
                if kind == "Control":
                    control_name = name
        if control_name not in by_control:
            results.append({"node": str(node.get_name()), "skipped": True,
                            "effector_control": control_name})
            continue

        chain = by_control[control_name]
        chain_bones = list(chain["chain"])
        tail_bone = chain.get("mapping_bone")
        ue_list = chain_bones + ([tail_bone] if tail_bone and tail_bone not in chain_bones else [])

        if "ArcDistributedIK" in struct_name:
            items_pin = None
            for pin in node.get_pins():
                if str(pin.get_name()) == "Items":
                    items_pin = pin
            if items_pin is not None:
                # 折叠节点只是给链清单起个名字；它的内容改不动（内部是常量），
                # 所以断开链接、直接把清单写在 Items 引脚上。
                for link in list(items_pin.get_links()):
                    try:
                        controller.break_link(str(link.get_source_pin().get_pin_path()),
                                              str(link.get_target_pin().get_pin_path()))
                    except Exception as error:
                        results.append(f"{node.get_name()} 断链失败 {str(error)[:100]}")
                ue_value = "(" + ",".join(element_key("Bone", bone) for bone in ue_list) + ")"
                set_pin(node, "Items", ue_value, controller, results,
                        f"{node.get_name()} 链清单")
            results.append({"node": str(node.get_name()), "title": title,
                            "control": control_name, "chain": ue_list,
                            "end_bone": chain["end_bone"], "blender_chain_length": chain["chain_length"]})
        else:
            end_bone = tail_bone or chain["end_bone"]
            chain_length = len(chain_bones) + (1 if tail_bone and tail_bone not in chain_bones else 0)
            set_pin(node, "EndBone", element_key("Bone", end_bone), controller, results,
                    f"{node.get_name()} 末端骨")
            set_pin(node, "ChainLength", str(chain_length), controller, results,
                    f"{node.get_name()} 链长")
            results.append({"node": str(node.get_name()), "title": title,
                            "control": control_name, "end_bone": end_bone,
                            "chain_length": chain_length})
    commit_rig(rig)
    return {"ik": results}


def remove_orphan_collapse_nodes(rig):
    """链清单已经写到 Items 引脚上了，折叠节点（和它内部的常量）就没有用处了。"""
    controller = rig_controller(rig)
    model = rig_model(rig)
    removed = []
    for node in list(model.get_nodes()):
        try:
            if str(node.get_class().get_name()) != "RigVMCollapseNode":
                continue
        except Exception:
            continue
        linked = False
        for pin in node.get_pins():
            try:
                if pin.get_links():
                    linked = True
                    break
            except Exception:
                continue
        if linked:
            continue
        try:
            controller.remove_node(node)
            removed.append(str(node.get_name()))
        except Exception as error:
            removed.append(str(node.get_name()) + " ERR:" + str(error)[:100])
    commit_rig(rig)
    return {"removed": removed}


# ---------------------------------------------------------------------------
# 4. 分轴复制旋转：按 rig.json 的 20 条，逐条校正权重；缺的补节点
# ---------------------------------------------------------------------------
def twist_specs(spec):
    performer = spec.get("performer", {}).get("name")
    specs = []
    for entry in spec["copy_rotations"]:
        if not entry["name"].startswith("MD_Twist"):
            continue
        source_name = entry.get("target_bone")
        specs.append({
            "constraint": entry["name"],
            "owner_bone": entry["owner_bone"],
            "source_bone": source_name,
            "axis_source": entry.get("axes") or "Y",
            "axis_target": entry.get("axes") or "Y",
            "weight": float(entry.get("influence", 1.0)),
            "source_space": entry.get("owner_space"),
            "target_space": entry.get("target_space"),
        })
    return specs


def rewire_copy_rotations(rig):
    """把「腿部 IK → 20 个 CopyRotation」这一段重新串成一条链。

    add_link 会顶掉同一根引脚的旧出边，所以补节点时很容易把原有的一段切断：
    这里先按语义重新排好（腿 IK 在前、复制旋转在后），再逐段接回去。
    """
    controller = rig_controller(rig)
    model = rig_model(rig)
    links = []
    for link in model.get_links():
        try:
            links.append((str(link.get_source_pin().get_pin_path()),
                          str(link.get_target_pin().get_pin_path())))
        except Exception:
            continue

    legs = []
    copies = []
    for node in model.get_nodes():
        try:
            struct_name = str(node.get_script_struct().get_name())
        except Exception:
            struct_name = ""
        node_name = str(node.get_name())
        if "IKTwoBone" in struct_name:
            legs.append(node_name)
        elif "CopyRotation" in struct_name:
            copies.append(node_name)
    if not legs:
        # 腿部是函数引用节点（RigVMFunctionReferenceNode），只能按名字认
        legs = [str(node.get_name()) for node in model.get_nodes()
                if str(node.get_name()).startswith("IKTwoBone")]
    legs.sort()
    copies.sort(key=lambda name: (len(name), name))
    if not copies:
        return {"error": "没有 CopyRotation 节点"}

    # 入口 = 序列 E 分支现在接的那个节点（应当是第一段腿 IK）
    entry = None
    for source, target in links:
        if source == "RigVMFunction_Sequence.E":
            entry = target.split(".", 1)[0]
    if entry not in legs:
        entry = legs[0] if legs else None
    if entry is None and copies:
        # 提琴这类没有腿 IK 的图：复制旋转链挂在 Sequence.H 分支上
        for source, target in links:
            if source == "RigVMFunction_Sequence.H":
                entry = target.split(".", 1)[0]
        if entry not in copies:
            entry = copies[0]

    members = set(legs) | set(copies)
    for source, target in links:
        source_node = source.split(".", 1)[0]
        target_node = target.split(".", 1)[0]
        if source_node in members or target_node in members:
            try:
                controller.break_link(source, target)
            except Exception:
                pass

    # entry 本身可能也是一条 CopyRotation（提琴这类没有腿的图），不能再排一次。
    remaining_copies = [name for name in copies if name != entry]
    ordered = ([entry] if entry else []) + [name for name in legs if name != entry] + remaining_copies
    previous = None
    for name in ordered:
        if previous is None:
            previous = name
            continue
        try:
            controller.add_link(previous + ".ExecuteContext", name + ".ExecutePin")
        except Exception:
            try:
                controller.add_link(previous + ".ExecutePin", name + ".ExecutePin")
            except Exception as error:
                return {"error": str(error)[:200], "at": name, "ordered": ordered}
        previous = name
    if entry:
        sequence_pin = "RigVMFunction_Sequence.E" if legs else "RigVMFunction_Sequence.H"
        try:
            controller.add_link(sequence_pin, entry + ".ExecuteContext")
        except Exception:
            try:
                controller.add_link(sequence_pin, entry + ".ExecutePin")
            except Exception:
                pass
    commit_rig(rig)
    return {"ordered": ordered, "entry": entry}


def verify_copy_chain(rig):
    model = rig_model(rig)
    links = {}
    for link in model.get_links():
        try:
            links[str(link.get_target_pin().get_pin_path())] = str(link.get_source_pin().get_pin_path())
        except Exception:
            continue
    copy_names = []
    for node in model.get_nodes():
        try:
            struct_name = str(node.get_script_struct().get_name())
        except Exception:
            continue
        if "CopyRotation" in struct_name:
            copy_names.append(str(node.get_name()))
    wired = [name for name in copy_names if (name + ".ExecutePin") in links]
    return {"copy_nodes": len(copy_names), "wired": len(wired),
            "unwired": sorted(name for name in copy_names if name not in wired)}


def float_channel_key_list(rig, reference_rig_path):
    """FloatChannelsToCurves 的通道清单以参考 rig 为准，只保留目标里真的有的控件。

    删折叠节点时，UE 会把折叠图里那个 ItemArray 内联回主图，名字撞上原来那个
    通道清单节点——通道清单会被骨骼清单顶掉，形变/表情通道就不动了。
    """
    reference = library.load_asset(reference_rig_path)
    value = None
    if reference is not None:
        for node in rig_model(reference).get_nodes():
            if str(node.get_name()) != "ItemArray":
                continue
            for pin in node.get_pins():
                if str(pin.get_name()) == "Value":
                    value = str(pin.get_default_value())
    if not value:
        return None
    controls = target_controls(rig)
    names = re.findall(r'\(Type=Control,Name="([^"]*)"\)', value)
    kept = [name for name in names if name in controls]
    return "(" + ",".join(element_key("Control", name) for name in kept) + ")"


def fix_float_channels(rig, reference_rig_path):
    controller = rig_controller(rig)
    model = rig_model(rig)
    value = float_channel_key_list(rig, reference_rig_path)
    if value is None:
        return {"error": "参考 rig 里没有通道清单"}
    changed = []
    for node in model.get_nodes():
        if str(node.get_name()) != "ItemArray":
            continue
        set_pin(node, "Value", value, controller, changed, "通道清单")
    commit_rig(rig)
    return {"value": value, "changes": changed}


def reconcile_twist(rig, spec):
    controller = rig_controller(rig)
    model = rig_model(rig)
    specs = twist_specs(spec)
    by_owner = {item["owner_bone"]: item for item in specs}

    existing = []
    for node in model.get_nodes():
        try:
            struct_name = str(node.get_script_struct().get_name())
        except Exception:
            struct_name = ""
        if "CopyRotation" not in struct_name:
            continue
        kind, owner = parse_element_key(pin_default(node, "TargetBone"))
        existing.append((node, owner))

    removed = []
    if PRUNE_EXTRA_TWIST:
        for node, owner in list(existing):
            if owner in by_owner:
                continue
            try:
                controller.remove_node(node)
                removed.append({"node": str(node.get_name()), "target": owner})
            except Exception as error:
                removed.append({"node": str(node.get_name()), "target": owner,
                                "error": str(error)[:160]})
        existing = [(node, owner) for node, owner in existing if owner in by_owner]
        commit_rig(rig)

    patched = []
    for node, owner in existing:
        item = by_owner.get(owner)
        if item is None:
            patched.append({"node": str(node.get_name()), "target": owner,
                            "skipped": "rig.json 里没有这条复制旋转"})
            continue
        set_pin(node, "SourceBone", element_key("Bone", item["source_bone"]), controller, patched,
                f"{owner} 源骨")
        set_pin(node, "Weight", str(round(item["weight"], 6)), controller, patched,
                f"{owner} 权重")
        set_pin(node, "SourceAxis", item["axis_source"], controller, patched, f"{owner} 源轴")
        set_pin(node, "TargetAxis", item["axis_target"], controller, patched, f"{owner} 目标轴")
        set_pin(node, "bUseSourceLocal", "true" if item["source_space"] == "LOCAL" else "false",
                controller, patched, f"{owner} 源空间")
        set_pin(node, "bUseTargetLocal", "true" if item["target_space"] == "LOCAL" else "false",
                controller, patched, f"{owner} 目标空间")
        item["node"] = str(node.get_name())
        patched.append({"node": str(node.get_name()), "target": owner,
                        "weight": round(item["weight"], 6)})

    # 缺的补节点：接在最后一条 CopyRotation 的后面
    covered = {owner for _, owner in existing}
    missing = [item for item in specs if item["owner_bone"] not in covered]

    edges = node_links(model)
    added = []
    for index, item in enumerate(missing):
        try:
            new_node = controller.add_unit_node_from_struct_path(
                COPY_ROTATION_STRUCT, "Execute", unreal.Vector2D(600.0, -600.0 - index * 120.0))
        except Exception as error:
            added.append({"target": item["owner_bone"], "error": str(error)[:160]})
            continue
        set_pin(new_node, "SourceBone", element_key("Bone", item["source_bone"]), controller, added,
                f"{item['owner_bone']} 新节点源骨")
        set_pin(new_node, "TargetBone", element_key("Bone", item["owner_bone"]), controller, added,
                f"{item['owner_bone']} 新节点目标骨")
        set_pin(new_node, "Weight", str(round(item["weight"], 6)), controller, added,
                f"{item['owner_bone']} 新节点权重")
        set_pin(new_node, "SourceAxis", item["axis_source"], controller, added,
                f"{item['owner_bone']} 新节点源轴")
        set_pin(new_node, "TargetAxis", item["axis_target"], controller, added,
                f"{item['owner_bone']} 新节点目标轴")
        set_pin(new_node, "bUseSourceLocal",
                "true" if item["source_space"] == "LOCAL" else "false", controller, added,
                f"{item['owner_bone']} 新节点源空间")
        set_pin(new_node, "bUseTargetLocal",
                "true" if item["target_space"] == "LOCAL" else "false", controller, added,
                f"{item['owner_bone']} 新节点目标空间")
        set_pin(new_node, "RotationOrder", "XZY", controller, added,
                f"{item['owner_bone']} 新节点欧拉顺序")
        set_pin(new_node, "bPropagateToChildren", "true", controller, added,
                f"{item['owner_bone']} 新节点影响子级")

        added.append({"target": item["owner_bone"], "node": str(new_node.get_name()),
                      "weight": round(item["weight"], 6)})

    commit_rig(rig)
    return {"patched": patched, "added": added, "removed": removed,
            "missing_count": len(missing)}


# ---------------------------------------------------------------------------
# 5. 对账：Blender 的每条约束 ↔ 图里的节点
# ---------------------------------------------------------------------------
def verify_graph(rig, spec):
    model = rig_model(rig)
    performer = spec.get("performer", {}).get("name")
    copy_nodes = {}
    ik_nodes = []
    for node in model.get_nodes():
        try:
            struct_name = str(node.get_script_struct().get_name())
        except Exception:
            struct_name = ""
        if "CopyRotation" in struct_name:
            _, owner = parse_element_key(pin_default(node, "TargetBone"))
            weight = pin_default(node, "Weight")
            copy_nodes[owner] = {"node": str(node.get_name()),
                                 "weight": float(weight) if weight else None,
                                 "source": parse_element_key(pin_default(node, "SourceBone"))[1]}
        elif "BlenderStyleIK" in struct_name:
            ik_nodes.append({"node": str(node.get_name()),
                             "end_bone": parse_element_key(pin_default(node, "EndBone"))[1],
                             "chain_length": pin_default(node, "ChainLength")})

    twist_specs_list = twist_specs(spec)
    missing = [item["owner_bone"] for item in twist_specs_list
               if item["owner_bone"] not in copy_nodes]
    wrong_weight = []
    for item in twist_specs_list:
        node = copy_nodes.get(item["owner_bone"])
        if not node or node["weight"] is None:
            continue
        if abs(node["weight"] - item["weight"]) > 1e-4:
            wrong_weight.append({"bone": item["owner_bone"], "blender": item["weight"],
                                 "unreal": node["weight"]})
    return {
        "copy_rotation_nodes": len(copy_nodes),
        "blender_twist_count": len(twist_specs_list),
        "missing_targets": missing,
        "wrong_weights": wrong_weight,
        "blender_style_ik": ik_nodes,
        "ok": not missing and not wrong_weight,
    }


# ---------------------------------------------------------------------------
# 6. 鼓组：通道清单换成这个乐器自己的 *_beat 控件
# ---------------------------------------------------------------------------
def fix_instrument_channels(rig, mode):
    """把「常量 RigElementKey」节点的清单换成这个乐器自己的通道。

    鼓组是每个鼓件一个 *_beat 控件；提琴是每个品/弦一个 sNfretM 控件。
    清单口径由 INSTRUMENT_CHANNEL_MODE 决定，避免把鼓的清单抄到提琴上。
    """
    if mode == "keep":
        return {"skipped": True}
    controls = [str(key.name) for key in rig_hierarchy(rig).get_all_keys()
                if key.type == unreal.RigElementType.CONTROL]
    if mode == "beat":
        names = [name for name in controls if name.endswith("_beat")]
    else:
        names = [name for name in controls if name not in ("violin_root", "drumkit_root", "piano_key_root")]
    value = "(" + ",".join(element_key("Control", name) for name in names) + ")"
    controller = rig_controller(rig)
    changed = 0
    for node in rig_model(rig).get_nodes():
        if str(node.get_node_title()) != KIT_CHANNEL_PIN_TITLE:
            continue
        for pin in node.get_pins():
            if str(pin.get_name()) != "Value":
                continue
            controller.set_pin_default_value(str(pin.get_pin_path()), value)
            changed += 1
    commit_rig(rig)
    return {"mode": mode, "channels": names, "changed": changed}


def main():
    spec = load_spec()

    if MODE in ("copy", "all"):
        step("copy_performer", copy_graph(SOURCE_PERFORMER_RIG, TARGET_PERFORMER_RIG, "performer"))
        if SOURCE_KIT_RIG and TARGET_KIT_RIG:
            step("copy_kit", copy_graph(SOURCE_KIT_RIG, TARGET_KIT_RIG, "kit"))

    if MODE in ("reconcile", "all"):
        performer_rig = library.load_asset(TARGET_PERFORMER_RIG)
        step("patch_performer", patch_bone_refs(performer_rig, "performer"))
        if MISSING_BONES:
            step("remove_missing_bones", remove_nodes_for_missing_bones(
                performer_rig, set(MISSING_BONES)))
        step("reconcile_ik", reconcile_ik(performer_rig, spec))
        step("remove_orphan_collapse", remove_orphan_collapse_nodes(performer_rig))
        step("float_channels", fix_float_channels(performer_rig, SOURCE_PERFORMER_RIG))
        step("reconcile_twist", reconcile_twist(performer_rig, spec))
        step("rewire_copy_rotations", rewire_copy_rotations(performer_rig))
        step("copy_chain", verify_copy_chain(performer_rig))
        commit_rig(performer_rig)
        step("verify_performer", verify_graph(performer_rig, spec))
        step("saved_performer", bool(library.save_asset(TARGET_PERFORMER_RIG)))

        if TARGET_KIT_RIG:
            kit_rig = library.load_asset(TARGET_KIT_RIG)
            step("fix_kit", fix_instrument_channels(kit_rig, INSTRUMENT_CHANNEL_MODE))
            step("saved_kit", bool(library.save_asset(TARGET_KIT_RIG)))

    if MODE == "verify":
        step("verify_performer", verify_graph(library.load_asset(TARGET_PERFORMER_RIG), spec))

    verify_entry = report["steps"].get("verify_performer", {})
    report["ok"] = bool(verify_entry.get("ok", MODE in ("copy",)))
    return report


result = main()
