# Issue 41 council packet

Internal. Not the public letter. Freeze 1 January 2027, 14:01:11 UTC (8:01 a.m. Central), New Year's Day, US cash market closed. Emily's file was not edited. research/forecast-ledger.csv was not edited.

## Scorecard

| Date | Frozen BTC | What we said | Next gate | Tail assumption | Invalidation | What happened afterward |
|---|---|---|---|---|---|---|
| Issue 40 · 25 Dec | Coinbase $49,724.79 | $50,000 wick printed, close did not. WAIT. 8/26/58/8. Do not appoint the 25 Dec wick. Do not appoint the 5 Dec low. | UTC close above $50,000, or completed closes that stay under it. | Close under $40,810.66. $35,000 not appointed. | Close above $50,000 kills the under-$50k path. Close above $57,717.55 reopens the July low. A wick is not a close. | Seven Coinbase closes, 25–31 Dec, stayed under $50,000. Five of those days traded it. 25 Dec close $49,873.28, high $50,681.33. 30 Dec close $49,949.03. 31 Dec high $51,656.60, close $49,315.76. HY OAS 3.53% on 24 Dec, 3.56% on 30 Dec. Farside 28 Dec +$147.8 million. |

## Freeze, retrieved

- Coinbase ticker 14:01:11Z: $49,506.56. Partial 1 Jan range $49,020.40–$49,596.25. Not a close. Unfinished high has not traded $50,000.
- Completed Coinbase closes: 25 Dec $49,873.28, 26 Dec $49,303.86, 27 Dec $49,249.08, 28 Dec $48,964.52, 29 Dec $48,029.25, 30 Dec $49,949.03, 31 Dec $49,315.76.
- Series difference, not a revision: this pull's 5 Dec low is $40,787.96 against Issue 38's $40,810.66. Door left at $40,810.66. No later low under either figure. Nearest later low remains 16 Dec $42,450.00.
- SMA20/50/100/200 through 31 Dec: $47,342.73 / $53,520.48 / $67,320.45 / $68,015.73. RSI14 48.43. MACD about −$1,056, histogram +$899. SMA20 through 24 Dec $46,526.10, matching Issue 40.
- HY OAS: 23 Dec 3.55, 24 Dec 3.53, 28 Dec 3.52, 29 Dec 3.51, 30 Dec 3.56. CCC 13.32 on 23 Dec, 13.44 on 30 Dec. IG 0.96 on 30 Dec. 31 Dec missing.
- Cash 31 Dec: S&P 7,265.61 (−2.22% vs 24 Dec 7,430.93). Nasdaq 24,493.17. HYG 75.58. VIX 17.69. 1 Jan is a cash holiday.
- Treasury 31 Dec: 2y 4.98, 10y 5.21, 30y 5.59, 3m 4.46. SOFR 4.20 on 30 Dec (p99 4.29, $3,247B). ON RRP $22.276B on 31 Dec, $0.850B on 24 Dec.
- EIA Brent $88.09 on 29 Dec. Yahoo front-month Brent 31 Dec $90.33 is a different instrument. hormuz.now 13:58Z: 7 AIS crossings / 24h, 7.0/day 7-day average, 192 waiting. Not a strike count.
- Farside retrieved. 28 Dec +$147.8 million. 29 Dec −$12.7 million. 30 Dec +$53.2 million. 31 Dec row has a dash. Cumulative cell $49,301 million.
- OKX: last finished bucket 31 Dec 16:00Z, 35,072.24 BTC. This pull's 24 Dec 16:00Z row is 35,070.17 BTC. Issue 40 recorded 35,232.91. Not revised. Live 14:01Z 35,073.29 BTC, about $1.738B. Funding +0.0024% current, settled +0.0034%. Account ratio 2.05 at 13:00Z.
- Deribit index $49,508.65 at 14:01Z. 2 Jan future not annualized. 29 Jan 2027 mark $49,692.54. About +4.89% annualized over 27.75 days, +0.43 pp vs the 4.46% bill. DVOL 13:00Z close 57.60. Put/call OI 0.77.
- Fear & Greed 1 Jan stamp 19. Dominance 54.32% at 13:58Z. Stables $278.618B on 31 Dec.
- Strategy 8-K 28 Dec: no bitcoin bought or sold, holdings 855,000, STRC repurchase $242.6M. Filing does not cover 28 Dec–1 Jan.
- FOMC minutes, 8–9 Dec: almost all participants judged further increases likely. Next scheduled meeting 26–27 Jan.

## Lenses

Price: the written $50,000 test did not print a close. Seven completed closes stayed under it. Five of those days traded it. 30 Dec missed the close by $50.97. 31 Dec wicked to $51,656.60 and closed at $49,315.76. Volume stayed under the prior 30-day average.

Macro: the 24 Dec OAS row Issue 40 was missing printed 3.53%, inside 3.76%. The latest row is 3.56%, still inside. Cash equities fell while Bitcoin finished the week about flat. The 10-year rose 17 basis points. 1 Jan is a cash holiday.

Flows: retrieved. Three completed sessions, 28–30 Dec, netted +$188.3 million. The 31 Dec row is not finished.

Options: January basis is a small premium to spot and a small premium to the bill. No gamma claim.

On-chain: not pulled.

Credit of the treasury company: the 21–27 Dec filing reports no bitcoin purchase and no bitcoin sale. The equity proceeds went to the preferred and to cash. That is the filing. It is not a close.

## Red team

First pass: 8% July-low reclaim, 22% above $50,000 only, 62% under $50,000, 8% tail. The above-$50,000 path was marked down from Issue 40's 26% because seven more closes stayed under the round number.

Attack: the kill Issue 40 wrote is a completed close. That close has not printed. 30 Dec missed $50,000 by $50.97. Five of seven days traded it. Marking the reclaim weight down as if the level were distant repeats a different error: treating a failed close as distance. The 24 Dec OAS row printed inside 3.76%. The latest row is still inside. Open interest on this pull was about flat across the week. That is not a close and not a tail print. Cutting the tail because spot is farther from $40,810.66 ignores the 10-year, the VIX, and MOVE. Raising the tail because the 31 Dec wick failed appoints a rejection that is already a close under $50,000, not a close under the low.

Result: 2 points off under $50,000, onto above $50,000. July left at 8%. Tail left at 8%. Final 8 / 24 / 60 / 8.

## Synthesis

Public call: the wick came back. The close did not. Credit stayed inside 3.76%. WAIT. Do not appoint the 31 Dec wick as a reclaim. Do not appoint $40,810.66. Do not appoint $35,000. Do not revise Issue 38's or Issue 40's doors where this pull differs by cents or by a bucket clock.
