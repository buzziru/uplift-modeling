import numpy as np
import pandas as pd
import pytest

from uplift.effects import (
    bootstrap_mean_ci,
    effects_below_zero,
    funnel_ratio_ci,
    group_means,
    incremental_composition,
    segment_effects,
    stacked_effects,
    stacked_means,
    threshold_effects,
)


@pytest.fixture(scope="module")
def mean_ci():
    groups = {"a": np.array([1.0, 2.0, 3.0, 4.0]), "b": np.array([10.0, 10.0, 10.0])}
    return bootstrap_mean_ci(groups, n_boot=2000).set_index("group")


def test_bootstrap_mean_ci_covers_group_mean(mean_ci):
    row = mean_ci.loc["a"]
    assert (row["mean"], row["ci_low"] <= 2.5 <= row["ci_high"]) == (pytest.approx(2.5), True)


def test_bootstrap_mean_ci_constant_group(mean_ci):
    assert mean_ci.loc["b", "ci_low"] == pytest.approx(10.0)


def test_bootstrap_mean_ci_adds_pairwise_diff(mean_ci):
    row = mean_ci.loc["a - b"]
    assert (row["mean"], row["ci_high"] < 0) == (pytest.approx(-7.5), True)


@pytest.fixture
def trial() -> pd.DataFrame:
    rng = np.random.default_rng(1)
    n = 3000
    t = np.tile([0, 1, 2], n // 3)
    seg = np.repeat(["a", "b"], n // 2)
    visit = (rng.random(n) < 0.1 + 0.1 * (t == 1) + 0.05 * (t == 2) * (seg == "b")).astype(int)
    conversion = visit * (rng.random(n) < 0.3)
    return pd.DataFrame(
        {
            "seg": seg,
            "treatment_id": t,
            "visit": visit,
            "conversion": conversion,
            "spend": conversion * 100.0,
        }
    )


# y = 1, 2, 3, 4: 평균 2.5, 표본 표준편차 sqrt(5/3) = 1.2910, se = 1.2910 / 2 = 0.6455,
# 95% 구간 2.5 ± 1.96 × 0.6455 = 2.5 ± 1.2652
def test_group_means_gives_normal_95_interval():
    row = group_means(pd.DataFrame({"g": "a", "y": [1.0, 2.0, 3.0, 4.0]}), "g", ["y"]).iloc[0]
    expected = {"mean": 2.5, "ci_low": 1.2348, "ci_high": 3.7652}
    assert {k: row[k] for k in expected} == pytest.approx(expected, abs=1e-4)


def test_segment_effects_has_three_comparisons_per_level(trial):
    assert len(segment_effects(trial, "seg", "visit")) == 6


# 비교 이름 "A - B"는 A 평균 - B 평균. 처치군 방문율 None 0.5, Mens 1, Womens 0
def test_segment_effects_subtracts_comparison_reference():
    df = pd.DataFrame(
        {"seg": ["a"] * 6, "treatment_id": [0, 0, 1, 1, 2, 2], "visit": [0, 1, 1, 1, 0, 0]}
    )
    out = segment_effects(df, "seg", "visit")
    effects = dict(zip(out["comparison"], out["effect"], strict=True))
    assert effects == pytest.approx({"Mens - None": 0.5, "Womens - None": -0.5, "Mens - Womens": 1})


def test_incremental_composition_keeps_only_comparisons_with_no_mail(trial):
    out = incremental_composition(segment_effects(trial, "seg", "visit"), "seg")
    assert set(out["comparison"]) == {"Mens - None", "Womens - None"}


@pytest.mark.parametrize("name", ["Mens - None", "Womens - None"])
@pytest.mark.parametrize("column", ["share", "n_share"])
def test_incremental_composition_shares_sum_to_one(trial, name, column):
    out = incremental_composition(segment_effects(trial, "seg", "visit"), "seg")
    assert out.loc[out["comparison"] == name, column].sum() == pytest.approx(1.0)


# 방문 효과 0.75 - 0.25, 구매 효과 0.25 - 0, 비는 구매 효과 / 방문 효과
def test_funnel_ratio_ci_point_is_ratio_of_effects():
    arms = {
        1: ([1, 1, 1, 0], [1, 0, 0, 0]),
        0: ([0, 0, 1, 0], [0, 0, 0, 0]),
    }
    df = pd.DataFrame(
        [
            {"seg": "a", "treatment_id": t, "visit": v, "conversion": c}
            for t, (visit, conversion) in arms.items()
            for v, c in zip(visit * 5, conversion * 5, strict=True)
        ]
    )
    row = funnel_ratio_ci(df, "seg", 1, n_boot=50).iloc[0]
    expected = {"visit_effect": 0.5, "conversion_effect": 0.25, "conversion_per_visit": 0.5}
    assert {k: row[k] for k in expected} == pytest.approx(expected)


def test_threshold_effects_row_per_cell(trial):
    assert len(threshold_effects(trial, [50.0, 150.0])) == 4


def test_threshold_effects_zero_above_max(trial):
    out = threshold_effects(trial, [50.0, 150.0])
    assert np.abs(out.loc[out["threshold"] == 150.0, "effect"].to_numpy()).max() == 0


def test_stacked_means_labels_rows(trial):
    assert set(stacked_means(trial, ["seg"], ["visit"])["label"]) == {"seg: a", "seg: b"}


def test_stacked_effects_row_per_outcome(trial):
    assert len(stacked_effects(trial, ["seg"], ["visit", "spend"])) == 12


def test_effects_below_zero_keeps_only_clearly_negative_rows():
    effects = pd.DataFrame(
        {
            "comparison": ["Mens - None", "Mens - None", "Mens - None", "Mens - Womens"],
            "ci_high": [-0.01, 0.0, 0.02, -0.03],
        }
    )
    assert effects_below_zero(effects, ["Mens - None"])["ci_high"].tolist() == [-0.01]
