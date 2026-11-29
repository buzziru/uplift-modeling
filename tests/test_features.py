import pandas as pd

from uplift.features import product_segment


def test_product_segment_labels_each_combination():
    df = pd.DataFrame({"mens": [1, 0, 1], "womens": [0, 1, 1]})
    assert product_segment(df).tolist() == ["mens_only", "womens_only", "both"]
