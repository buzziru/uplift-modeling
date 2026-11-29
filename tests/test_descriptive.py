import numpy as np
import pandas as pd
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from uplift.descriptive import (
    category_shares,
    cramers_v,
    cramers_v_matrix,
    numeric_summary,
    outcome_summary,
    profile_above_floor,
    segment_profile,
    share_table,
    spearman_matrix,
)


def test_numeric_summary_reports_mode_share():
    df = pd.DataFrame({"h": [29.99, 29.99, 29.99, 50.0, 100.0]})
    row = numeric_summary(df, ["h"]).iloc[0]
    expected = {"mode": 29.99, "mode_share": 0.6, "min": 29.99, "max": 100.0}
    assert {k: row[k] for k in expected} == pytest.approx(expected)


def test_category_shares_counts_each_level():
    out = category_shares(pd.DataFrame({"a": ["x", "y", "x", "x"]}), ["a"])
    assert out.set_index("level")["n"].to_dict() == {"x": 3, "y": 1}


@st.composite
def category_frames(draw, min_levels=1):
    n = draw(st.integers(min_value=2, max_value=30))
    k = draw(st.integers(min_value=1, max_value=3))
    levels = st.sampled_from(["x", "y", "z"])
    df = pd.DataFrame({f"c{j}": draw(st.lists(levels, min_size=n, max_size=n)) for j in range(k)})
    assume(all(df[c].nunique() >= min_levels for c in df.columns))
    return df


SHARE_FRAMES = [
    pd.DataFrame({"a": ["x", "x"]}),
    pd.DataFrame({"a": ["x", "y", "x"]}),
    pd.DataFrame({"a": ["x", "y", "z"], "b": ["x", "x", "x"], "c": ["y", "z", "z"]}),
]


@pytest.mark.parametrize("df", SHARE_FRAMES, ids=["one_level", "two_levels", "three_columns"])
def test_category_shares_sum_to_one_per_column(df):
    out = category_shares(df, list(df.columns))
    assert pd.Series(out.groupby("column")["share"].sum()).tolist() == pytest.approx(
        [1.0] * df.shape[1]
    )


@pytest.mark.parametrize("df", SHARE_FRAMES, ids=["one_level", "two_levels", "three_columns"])
def test_category_shares_counts_sum_to_rows_per_column(df):
    out = category_shares(df, list(df.columns))
    assert pd.Series(out.groupby("column")["n"].sum()).tolist() == [len(df)] * df.shape[1]


def test_outcome_summary_buyer_stats_use_only_positive_spend():
    df = pd.DataFrame(
        {
            "t": [0, 0, 0, 1, 1, 1],
            "visit": [1, 1, 0, 1, 1, 1],
            "conversion": [1, 0, 0, 1, 1, 0],
            "spend": [50.0, 0, 0, 100.0, 100.0, 0],
        }
    )
    out = outcome_summary(df, "t").set_index("t")
    expected = pd.DataFrame(
        {
            "visit_rate": [2 / 3, 1.0],
            "buyers": [1, 2],
            "spend_mean": [50.0 / 3, 200.0 / 3],
            "buyer_spend_mean": [50.0, 100.0],
            "buyers_at_max": [1, 2],
        },
        index=pd.Index([0, 1], name="t"),
    )
    pd.testing.assert_frame_equal(
        pd.DataFrame(out[list(expected.columns)]), expected, check_dtype=False
    )


CRAMER_A = pd.Series(["x", "y"] * 50)


@pytest.mark.parametrize(
    ("b", "v"),
    [(CRAMER_A, 1.0), (pd.Series(["p"] * 50 + ["q"] * 50), 0.0)],
    ids=["identical", "independent"],
)
def test_cramers_v_boundary_value(b, v):
    assert cramers_v(CRAMER_A, b) == pytest.approx(v)


@settings(max_examples=30, deadline=None)
@given(category_frames(min_levels=2))
def test_cramers_v_stays_within_unit_interval(df):
    v = cramers_v(df.iloc[:, 0], df.iloc[:, -1])
    assert -1e-12 <= v <= 1 + 1e-12


@settings(max_examples=15, deadline=None)
@given(category_frames(min_levels=2))
def test_cramers_v_matrix_is_symmetric(df):
    m = cramers_v_matrix(df, list(df.columns)).to_numpy()
    assert np.allclose(m, m.T)


@settings(max_examples=15, deadline=None)
@given(category_frames(min_levels=2))
def test_cramers_v_matrix_diagonal_is_one(df):
    m = cramers_v_matrix(df, list(df.columns)).to_numpy()
    assert np.allclose(np.diag(m), 1.0)


def test_segment_profile_shares():
    df = pd.DataFrame(
        {
            "g": ["a", "a", "b"],
            "history": [50.0, 150.0, 300.0],
            "recency": [1, 3, 5],
            "newbie": [1, 0, 1],
            "channel": ["Web", "Multichannel", "Phone"],
        }
    )
    out = segment_profile(df, "g").set_index("g")
    expected = pd.DataFrame(
        {"n": [2, 1], "history_median": [100.0, 300.0], "multichannel_share": [0.5, 0.0]},
        index=pd.Index(["a", "b"], name="g"),
    )
    pd.testing.assert_frame_equal(
        pd.DataFrame(out[list(expected.columns)]), expected, check_dtype=False
    )


def test_share_table_labels_columns_with_variable_name():
    df = pd.DataFrame({"mens": [1, 1, 0, 0], "womens": [0, 1, 1, 1]})
    expected = pd.DataFrame(
        {"womens=0": [0.0, 0.5], "womens=1": [1.0, 0.5]}, index=pd.Index([0, 1], name="mens")
    )
    pd.testing.assert_frame_equal(
        share_table(df, "mens", "womens"), expected, check_names=False, check_like=True
    )


def test_spearman_matrix_ranks_history_segment():
    df = pd.DataFrame(
        {"history": [10.0, 150.0, 300.0], "history_segment": ["1) a", "2) b", "3) c"]}
    )
    out = spearman_matrix(df, ["history", "history_segment"])
    assert out.loc["history", "history_segment"] == pytest.approx(1.0)


def test_profile_above_floor_uses_level_minimum():
    df = pd.DataFrame(
        {
            "p": ["both", "both", "one", "one", "one"],
            "history": [200.0, 400.0, 30.0, 250.0, 500.0],
            "recency": [1, 2, 3, 4, 5],
            "newbie": [0, 1, 0, 1, 0],
            "channel": ["Web"] * 5,
        }
    )
    out = profile_above_floor(df, "p", "both").set_index("p")
    expected = pd.DataFrame(
        {"n": [2, 2], "history_floor": [200.0, 200.0], "level_median_ratio": [1.0, 300.0 / 375.0]},
        index=pd.Index(["both", "one"], name="p"),
    )
    pd.testing.assert_frame_equal(
        pd.DataFrame(out[list(expected.columns)]), expected, check_dtype=False
    )
