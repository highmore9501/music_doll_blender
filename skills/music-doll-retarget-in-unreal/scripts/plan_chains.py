"""按父级关系算出每段链该用哪根起止骨（不需要开 UE）。

输入：dump_bone_hierarchy.py 产出的 JSON（或同结构：{角色: {parents: {骨: 父级}, weights: {骨: 权重}}）
输出：plan.json（每个角色的骨盆、脊柱、头颈、左右锁骨/手臂/腿）+ report.txt（给人看的核对表）

规则只有一条：**起点必须是终点的祖先**。所以起点一律从末端骨沿父级往上走得到，而不是按名字硬填。
骨名候选只是给出「起点在哪一层」的线索；不同项目按实际情况往 CANDIDATES 里加。

腿部有两套并行的同名链时（MMD 的 足/ひざ/足首 与 足D/ひざD/足首D、足_L 与 足D_L），
按**蒙皮权重**选真正驱动身体的那条：没权重的链重定向后骨头会动、网格不动。
dump 里带 weights 时按权重挑，没有权重时退回按骨名优先（D 链优先，MMD 里它才是承重链）。
"""
import json
import sys
from pathlib import Path

CANDIDATES = {
    "pelvis": ["Hips", "hips", "pelvis", "hip", "腰", "root_x", "Bip001-Pelvis"],
    "neck": ["Neck", "neck_01", "neck_x", "neckLower", "首"],
    "head": ["Head", "head", "head_x", "Bip001-Head", "頭"],
    "spine_start": ["Spine", "spine_01", "spine_02_x", "spine_03_x", "spine_04_x",
                    "上半身", "abdomenUpper", "chestLower"],
}

# 锁骨/上臂/手/髋的命名候选，按风格分组；顺序即优先级
NAMES = {
    "hand": ["hand_{l}", "Hand_{S}", "lHand/rHand", "手首_{S}", "左手首/右手首"],
    "clavicle": ["clavicle_{l}", "shoulder_{l}", "c_shoulder_{l}", "Collar_{S}", "肩C_{S}", "左肩C/右肩C"],
    "clavicle_start": ["肩P_{S}", "左肩P/右肩P"],
    "thigh": ["thigh_{l}", "ThighBend_{S}", "足_{S}", "左足/右足"],
    "thigh_d": ["足D_{S}", "左足D/右足D"],
    "toe": ["ball_{l}", "Toe_{S}", "toes_01_{l}", "つま先_{S}", "左つま先/右つま先"],
    "foot_ex": ["足先EX_{S}", "左足先EX/右足先EX"],
}


def expand(templates, side):
    upper = side
    lower = side.lower()
    prefix = "左" if side == "L" else "右"
    results = []
    for template in templates:
        if "/" in template:                     # 左右成对的写法
            left, right = template.split("/")
            results.append(left if side == "L" else right)
        else:
            results.append(template.format(S=upper, s=lower, l=lower))
    return results


def ancestors(parents, bone):
    path = []
    current = bone
    seen = set()
    while current is not None and current not in seen:
        seen.add(current)
        path.append(current)
        current = parents.get(current)
    return path


def first(bones, names):
    for name in names:
        if name in bones:
            return name
    return None


def is_ancestor(parents, start, end):
    return start in ancestors(parents, end)


def chain_weight(weights, start, end, parents):
    """这条链上的骨在网格上的权重总和：0 说明这条链动不了网格。"""
    path = ancestors(parents, end)
    if start not in path:
        return 0.0
    chain = path[path.index(start):]
    return round(sum(float(weights.get(bone) or 0.0) for bone in chain), 2)


def leg_candidates(parents, names_by_kind, side):
    """所有「起点是终点祖先」的腿链组合：普通链 / D 链 / 混搭。"""
    starts = [names_by_kind["thigh"], names_by_kind["thigh_d"]]
    ends = [names_by_kind["toe"], names_by_kind["foot_ex"]]
    candidates = []
    for start in starts:
        if not start:
            continue
        for end in ends:
            if end and is_ancestor(parents, start, end) and (start, end) not in candidates:
                candidates.append((start, end))
    return candidates


