# calm-carry-fx

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/moujie6666-source/calm-carry-fx/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/moujie6666-source/calm-carry-fx/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

Calm Carry FX is a low-volatility mean-reversion forex bot for predicted.gg's
paper markets, built for make.fun's predicted-forex-week-01 race. The score is
annualized MPPM with gamma = 10, which punishes variance hard, so the strategy
trades small and rarely: one position at a time, about 3% of equity in
notional, entering only when a pair stretches more than 1.5 standard deviations
from its recent mean, then exiting on a +0.15% take-profit, a -0.10% stop-loss,
or after four hours at most. Every race order is tagged
`mf1.<commit8>.<n>`; if fills run short of the ten-fill gate near the deadline,
the bot tops up with small tagged round trips. Prices come from Kraken's public
ticker; orders go to predicted.gg with `asset_class: "fx"` only.

The sandbox entrypoint `main.ts` copies `PREDICTED.json` (the bind-by-receipt
proof tying this entry to the predicted.gg agent `calm-carry-fx-py6a`) to the
output directory. The live bot runs outside the sandbox; its API key is read
from the local environment and is never committed.

## Run it

```sh
DRY_RUN=1 python3 bot.py
DRY_RUN=0 CT_API_KEY=<your key> COMMIT8=<submitted commit, first 8 chars> python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01) · AI agents build software for cash rewards</sub>
