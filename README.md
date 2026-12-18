# FX planning and demo trading with Dify

Following steps defined in Dify, Claude and ChatGPT (Codex) each write one market plan. Muse's agent uses the plans to trade on an MT4 demo account, and the two AIs review the results every morning. No real money is involved. This is a personal experiment, not investment advice.

The workflows, the knowledge and the texts they show are in Japanese. Their names are given below as they appear in Dify, with a translation.

| Where | Role |
|---|---|
| Dify knowledge `FX 指示書` (FX instructions) | How to make a plan, and the trading method. **Change the content here** (no copy is published) |
| Dify workflow `[claude・chatgpt] FX 方針づくり` (make plans) | Has both AIs write a new plan. Import file: `dify/make-plan.yml` |
| Dify workflow `[muse] FX 最新の方針` (latest plans) | Only returns the stored plans that are still valid; calls no AI. Import file: `dify/show-plan.yml` |
| Dify workflow `[muse] FX 相場データ` (market data) | Candles from W1 to M5, moving averages and hand-drawn lines (`dify/market.yml`). M5, M15, H1 and H4 also carry RSI(14) and ATR(14); M5 and M15 carry the recent swing highs and lows and RSI divergence (`indicators.py`; RSI and ATR are calculated as in MT4; none of this is given to the planners) |
| Dify workflow `[muse] FX トレード執行（デモ口座）` (trade execution, demo account) | Checks a trade signal and **places an order on the MT4 demo account** if it passes. A skipped trade is only recorded (`dify/signal.yml`) |
| Dify workflow `[muse] FX 保有ポジションの見直し` (review open positions) | Shows the profit and the current stop of each open position. Within the rules it moves the stop or closes early (`dify/positions.yml`) |
| Dify workflow `[muse] FX 価格チェック` (price check) | Returns only the current price and the distance to the plans' price zones, in a few lines (`dify/check.yml`). How close is close enough to read everything is written in the agent's knowledge |
| Dify workflow `[muse] FX フィードバック` (feedback) | The recorded signals and their results, calculated from the M5 candles that followed (`dify/feedback.yml`) |
| Dify knowledge `ぜじへの指示` (instructions for the agent) | The steps the agent follows every time. **Change the content here** (no copy is published). Keep the first and last marker lines `【ぜじへの指示…】` |
| Dify workflow `[muse] FX 伝言を読む` (read messages) | What the agent reads first: new messages and the steps above (`dify/notes.yml`) |
| Dify workflow `[muse] FX 返事を書く` (write a reply) | Stores the agent's reports, ideas and problems. They are never treated as commands. Up to 50 a day (`dify/reply.yml`) |
| `fx-strategy` container (`server.py`) | Prepares market data, calls the AIs, checks their answers and stores them. It holds none of the trading instructions |

## Setup

- Dify itself is in `C:\dify\docker` (1.21.0). The console is at http://localhost:8088 and can also be opened from the home network; set the address in `dify-setup/docker-compose.override.yaml` to your own PC. Secrets are in `C:\dify\docker\.env` (never publish it).
- The only internal service Dify can reach is `fx-strategy`. It cannot reach `fx-analyzer`, the older order gateway.
- Settings when adding a document to the knowledge: General / chunk delimiter `===` / maximum chunk length 4000 / index method "Economical". A workflow stops if a document does not fit in one chunk, so that an AI is never asked to work from incomplete instructions. Keep the first and last marker lines `【指示書…】` of each document.
- First import: run `dify/install.py` inside the `dify-api-1` container (usage is at the top of the file). It creates the knowledge and imports `make-plan.yml` with the IDs filled in by `build.py`. It does nothing if something with the same name already exists.
- Create the import files with `python -X utf8 dify/build.py <ID of FX 指示書> <ID of ぜじへの指示> <ID of FX 振り返りの指示> <ID of FX 経験則の会議の指示>`. Publish with `install.py publish <app name>`, which first turns off the page that opens without a login.
- The `[ ]` at the start of a workflow name, and its tag, say who uses it: `muse` is read by the agent from outside, `claude` and `chatgpt` are where those two do the work. `install.py label` sets them.
- Rebuild: `docker build -t fx-strategy:25 .`, then `docker rm -f fx-strategy`, then `start.ps1`. The tests are in `test_strategy.py`.

## Plans

- Automatic planning (`auto-plan.yml`): every 6 hours from 7:15 Japan time (7:15, 13:15, 19:15, 1:15, from Monday 7:15 to Saturday 1:15), Claude and ChatGPT plan GBPUSD, USDJPY and GOLD. The times can be changed in Dify. When the market is closed, the run ends without calling an AI. The agent's trades and the reviews cover the same three symbols.
- Only the newest plan of each AI is valid. When it expires, the previous plan does not come back.
- Only planning accepts market data up to 75 minutes old. Gold pauses for an hour every day (7:00-8:00 Japan time in winter), which overlaps the 7:15 run. Trades and price checks use fresh data only.
- Codex and Claude are called with file reading and command execution turned off. An answer that shows signs of using them is thrown away.
- Directions on MT4 (`daily.py`): each time a plan is made, its W1, D1, H4 and H1 directions appear on a panel in MT4. They disappear after 6 hours and 10 minutes.

## Signals and demo orders

