from benchmarks.metrics import score


def test_benchmark_penalizes_wrong_category_and_clean_false_positive():
    counts = dict(
        duration_ms=20,
        visited=1,
        discovered=2,
        completed=1,
        scenarios=1,
        failed_actions=1,
        recoveries=1,
        model_requests=0,
        tokens=0,
    )
    trials = [
        dict(
            id="broken",
            findings=[
                {"code": "image", "status": "confirmed", "reproduced": True},
                {"code": "api", "status": "suspected", "reproduced": False},
            ],
            **counts,
        ),
        dict(
            id="clean",
            findings=[{"code": "image", "status": "suspected", "reproduced": False}],
            **counts,
        ),
    ]
    truth = [{"id": "broken", "defect": "image"}, {"id": "clean", "defect": None}]
    result = score(trials, truth)["metrics"]
    assert result["recall"] == 1
    assert result["precision"] == 0.3333
    assert result["false_positive_rate"] == 1
    assert result["discovered_page_coverage"] == 0.5
