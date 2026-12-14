"""The approved Modified Alpha158 spec (Alpha158EGX). Needs Qlib, not the data."""
import re

import pytest

pytest.importorskip("qlib")

from qlib.contrib.data.loader import Alpha158DL

from egx_mi.features.handlers import ROLLING_WINDOWS, Alpha158EGX

KBAR = ["KMID", "KLEN", "KMID2", "KUP", "KUP2", "KLOW", "KLOW2", "KSFT", "KSFT2"]
PRICE = ["OPEN0", "HIGH0", "LOW0"]
ROLLING_OPS = ["ROC", "MA", "STD", "BETA", "RSQR", "RESI", "MAX", "MIN", "QTLU", "QTLD", "RANK",
               "RSV", "IMAX", "IMIN", "IMXD", "CORR", "CORD", "CNTP", "CNTN", "CNTD", "SUMP",
               "SUMN", "SUMD", "VMA", "VSTD", "WVMA", "VSUMP", "VSUMN", "VSUMD"]
WINDOWS = [5, 10, 20, 30, 60]
APPROVED_NAMES = KBAR + PRICE + [f"{op}{w}" for op in ROLLING_OPS for w in WINDOWS]


@pytest.fixture(scope="module")
def config():
    return Alpha158EGX.get_feature_config(None)


def test_exact_count_and_groups(config):
    fields, names = config
    assert len(fields) == len(names) == 157
    assert names[:9] == KBAR and names[9:12] == PRICE and len(names[12:]) == 145


def test_exact_names_and_order(config):
    assert config[1] == APPROVED_NAMES


def test_rolling_windows_are_exactly_the_approved_ones(config):
    assert ROLLING_WINDOWS == WINDOWS
    windows = sorted({int(re.search(r"(\d+)$", n).group(1)) for n in config[1][12:]})
    assert windows == WINDOWS


def test_no_vwap_anywhere(config):
    fields, names = config
    assert not any("VWAP" in n for n in names)
    assert not any("vwap" in f.lower() for f in fields)


def test_ohlcv_only(config):
    used = set(re.findall(r"\$(\w+)", " ".join(config[0])))
    assert used == {"open", "high", "low", "close", "volume"}


def test_same_expressions_as_original_alpha158_minus_vwap0(config):
    fields, names = Alpha158DL.get_feature_config(
        {"kbar": {}, "price": {"windows": [0], "feature": ["OPEN", "HIGH", "LOW", "VWAP"]}, "rolling": {}})
    original = [(f, n) for f, n in zip(fields, names) if n != "VWAP0"]
    fields, names = config
    normalized = []
    for field, name in zip(fields, names):
        if name.startswith(("VMA", "VSTD")):
            match = re.fullmatch(r"If\(\$volume==0, \$volume/\$volume, (.*)\)", field)
            assert match is not None
            field = match.group(1)
        normalized.append((field, name))
    assert normalized == original
