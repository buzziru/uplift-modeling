import math

import pandas as pd
import pytest

from uplift.sample_size import (
    buyer_sample_size,
    n_per_arm,
)


# 2((z_0.975 + z_0.8) sd / mde)^2 = 2(1.96 + 0.84)^2 = 15.7, 올려서 16
def test_n_per_arm_matches_formula():
    assert n_per_arm(sd=1.0, mde=1.0) == 16


BUYERS = pd.DataFrame(
    {
        "treatment_id": [0, 0, 1, 1, 2, 2, 2],
        "conversion": [1, 0, 1, 0, 0, 0, 0],
        "spend": [10.0, 0, 30.0, 0, 0, 0, 0],
    }
)


def test_buyer_sample_size_sizes_buyers_by_buyer_spend_sd():
    row = buyer_sample_size(BUYERS, 10.0).iloc[0]
    assert row["buyers_per_arm"] == n_per_arm(sd=math.sqrt(200), mde=10.0)


def test_buyer_sample_size_doubles_customers_when_mailed_conversion_halves():
    mailed_no_buy = pd.DataFrame(
        {"treatment_id": [1] * 5, "conversion": [0] * 5, "spend": [0.0] * 5}
    )
    rows = [
        buyer_sample_size(df, 10.0).iloc[0]["customers_per_arm"]
        for df in (BUYERS, pd.concat([BUYERS, mailed_no_buy], ignore_index=True))
    ]
    assert rows[1] == pytest.approx(2 * rows[0])


def test_buyer_sample_size_reports_current_arm_size_range():
    row = buyer_sample_size(BUYERS, 10.0).iloc[0]
    assert (row["current_customers_per_arm_min"], row["current_customers_per_arm_max"]) == (2, 3)
