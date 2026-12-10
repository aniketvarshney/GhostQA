"""Case-level matching and explicit denominators for evaluation."""


def ratio(numerator: int | float, denominator: int | float) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def score(trials: list[dict], truth: list[dict]) -> dict:
    predicted = {
        trial["id"]: {item["code"] for item in trial["findings"] if item["status"] != "rejected"}
        for trial in trials
    }
    defects = {item["id"]: item["defect"] for item in truth if item["defect"]}
    misses = [key for key, code in defects.items() if code not in predicted.get(key, set())]
    tp = len(defects) - len(misses)
    fp = sum(len(codes - {defects.get(key)}) for key, codes in predicted.items())
    clean = {item["id"] for item in truth if not item["defect"]}
    clean_flagged = sum(bool(predicted.get(key)) for key in clean)
    replay_results = [
        item["reproduced"]
        for row in trials
        for item in row["findings"]
        if item.get("replayed", False)
    ]

    def total(key):
        return sum(trial[key] for trial in trials)

    return {
        "missed": misses,
        "metrics": {
            "precision": ratio(tp, tp + fp),
            "recall": ratio(tp, len(defects)),
            "f1": ratio(2 * tp, 2 * tp + fp + len(misses)),
            "false_positive_rate": ratio(clean_flagged, len(clean)),
            "reproduction_success": ratio(sum(replay_results), len(replay_results)),
            "test_completion": ratio(total("completed"), total("scenarios")),
            "discovered_page_coverage": ratio(total("visited"), total("discovered")),
            "recovery_rate": ratio(total("recoveries"), total("failed_actions")),
            "mean_latency_ms": ratio(total("duration_ms"), len(trials)),
            "tokens": total("tokens"),
            "model_requests": total("model_requests"),
        },
    }
