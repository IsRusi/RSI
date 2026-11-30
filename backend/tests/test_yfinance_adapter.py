"""Адаптер yfinance без сети: проверяем разбор DataFrame формата yf.download."""
from datetime import date

import pandas as pd

from app.infrastructure.providers.yfinance_prices import YFinancePriceProvider


def make_frame(tickers):
    index = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    cols = pd.MultiIndex.from_product([tickers, ["Open", "High", "Low", "Close", "Volume"]])
    data = {}
    for t_i, t in enumerate(tickers):
        base = 100 + t_i * 10
        data[(t, "Open")] = [base, base + 1, base + 2]
        data[(t, "High")] = [base + 1, base + 2, base + 3]
        data[(t, "Low")] = [base - 1, base, base + 1]
        data[(t, "Close")] = [base + 0.5, float("nan"), base + 2.5]  # пропуск — торгов не было
        data[(t, "Volume")] = [1000, 0, 3000]
    return pd.DataFrame(data, index=index, columns=cols)


def provider_returning(frame):
    class P(YFinancePriceProvider):
        def _download(self, tickers, start):
            self.last_args = (tickers, start)
            return frame
    return P(backoff_seconds=0, sleep=lambda s: None)


def test_multi_ticker_frame_is_split_and_nan_rows_dropped():
    provider = provider_returning(make_frame(["AAA", "BBB"]))
    result = provider.fetch_daily_candles(["AAA", "BBB"], None)

    assert set(result) == {"AAA", "BBB"}
    assert [c.date for c in result["AAA"]] == [date(2024, 1, 2), date(2024, 1, 4)]
    assert result["BBB"][0].close == 110.5
    assert result["AAA"][1].volume == 3000


def test_single_ticker_multiindex_frame():
    provider = provider_returning(make_frame(["AAA"]))
    assert len(provider.fetch_daily_candles(["AAA"], date(2024, 1, 1))["AAA"]) == 2


def test_single_ticker_flat_frame():
    flat = make_frame(["AAA"])["AAA"]
    assert len(provider_returning(flat).fetch_daily_candles(["AAA"], None)["AAA"]) == 2


def test_unknown_ticker_and_failed_download_are_skipped():
    assert provider_returning(make_frame(["AAA"])).fetch_daily_candles(["AAA", "ZZZ"], None).keys() == {"AAA"}
    assert provider_returning(None).fetch_daily_candles(["AAA"], None) == {}
    assert provider_returning(pd.DataFrame()).fetch_daily_candles(["AAA"], None) == {}


def test_download_retries_then_gives_up(monkeypatch):
    import app.infrastructure.providers.yfinance_prices as mod

    calls = []
    def boom(*a, **k):
        calls.append(1)
        raise RuntimeError("rate limited")
    monkeypatch.setattr(mod.yf, "download", boom)
    sleeps = []
    provider = YFinancePriceProvider(retries=3, backoff_seconds=1, sleep=sleeps.append)

    assert provider.fetch_daily_candles(["AAA"], None) == {}
    assert len(calls) == 3 and sleeps == [1, 2]

def test_tickers_missing_from_batch_are_retried_once():
    calls = []

    class P(YFinancePriceProvider):
        def _download(self, tickers, start):
            calls.append(list(tickers))
            return make_frame(["AAA"]) if len(calls) == 1 else make_frame(["BBB"])

    result = P(backoff_seconds=0, sleep=lambda s: None).fetch_daily_candles(["AAA", "BBB"], None)

    assert set(result) == {"AAA", "BBB"} and calls == [["AAA", "BBB"], ["BBB"]] 