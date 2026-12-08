from collections import defaultdict


def select(items, coordinates, slots):
    """选出入盒瓶。

    决策只依据香液本身相对同香型参考的偏离（reference_distance），
    与二维地图的地标抽样、其他香型的参考瓶数量无关，因此补瓶与重跑后
    瓶位保持确定：
    1. 每个有受支持瓶的香型先取最贴近参考的代表瓶，按香型名与瓶号定序；
    2. 仍有空闲瓶位时，在其余受支持瓶中按偏离就近、瓶号递补。
    超出参考范围的偏样不会进入候选，始终退回盲评。
    """
    supported = [item for item in items if item["support"] == "受支持"]
    if not supported:
        return []

    def closeness(item):
        distance = item["reference_distance"]
        return (distance if distance is not None else float("inf"), item["case_id"])

    by_accord = defaultdict(list)
    for item in supported:
        by_accord[item["accord"]].append(item)

    representatives = [min(group, key=closeness) for group in by_accord.values()]
    representatives.sort(key=lambda item: (item["accord"], item["case_id"]))

    chosen = []
    for item in representatives[:slots]:
        chosen.append(item)
    if len(chosen) < min(slots, len(supported)):
        chosen_ids = {item["case_id"] for item in chosen}
        remaining = sorted((item for item in supported if item["case_id"] not in chosen_ids),
                           key=closeness)
        chosen.extend(remaining[:slots - len(chosen)])
    return chosen[:slots]


def issue(items, selected):
    bottle_slots = {item["case_id"]: i for i, item in enumerate(selected, 1)}
    for item in items:
        slot = bottle_slots.get(item["case_id"])
        item["bottle_slot"] = slot
        if slot:
            item["action"] = "入盒贴签"
        elif item["support"] == "受支持":
            item["action"] = "留作替补"
        else:
            item["action"] = "补做盲评"
    return items
