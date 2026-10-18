"""공포탐욕 매매 백테스트: 지수(^IXIC, ^GSPC) 전체 구간.

사용법:
  pip install yfinance pandas numpy
  python backtest_fear_greed.py                      # 합성 지수(프록시) 사용
  python backtest_fear_greed.py --fg cnn_fg.csv      # CNN 지수 CSV(date,value) 사용 (2011~ 구간만)

CNN Fear & Greed 는 2011년 이후만 존재하므로 기본값은 VIX/RSI/이평/52주 위치로 만든 합성 지수다.
합성 지수의 분포는 CNN 과 다르므로 10/70 임계값 외에 여러 임계값도 같이 출력한다.
"""
import argparse
import numpy as np
import pandas as pd
import yfinance as yf

TICKERS = {"NASDAQ": "^IXIC", "S&P500": "^GSPC"}


def pct_rank(s):
    return s.expanding(min_periods=252).apply(lambda x: (x[:-1] < x[-1]).mean() if len(x) > 1 else np.nan, raw=True) * 100


def rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def synthetic_index(c, vix):
    ma = c / c.rolling(125).mean()
    pos = (c - c.rolling(252).min()) / (c.rolling(252).max() - c.rolling(252).min())
    parts = [pct_rank(ma), pct_rank(pos), pct_rank(rsi(c)), 100 - pct_rank(vix)]
    return pd.concat(parts, axis=1).mean(axis=1)


def run(c, sig, buy, sell):
    """sig<=buy 면 매수, sig>=sell 이면 전량 매도(현금), 그 사이는 직전 포지션 유지. 신호는 다음날 수익률에 반영."""
    pos = pd.Series(np.nan, index=c.index)
    pos[sig <= buy] = 1
    pos[sig >= sell] = 0
    pos = pos.ffill().fillna(0).shift(1).fillna(0)
    ret = c.pct_change().fillna(0) * pos
    return ret, pos


def stats(ret):
    eq = (1 + ret).cumprod()
    yrs = len(ret) / 252
    return dict(total=eq.iloc[-1] - 1, cagr=eq.iloc[-1] ** (1 / yrs) - 1, mdd=(eq / eq.cummax() - 1).min())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fg")
    ap.add_argument("--start", default="1985-01-01")
    a = ap.parse_args()
    vix = yf.download("^VIX", start="1990-01-01", auto_adjust=True, progress=False)["Close"].squeeze()
    rows = []
    for name, tk in TICKERS.items():
        c = yf.download(tk, start=a.start, auto_adjust=True, progress=False)["Close"].squeeze().dropna()
        if a.fg:
            sig = pd.read_csv(a.fg, parse_dates=[0], index_col=0).iloc[:, 0].reindex(c.index).ffill()
            c = c[sig.notna()]
            sig = sig.dropna()
        else:
            sig = synthetic_index(c, vix.reindex(c.index).ffill()).dropna()
            c = c.loc[sig.index]
        bh = stats(c.pct_change().fillna(0))
        print(f"\n== {name} {c.index[0].date()} ~ {c.index[-1].date()}  Buy&Hold CAGR {bh['cagr']:.1%} MDD {bh['mdd']:.1%}")
        print(f"신호 분포: min {sig.min():.0f}, 5% {sig.quantile(.05):.0f}, 95% {sig.quantile(.95):.0f}, max {sig.max():.0f}")
        for buy, sell in [(10, 70), (20, 70), (20, 80), (25, 75), (30, 70), (10, 90)]:
            r, p = run(c, sig, buy, sell)
            s = stats(r)
            trades = int((p.diff() == 1).sum())
            rows.append(dict(index=name, buy=buy, sell=sell, trades=trades, in_market=f"{p.mean():.0%}",
                             total=f"{s['total']:.0%}", cagr=f"{s['cagr']:.1%}", mdd=f"{s['mdd']:.1%}"))
        # 규칙별 매수/매도 일자
        r, p = run(c, sig, 10, 70)
        ev = p.diff().dropna()
        print("(10,70) 진입:", [d.strftime("%Y-%m-%d") for d in ev[ev == 1].index])
        print("(10,70) 청산:", [d.strftime("%Y-%m-%d") for d in ev[ev == -1].index])
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
