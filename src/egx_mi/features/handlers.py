"""
Qlib feature handlers.

Model A uses Qlib's built-in Alpha158 (158 features from OHLCV).
Model B = Alpha158 + the news-sentiment features below. Everything else is identical,
so any difference in results comes from the news.
"""
from qlib.contrib.data.handler import Alpha158


class Alpha158Sentiment(Alpha158):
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
