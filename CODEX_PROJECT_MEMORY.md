# Project Memory

## Purpose

Niki Smart Tools is a local-first A-share/ETF research and decision-discipline workspace. It must never connect to a broker or place orders.

## Important Paths

- Main radar: `monitor.py`
- Event research: `python -m tools.event_watch` reads public `event_watch` entries from `watchlists/whole_market_watchlist.json`. The whole-market report saves active observations and dated evidence in its snapshot and history. Keep news and market comparisons separate from trade eligibility.
- Dashboard generator: `tools/local_dashboard.py`
- Local market route: `tools/a_stock_market_data.py` and `tools/a_stock_radar_snapshot.py`
- Private runtime data: `data/` and `portfolio.local.json` (ignored by Git)

## Current Safety Rules

- New entries require: complete broad-market scan, fresh valid local broker snapshot, and fresh local A-share route snapshot.
- Existing holdings can still be reviewed while the new-entry gate is blocked.
- The market route is Tencent quote -> TDX/mootdx daily bars -> Tencent qfq daily bars -> AKShare fallback.
- `requirements-a-stock.txt` includes `akshare==1.20.88` and `mootdx==0.11.7`. Radar and workbench launchers prefer `.venv-a-stock` unless `A_STOCK_PYTHON` overrides it.
- AKShare 1.20.46 renamed the stock daily endpoint to `stock_zh_a_hist_em`. The router supports older local installs via `stock_zh_a_hist` and uses `fund_etf_hist_em` for ETFs. Convert stock dates to strings and missing numeric values to null before saving JSON snapshots.
- The dashboard refresh action independently selects the same `A_STOCK_PYTHON` / `.venv-a-stock` route, so an older dashboard process cannot silently fall back to a Python environment without `mootdx`.
- `data/broker_account_snapshots.json` is historical and may be malformed; use `data/broker_account_snapshots.local.json` for current manual snapshots.
- `data/trade_journal.local.csv` is an optional ignored local ledger of user-confirmed fills. The dashboard reconciles its latest entry against the latest broker snapshot; it is never sent to GitHub or cloud email.
- The local dashboard is named "Niki 投资决策工作台". Its default order is account snapshot -> holding risk -> market observation -> post-close research.
- The dashboard must visibly downgrade stale broker snapshots; never treat an old screenshot as a current executable position.
- The local-only `risk_budget` policy is rendered before holdings and candidates. It calculates a single-trial loss budget, trial-capital limit, cumulative trial-capital limit, and daily/monthly stop lines. Profit targets never open a trade; a stale broker snapshot or closed market gate sets the available trial amount to zero.
- Candidate research now passes through `data/research_evidence.local.json`: original sources/time, supply-demand thesis, counter-evidence, trigger/invalidation, and separate data/logic checks are required before a card can be submitted for human review. `data/trade_attributions.local.csv` records market, selection, entry, sizing, exit, or discipline attribution for every locally confirmed fill.
- Options are research/simulation only and do not appear in the daily dashboard flow. Xingyao is local optional research; iFind is off by default. Neither belongs in the default refresh path or GitHub Actions.
- GitHub Actions only creates a public A-share market-snapshot artifact. It must not receive broker snapshots, Xingyao credentials, or private account data.
- `watchlists/theme_watchlist.json` is a public, replaceable module configuration. `Theme Watch Daily` is now manual-only; it still uses only public data and GitHub Secrets, and its public `reports/theme_watch_*.json*` snapshots contain no account or recipient data.
- `.github/workflows/email-preview.yml` is now manual-only; it keeps the `intraday` / `postclose` selector for ad hoc previewing but no longer runs on a fixed schedule. It receives only SMTP secrets and never broker/account data.
- `watchlists/whole_market_watchlist.json` and `tools/whole_market_watch_report.py` implement the four-layer whole-market funnel: market gate -> sector breadth -> 3 deep research modules -> small stock set. The public module tags also include Mason-style research labels such as `顺大势逆小势 / 等待回踩 / 不追`, but never emit buy amounts, target prices, fixed positions, or orders. `.github/workflows/whole-market-watch-daily.yml` sends the main public QQ email after the A-share close and persists only public snapshots; it uses 15:40/15:50/16:00 Beijing backup cron attempts with same-day duplicate skipping because GitHub scheduled runs can occasionally be missed.
- Saved whole-market reports store return-window keys as strings after JSON serialization. `tools/whole_market_watch_report.py` must render both integer and string metric keys so manual `--resend-existing` emails do not lose 5日/20日/相对300 columns. The scheduled whole-market workflow gives the broad-market scan a longer 180-second budget to reduce 4700/5000-style partial coverage after close.
- The whole-market workflow has a manual `resend_saved_report` option for weekend/holiday review. It resends only the saved A-share trading-day report, does not refresh data or rewrite history, and refuses non-trading-day snapshots.
- `tools/portfolio_sleeve_backtest.py` and `watchlists/portfolio_sleeve_backtest.json` implement a public research-only layered portfolio experiment. It separates deep/swing/shallow holding rhythms and a benchmark-MA20 cash gate, then reports H1 2026, YTD, recent three-year, recent five-year, and blended portfolio outcomes. Blends are computed from daily net returns, not averaged cumulative returns. It is not a live allocation or execution engine.
- `docs/portfolio_methodology_and_reading.md` records the working distinction between portfolio construction/risk budgeting/trend signals and proven Alpha, plus a reading list on allocation, momentum, volatility management, multiple testing, and backtest overfitting.
- `tools/fair_universe_backtest.py` and `watchlists/fair_universe_backtest.json` implement a fixed audit pool with theme names, broad-market controls, and failed/delisted samples; it compares 510300, an unconstrained rule run, and a conservative hard-lock run, with coverage gaps and rolling OOS windows recorded in `reports/fair_universe_backtest_latest.json`. This is not a point-in-time all-market backtest.
- `.github/workflows/portfolio-sleeve-backtest-weekly.yml` refreshes the public layered backtest snapshot each Friday at 17:45 Beijing time without sending orders or trade instructions.
- Every A-share trading day requires a local `reports/daily_review_YYYY-MM-DD.md` with market-gate evidence, prior-day validation, risk-bucket review, event risks, next-day conditions, and a generation check. `tools/daily_review_guard.py` performs only a local file/section completeness check and writes `reports/daily_review_check_YYYY-MM-DD.json`; it never fetches market data or reads broker data. `install_daily_review_guard_task.ps1` registers the weekday 15:35 local guard.
- Daily observation-window convention: Beijing time 09:00–16:00. Low-frequency A-share reads remain limited to the configured 09:30–15:00 checkpoints; 15:30 is the close-review window, and 16:00 is the workflow cutoff rather than an exchange trading-close extension.
- `.github/workflows/action-audit.yml` is the scheduled intraday email path. It runs on Beijing A-share checkpoints and calls `tools/send_workbench_email_preview.py --intraday`; the script must pass its Beijing-time intraday guard before reading market data, then verifies current-day A-share quotes before sending. Manual emergency resend uses `force_send=true` / `--force`.
- GitHub Actions schedules are stored as UTC cron expressions, with comments documenting the intended Beijing time. Do not add `timezone: Asia/Shanghai` fields or write local Beijing hours directly in cron; the Python scripts still perform Asia/Shanghai trading-day/time guards. Current Beijing checkpoints: premarket brief 08:30 (`00:30 UTC`); intraday action card uses offset triggers at 09:37/10:07/10:37/11:07/11:37/13:07/13:37/14:07/14:37/14:57 to avoid :00/:30 scheduler peaks, while the script maps each run to the 09:30/10:00/10:30/11:00/11:30/13:00/13:30/14:00/14:30/14:55 checkpoints with at most 20 minutes of delay; market snapshots 09:10 and 15:35 (`01:10/07:35 UTC`); whole-market post-close retries 15:40/15:50/16:00 (`07:40/07:50/08:00 UTC`); weekly/monthly/quarterly/yearly reviews use Beijing 17:30 (`09:30 UTC`) with script-side guards for month-end and quarter-end. GitHub cron still does not support `L` month-end syntax, so month/quarter workflows run on candidate days and skip unless the Beijing date is actually the period end.
- `tools/review_aggregator.py` uses Asia/Shanghai for report dates and generated-time labels. It supports weekly, monthly, quarterly, and yearly outputs; daily trade reviews remain sourced from `reviews/daily/YYYY-MM-DD_trade_review.md`.

