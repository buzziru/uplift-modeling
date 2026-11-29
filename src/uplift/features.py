from typing import Literal

import pandas as pd

NUMERIC = ["recency", "history", "mens", "womens", "newbie"]
CATEGORICAL = ["zip_code", "channel"]
PRODUCT_LABELS = {(1, 0): "mens_only", (0, 1): "womens_only", (1, 1): "both"}


def product_segment(df: pd.DataFrame) -> pd.Series:
    return pd.Series(
        [PRODUCT_LABELS[(m, w)] for m, w in zip(df["mens"], df["womens"], strict=True)],
        index=df.index,
        name="product",
    )


def feature_matrix(
    df: pd.DataFrame, product: Literal["flags", "segment"] = "flags"
) -> pd.DataFrame:
    dummies = pd.get_dummies(df[CATEGORICAL], drop_first=True, dtype=float)
    numeric = df[NUMERIC].astype(float)
    if product == "segment":
        segment = pd.get_dummies(
            product_segment(df), prefix="product", drop_first=True, dtype=float
        )
        numeric = pd.concat([numeric.drop(columns=["mens", "womens"]), segment], axis=1)
    return pd.concat([numeric, dummies], axis=1)
