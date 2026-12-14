"""
Qlib feature handlers.

Model A uses Alpha158EGX: Qlib's Alpha158 without its one VWAP feature (157 features
from OHLCV). EGX daily data has no traded value, so there is no real VWAP; we exclude
VWAP0 rather than invent a proxy.
Model B = Alpha158EGX + the news-sentiment features below. Everything else is identical,
so any difference in results comes from the news.
"""
from qlib.contrib.data.handler import Alpha158
from qlib.contrib.data.loader import Alpha158DL

ROLLING_WINDOWS = [5, 10, 20, 30, 60]      # approved spec; also Qlib 0.9.7's default


class Alpha158EGX(Alpha158):
    """Alpha158 minus VWAP0 (157 features): 9 k-bar, OPEN0/HIGH0/LOW0, 29 rolling
    operators x 5 windows. Same expressions, names and order as Qlib's Alpha158."""

    def get_feature_config(self):
        conf = {
            "kbar": {},
            "price": {"windows": [0], "feature": ["OPEN", "HIGH", "LOW"]},
            "rolling": {"windows": ROLLING_WINDOWS},   # explicit, not Qlib's default
        }
        fields, names = Alpha158DL.get_feature_config(conf)
        # VMA/VSTD are normalized by current-session volume. At zero current
        # volume those ratios are undefined; return NaN rather than the large
        # finite value produced by the inherited epsilon-only denominator.
        # Qlib's If operator preserves the original expression for nonzero
        # volume. The NaN branch uses 0/0 only when current volume is zero.
        for index, name in enumerate(names):
            if name.startswith(("VMA", "VSTD")):
                fields[index] = (
                    f"If($volume==0, $volume/$volume, {fields[index]})"
                )
        return fields, names


class Alpha158Sentiment(Alpha158EGX):
    def get_feature_config(self):
        fields, names = super().get_feature_config()
        fields += [
            "$sent_mean",                                   # today's average sentiment (0 = no news)
            "Mean($sent_mean, 5)",                          # last week
            "Mean($sent_mean, 20)",                         # last month
            "Sum($news_count, 5)",                          # how much news (attention)
            "Sum($news_count, 20)",
            "$sent_mean - Mean($sent_mean, 20)",            # sentiment change vs normal
        ]
        names += ["SENT", "SENT_MA5", "SENT_MA20", "NEWS5", "NEWS20", "SENT_SURPRISE"]
        return fields, names