- Optional HITHINK_FINANCE_API_KEY enables Financial-API checks in connectors/hithink.py. Compare the same equities, never combine provider counts. Conflicting breadth vetoes new risk. Missing verification retains the original source and discloses its status. Post-close sector, sentiment, institutional list and annual earnings data are research inputs only.
- The rules own candidate selection. The optional AI brief receives public market aggregates only. Account checks and the final human decision remain local.

## Local Commands

- Shared decision checks: `tools/decision_state.py`, version `2026-12-23.1`. Local manual candidate review requires fresh data, market permission, evidence, account reconciliation, positive risk and capital budgets, and no active stop. Intraday and post-close keep named strategy profiles rather than pretending to use identical trend rules.
- `tools/signal_diagnostics.py` replaces overlapping close-to-close diagnostics with next-open entry, at least one trading-session delay to exit, independent non-overlapping horizons and daily marked equity. Still in-sample, not evidence of live Alpha. `clean_bars` must preserve OHLC for these diagnostics.
- Dashboard, budget and evidence cards share `local_decision_state`; missing gates, stale/future timestamps, mixed account times and unknown sellable shares do not grant review permission. Historical snapshots are not current execution authority.
- `tools/import_review_evidence.py` imports previously reconciled summaries into ignored `data/historical_review.local.json`, with coverage and SHA256 provenance. This is NOT a raw fill-ledger import. Missing journal rows must not be displayed as proof of zero historical trades.
- Default radar refresh now uses latest local positions, three market proxies and up to three evidence cards; missing optional `portfolio.local.json` no longer aborts refresh.
- Public notification event state is cached across Actions runs, with public audit artifacts retained 14 days. SMTP acceptance is not inbox delivery; cache loss can repeat a notification. No private holdings go into these artifacts.
- Scheduled `sync_github.ps1` checks `.git/codex-maintenance.lock` and runs `tools/check_tracked_imports.py` to reject tracked callers depending on untracked local modules; unrelated scratch files are not automatically staged. A background `git add -u` sync produced partial commit `26329d5` during the September 18 edits. Use the maintenance marker during edits; remove only after the complete authorized changeset is verified on the remote.
- `python tools/github_research_audit.py` reads configured upstream metadata/releases/READMEs into ignored `codex-work/exports/`. It never installs packages or executes upstream code. Learning decisions: `docs/github_learning_2026-09-18.md`.
- `./check_workbench_local.ps1` runs offline tests, compile checks, timezone/privacy checks, local health and preview generation, with no network, email or publication.

- `./run_a_stock_radar.ps1`
- `./run_investment_workbench.ps1`
- `./run_monitor_local.ps1`
- `python tools/local_dashboard.py`

## Validation

- Use `python -m py_compile monitor.py tools/a_stock_market_data.py tools/a_stock_radar_snapshot.py tools/local_dashboard.py`.
- Run `python tools/pre_publish_check.py --include-untracked` before committing.
