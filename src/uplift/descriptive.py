import numpy as np
import pandas as pd

QUANTILES = {"p50": 0.5, "p90": 0.9, "p99": 0.99}


def numeric_summary(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    rows = []
    for col in cols:
        x = df[col]
        mode = x.mode().iloc[0]
        rows.append(
            {
                "column": col,
                "mean": x.mean(),
                "std": x.std(),
                "min": x.min(),
                **{name: x.quantile(q) for name, q in QUANTILES.items()},
                "max": x.max(),
                "mode": mode,
                "mode_share": (x == mode).mean(),
            }
        )
    return pd.DataFrame(rows)


def category_shares(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    out = pd.concat(
        [
            df[col]
            .value_counts()
            .sort_index()
            .rename_axis("level")
            .reset_index(name="n")
            .assign(column=col, share=lambda d: d["n"] / d["n"].sum())
            for col in cols
        ],
        ignore_index=True,
    )
    return pd.DataFrame(out, columns=["column", "level", "n", "share"])


def outcome_summary(df: pd.DataFrame, by: str) -> pd.DataFrame:
    rows = []
    for key, g in df.groupby(by):
        buyers = g.loc[g["spend"] > 0, "spend"]
        rows.append(
            {
                by: key,
                "n": len(g),
                "visit_rate": g["visit"].mean(),
                "conversion_rate": g["conversion"].mean(),
                "buyers": len(buyers),
                "spend_mean": g["spend"].mean(),
                "buyer_spend_mean": buyers.mean(),
                **{f"buyer_{name}": buyers.quantile(q) for name, q in QUANTILES.items()},
                "buyer_min": buyers.min(),
                "buyers_at_min_share": (buyers == buyers.min()).mean(),
                "buyer_max": buyers.max(),
                "buyers_at_max": int((buyers == buyers.max()).sum()),
            }
        )
    return pd.DataFrame(rows)


def cramers_v(x: pd.Series, y: pd.Series) -> float:
    table = pd.crosstab(x, y).to_numpy()
    n = table.sum()
    expected = table.sum(axis=1, keepdims=True) * table.sum(axis=0, keepdims=True) / n
    chi2 = ((table - expected) ** 2 / expected).sum()
    return float(np.sqrt(chi2 / n / (min(table.shape) - 1)))


def cramers_v_matrix(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        [[cramers_v(pd.Series(df[a]), pd.Series(df[b])) for b in cols] for a in cols],
        index=cols,
        columns=cols,
    )


def segment_profile(df: pd.DataFrame, by: str) -> pd.DataFrame:
    return (
        df.groupby(by)
        .agg(
            n=("history", "size"),
            history_min=("history", "min"),
            history_median=("history", "median"),
            history_max=("history", "max"),
            history_mean=("history", "mean"),
            recency_mean=("recency", "mean"),
            newbie_share=("newbie", "mean"),
            multichannel_share=("channel", lambda s: (s == "Multichannel").mean()),
        )
        .reset_index()
    )


def profile_above_floor(df: pd.DataFrame, by: str, level: str) -> pd.DataFrame:
    floor = df.loc[df[by] == level, "history"].min()
    out = segment_profile(pd.DataFrame(df[df["history"] >= floor]), by).assign(history_floor=floor)
    level_median = out.loc[out[by] == level, "history_median"].iloc[0]
    return out.assign(level_median_ratio=level_median / out["history_median"])


def share_table(df: pd.DataFrame, row: str, col: str) -> pd.DataFrame:
    table = pd.crosstab(df[row], df[col], normalize="index")
    table.columns = [f"{col}={v}" for v in table.columns]
    return table


def spearman_matrix(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    data = pd.DataFrame(df[cols])
    if "history_segment" in cols:
        data["history_segment"] = data["history_segment"].str[0].astype(int)
    return data.corr(method="spearman")