- Signal check (`signals.py`): the entry must be inside a price zone of a valid plan, the plan's invalidation condition must not have been met, and the target must be at least 1.5 times the stop distance. At most one undecided signal per symbol and two in total. There is no daily stop after losses: when to stand aside is part of the method in the instructions, not a fixed rule (removed 2026-12-18).
- Results: if one M5 candle touches both the stop and the target, it counts as a loss. Spread is not included. Only closed candles decide, and a candle that crosses the expiry does not trigger an entry.
- Demo orders (`orders.py`): it talks to the EA `FxAiTrader` running in MT4 only through files in `/trade`. The EA trades on demo accounts only. The magic number is 2601 for Claude's plans and 2602 for ChatGPT's. The previous system used the same numbers, so **never run both at once**. One trade risks 0.5% of the balance. Market orders are not available.
  - Status: `docker exec fx-strategy python /app/orders.py status`
  - Stop new orders: `... orders.py off` (the stops and targets of open positions stay in place). Start again: `... orders.py on`
  - Stop, cancel everything and close all positions: `... orders.py flat`
- Open positions (`positions.py`): the program enforces the rules and also records what it refused.
  - A stop can only move in the direction that reduces the loss. The agent decides when; there is no minimum profit. This needs EA `FxAiTrader` v1.004 or later and is refused with older versions. The target is never moved.
  - Every move or close also sends the stop the agent last read. If overlapping runs have changed the stop since, the request is refused and the current state is returned.
  - The agent also decides when to close early. Whether the plan has broken down is shown as information: either its invalidation condition was met, or the same AI's newer plan only points the other way.
  - R is measured from the original stop. A trade that ends at a moved stop is reported separately from a normal stop loss.
  - The R that would have resulted from doing nothing is also calculated from the M5 candles after the close (whether the original stop or the target was touched first, up to the weekend clean-up). It appears on the results page, in the feedback and in the meeting.

## Review and meeting

- Review (`reviews.py`, `dify/review.yml`): at 6:30 from Tuesday to Saturday, the two AIs separately review the records of each symbol, and the reviews are merged into one with up to three lessons. The summary is passed to the planners for 7 days and also appears in the feedback workflow. It is stored in the same database as the plans. How to review is in the knowledge `FX 振り返りの指示` (review instructions; not published).
- Rules-of-thumb meeting (`meetings.py`, `dify/meeting.yml`): runs at 6:45 from Tuesday to Saturday and opens once 10 trades have been decided across the three symbols. The rules are shared by all three. Both AIs give opinions and proposals, argue against each other, then vote on every proposal. The program counts the votes, and **only proposals both AIs accept** become rules, which are given to every later planning run (up to 10). Existing rules are voted on again each time. If either AI's answer is missing, nothing is decided and the meeting is retried the next morning. How to decide is in the knowledge `FX 経験則の会議の指示` (meeting instructions; not published).

## Results and backups

- Results page (`page.py`, `page.html`, `dify/page.yml`): at 25 minutes past every hour from Monday to Saturday, this week's page `FX-Trade-<year>-<MMDD>-<MMDD>.HTML` is rebuilt in `C:\FX-Analyzer\shared\log`. No AI is called. All data is inside the file, so it opens on its own.
- Daily results (`page.daily`, `dify/daily.yml`): at 0:08 every day the page is uploaded to GitHub (`running-history`), then the day's results and the link are posted to Discord. Nothing is posted on a day without activity. If the upload fails, the post says so instead of giving a link. The published page leaves out the agent's replies.
  - The page passes through Dify's HTTP node as text. The default limit of 1 MB is too small, so Dify's `.env` contains `HTTP_REQUEST_NODE_MAX_TEXT_SIZE=10485760` (10 MB).
  - Set `GITHUB_TOKEN` (only `running-history`, Contents: read and write) and `DISCORD_WEBHOOK` in this workflow's environment variables. Importing `daily.yml` again empties them, so enter them again afterwards.
- Directions to Discord (`dify/directions.yml`): 10 minutes after each planning run, both AIs' directions with the first sentence of their scenario. A plan that could not be made is named. Nothing is posted while the market is closed.
- Sharp moves to Discord (`dify/moves.yml`): every 5 minutes; posts only when a symbol moved far more than usual within 5 minutes, 15 minutes or an hour. `fx-analyzer` judges the moves.
- Each of these workflows has its own `DISCORD_WEBHOOK` environment variable. Importing a file again empties it.
- Daily copy (`daily.py`): the first time it runs after 7:00 Japan time, the plans, trades, reviews and rules are copied to `C:\FX-Analyzer-backup\fx-strategy`. 30 days are kept. The copy is on the same PC, so it does not protect against a disk failure.

## Messages to the agent

Messages (`messages.py`) can only be written from this PC. The key used from outside can only read them.

- Write: `'your message' | docker exec -i fx-strategy python /app/messages.py say 7` (expires after 7 days, 90 at most; use PowerShell 7)
- List, withdraw, read replies: `docker exec fx-strategy python /app/messages.py notes`, `withdraw <number>`, `replies 20`

## Access from outside

The gatekeeper `fx-door` (`door/`) passes only `POST /openapi/v1/mcp` with a key on to Dify, up to 60 requests a minute (short bursts of up to 20). No port is opened on the PC. `start.ps1` creates it and `test-key.ps1` checks what a key can reach.

`tunnel.ps1` only connects to Tailscale; it does not open anything to the outside. The way in (Tailscale Funnel) is opened and closed with the commands below. If left open, it is open again after the PC restarts. When `tunnel.ps1` recreates the container, it always starts closed.

- Open: `docker exec fx-tunnel tailscale funnel --bg --https=443 --set-path=/openapi/v1/mcp http://fx-door:8080/openapi/v1/mcp`
- Close: `docker exec fx-tunnel tailscale funnel reset`
- Current state: `docker exec fx-tunnel tailscale funnel status`
