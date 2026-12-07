import pandas as pd

from egx_mi.features.qlib_export import merge_ranges
from egx_mi.ingestion.quant.load_quant_data import PERIOD_FROM_FOLDER, parse_volume


def test_period_name_from_folder():
    assert PERIOD_FROM_FOLDER.match("Post_Feb_2024_2024-02-01_to_2024-07-31").group(1) == "Post_Feb_2024"
    assert PERIOD_FROM_FOLDER.match("Pre_Feb_2022_2021-08-01_to_2022-01-31").group(1) == "Pre_Feb_2022"


def test_parse_volume():
    assert parse_volume("154.98M") == 154_980_000
    assert parse_volume("1.2B") == 1_200_000_000
    assert parse_volume("1,234") == 1234
    assert parse_volume(None) is None


def test_membership_windows_are_merged():
    df = pd.DataFrame({
        "symbol": ["ABUK", "ABUK", "ABUK"],
        "start_date": ["2021-08-01", "2022-02-01", "2024-02-01"],
        "end_date": ["2022-01-31", "2022-07-31", "2024-07-31"],
    })
    m = merge_ranges(df)
    assert len(m) == 2                                   # back-to-back joined, gap kept
    assert str(m.iloc[0].end_date.date()) == "2022-07-31"