def plan_character(entry):
    parents = entry.get("parents") or {}
    weights = entry.get("weights") or {}
    bones = set(parents)
    plan = {"mesh": entry.get("mesh"), "control_rig": entry.get("control_rig"), "errors": []}
    if not bones:
        plan["errors"].append("骨名表为空")
        return plan

    pelvis = first(bones, CANDIDATES["pelvis"])
    neck = first(bones, CANDIDATES["neck"])
    head = first(bones, CANDIDATES["head"])
    plan.update({"pelvis": pelvis, "neck": neck, "head": head, "weights": bool(weights)})
    if pelvis is None:
        plan["errors"].append("找不到骨盆骨")
    if neck is None:
        plan["errors"].append("找不到颈部骨")
    if head is None:
        plan["errors"].append("找不到头部骨")

    if neck:
        spine_end = parents.get(neck)
        spine_start = first(set(ancestors(parents, spine_end)), CANDIDATES["spine_start"])
        if spine_start and spine_end and is_ancestor(parents, spine_start, spine_end):
            plan["spine"] = [spine_start, spine_end]
        else:
            plan["errors"].append("脊柱链不成链")

    for side, label in (("L", "left"), ("R", "right")):
        hand = first(bones, expand(NAMES["hand"], side))
        if hand is None:
            plan["errors"].append(f"{label} 找不到手骨")
            continue
        hand_path = ancestors(parents, hand)

        clavicle = first(bones, expand(NAMES["clavicle"], side))
        clavicle_start = first(bones, expand(NAMES["clavicle_start"], side))
        if clavicle and clavicle in hand_path:
            arm_start = hand_path[hand_path.index(clavicle) - 1] if hand_path.index(clavicle) > 0 else None
        else:
            # 锁骨不在路径上（父级挂错/没有锁骨链）：退到离手 2 根骨的位置
            arm_start = hand_path[2] if len(hand_path) > 2 else None
        if clavicle_start and clavicle and is_ancestor(parents, clavicle_start, clavicle):
            plan[f"clavicle_{label}"] = [clavicle_start, clavicle]
        elif clavicle:
            plan[f"clavicle_{label}"] = [clavicle, clavicle]
        if arm_start:
            plan[f"arm_{label}"] = [arm_start, hand]
            if weights:
                plan.setdefault("arm_weight", {})[label] = chain_weight(weights, arm_start, hand, parents)

        names_by_kind = {"thigh": first(bones, expand(NAMES["thigh"], side)),
                         "thigh_d": first(bones, expand(NAMES["thigh_d"], side)),
                         "toe": first(bones, expand(NAMES["toe"], side)),
                         "foot_ex": first(bones, expand(NAMES["foot_ex"], side))}
        candidates = leg_candidates(parents, names_by_kind, side)
        if not candidates:
            plan["errors"].append(f"{label} 腿链找不到（{names_by_kind}）")
            continue

        scored = []
        for start, end in candidates:
            scored.append({"chain": [start, end], "weight": chain_weight(weights, start, end, parents)})
        # 有权重就按权重挑（真正驱动网格的那条）；权重相同/没有权重时 D 链优先
        def rank(item):
            chain_start, chain_end = item["chain"]
            prefer_deform = 0 if (chain_start == names_by_kind["thigh_d"]) else 1
            return (-item["weight"], prefer_deform, item["chain"] != [names_by_kind["thigh"], names_by_kind["toe"]])
        best = sorted(scored, key=rank)[0]
        plan[f"leg_{label}"] = best["chain"]
        plan.setdefault("leg_weight", {})[label] = best["weight"]
        plan.setdefault("leg_candidates", {})[label] = scored

    return plan


def main():
    if len(sys.argv) > 1:
        source = Path(sys.argv[1])
    else:
        source = Path("bone_hierarchy.json")
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("plan.json")

    payload = json.loads(source.read_text(encoding="utf-8"))
    characters = payload.get("characters", payload)
    plan = {name: plan_character(entry) for name, entry in sorted(characters.items())}

    lines = []
    for name, info in plan.items():
        status = "OK" if not info["errors"] else "FAIL"
        lines.append(f"{status} {name}  pelvis={info.get('pelvis')} spine={info.get('spine')} "
                     f"neck={info.get('neck')} head={info.get('head')} 权重={'有' if info.get('weights') else '无'}")
        lines.append(f"     clav_l={info.get('clavicle_left')} arm_l={info.get('arm_left')} "
                     f"leg_l={info.get('leg_left')} 腿权重={info.get('leg_weight', {}).get('left')} "
                     f"臂权重={info.get('arm_weight', {}).get('left')}")
        lines.append(f"     clav_r={info.get('clavicle_right')} arm_r={info.get('arm_right')} "
                     f"leg_r={info.get('leg_right')} 腿权重={info.get('leg_weight', {}).get('right')} "
                     f"臂权重={info.get('arm_weight', {}).get('right')}")
        for side in ("left", "right"):
            candidates = (info.get("leg_candidates") or {}).get(side) or []
            if len(candidates) > 1:
                options = ", ".join(f"{item['chain'][0]}→{item['chain'][1]}={item['weight']}" for item in candidates)
                lines.append(f"     {side} 腿候选（权重）: {options}")
        if info["errors"]:
            lines.append("     errors: " + "; ".join(info["errors"]))

    output.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    output.with_suffix(".txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"written {output}（核对表 {output.with_suffix('.txt').name}）")
    print(f"OK {sum(1 for info in plan.values() if not info['errors'])} / {len(plan)}")


if __name__ == "__main__":
    main()
