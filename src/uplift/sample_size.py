import numpy as np
import pandas as pd

from uplift.randomization import Z80, Z95


def n_per_arm(sd: float, mde: float) -> int:
    return int(np.ceil(2 * ((Z95 + Z80) * sd / mde) ** 2))


def buyer_sample_size(df: pd.DataFrame, mde: float) -> pd.DataFrame:
    buyer_sd = df.loc[df["spend"] > 0, "spend"].std()
    conversion = df.loc[df["treatment_id"] > 0, "conversion"].mean()
    buyers = n_per_arm(buyer_sd, mde)
    arm_sizes = df["treatment_id"].value_counts()
    return pd.DataFrame(
        [
            {
                "mde": mde,
                "buyer_spend_sd": buyer_sd,
                "buyers_per_arm": buyers,
                "mailed_conversion": conversion,
                "customers_per_arm": buyers / conversion,
                "current_customers_per_arm_min": int(arm_sizes.min()),
                "current_customers_per_arm_max": int(arm_sizes.max()),
            }
        ]
    )
