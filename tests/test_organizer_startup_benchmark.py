from tools.benchmark_organizer_startup import percentiles


def test_percentiles_use_nearest_rank_without_invented_samples():
    assert percentiles([10, 4, 8, 2, 6, 12, 14, 16, 18, 20]) == {
        "p50": 10, "p95": 20, "p99": 20,
    }
