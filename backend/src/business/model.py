from .coverage import Coverage
from .notation import kit_options, matrix, reference_split
from .odormap import OdorMap
from .packing import issue, select


def calculate(rows, options):
    slots = kit_options(options)
    candidates = sorted((row for row in rows if row["cohort"] == "candidate"),
                        key=lambda row: row["case_id"])
    if not candidates:
        raise ValueError("配样工作单至少需要一瓶待配香样")
    history = [row for row in rows if row["cohort"] == "history"]
    training, holdout = reference_split(history)

    training_matrix = matrix(training)
    holdout_matrix = matrix(holdout)
    candidate_matrix = matrix(candidates)
    odor_map = OdorMap(training, training_matrix)
    coordinates = odor_map.project(odor_map.standardize(candidate_matrix))

    # 覆盖判定使用各香型自身的标准化空间（原始量表输入），与地图空间解耦。
    coverage = Coverage(training, training_matrix, holdout, holdout_matrix)
    assessments = coverage.assess_rows(candidates, candidate_matrix)
    items = []
    for row, assessment, coordinate in zip(candidates, assessments, coordinates):
        items.append({
            "case_id": row["case_id"], "accord": row["accord"],
            **assessment,
            "map_x": round(float(coordinate[0]), 5),
            "map_y": round(float(coordinate[1]), 5),
        })

    selected = select(items, coordinates, slots)
    covered = sorted({item["accord"] for item in selected})
    reference_accords = sorted(coverage.groups)
    blind_review = [item["case_id"] for item in items if item["support"] != "受支持"]
    return {
        "metrics": {
            "reference_bottles": len(training),
            "holdout_bottles": len(holdout),
            "map_landmarks": len(odor_map.landmarks),
            "holdout_stress": round(odor_map.holdout_stress(odor_map.standardize(holdout_matrix)), 6),
            "kit_slots": slots,
            "filled_slots": len(selected),
            "covered_accords": covered,
            "unfilled_reference_accords": sorted(set(reference_accords) - set(covered)),
            "blind_review_bottles": len(blind_review),
            "blind_review_case_ids": blind_review,
            "reference_accords": reference_accords,
        },
        "items": issue(items, selected),
    }
