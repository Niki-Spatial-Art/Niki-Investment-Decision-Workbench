# Niki 投资决策工作台

[![CI](https://github.com/Niki-Spatial-Art/Niki-Investment-Decision-Workbench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Niki-Spatial-Art/Niki-Investment-Decision-Workbench/actions/workflows/ci.yml)
[![A-share Market Watch](https://github.com/Niki-Spatial-Art/Niki-Investment-Decision-Workbench/actions/workflows/monitor.yml/badge.svg?branch=main)](https://github.com/Niki-Spatial-Art/Niki-Investment-Decision-Workbench/actions/workflows/monitor.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/)

面向 A 股与 ETF 的本地投资研究工作台。盘中用动作卡跟踪市场变化，在本地核对持仓和风险预算，收盘后用全市场日报更新观察池。

**规则引擎给出建议和依据，风控可以暂停新增风险，交易由你确认并执行。** 可选的 AI 解读使用公开市场汇总数据。工作台不连接券商，不自动下单。

[本地启动](#本地启动) · [五项决策检查](#五项决策检查) · [数据来源](#数据来源) · [盘中与盘后任务](#盘中与盘后任务) · [回测与文档](#回测与文档)

![工作台展示规则建议、行情交叉核验、账户状态和五项决策检查](docs/images/dashboard.png)

*首次启动示例。账户快照和行情待核对时，首页会列出暂停新增风险的原因和下一步操作。*

## 本地启动

在 Windows PowerShell 中使用 Python 3.11 或更高版本运行以下命令。

```powershell
git clone https://github.com/Niki-Spatial-Art/Niki-Investment-Decision-Workbench.git
Set-Location Niki-Investment-Decision-Workbench
python -m venv .venv-a-stock
.\.venv-a-stock\Scripts\python.exe -m pip install -r requirements.txt -r requirements-a-stock.txt
.\run_investment_workbench.ps1
```

打开 [本地工作台](http://127.0.0.1:8501/)。已有行情环境时，可将 `A_STOCK_PYTHON` 设为对应的 Python 解释器路径，再运行启动脚本。

1. 参照[账户快照示例](data/broker_account_snapshots.example.json)在本地创建 `data/broker_account_snapshots.local.json`，填入同一时点的现金、市值、持仓和可卖份额。核对成交与余额后再将 `fills_verified` 设为 `true`。
2. 先复核已有持仓的风险。可用 `data/trade_journal.local.csv` 记录本人确认的成交，并与账户快照核对剩余份额。
3. 参照[候选证据卡示例](examples/research_evidence.example.json)填写研究依据、反证、触发条件和失效条件。收盘后结合日报更新观察池，记录[成交归因](docs/evidence_and_attribution_workflow.md)。

**账户隐私**　账户快照、成交台账和 `portfolio.local.json` 保留在本地。GitHub Actions 处理公开市场数据。请将个人文件与公开示例分开保存，参见[本地数据说明](data/README.md)。

## 五项决策检查

盘中动作卡负责市场初筛。本地工作台再按[决策规则](tools/decision_state.py)逐项检查，全部通过后，候选标的进入人工复核。任一项待核验时，工作台暂停新增风险，已有持仓仍可复核。

| 检查项 | 核对内容 |
| --- | --- |
| 行情数据 | 本地快照与所需报价均在 5 分钟内，价格有效，覆盖持仓和请求的标的。 |
| 市场许可 | 市场报告在 90 分钟内，允许新增风险，行情源之间没有方向冲突。 |
| 候选条件 | 至少一张候选证据卡通过数据和逻辑检查。 |
| 账户许可 | 账户快照在 30 分钟内，成交已核实，现金与市值合计符合总资产，可卖份额有效。 |
| 风险预算 | 可用试错资金与允许亏损额度均大于零，日内风控和停手检查通过。 |

例如，盘中动作卡出现候选标的，但账户快照已超过 30 分钟，首页会提示先核对账户。更新快照后，再逐只核对候选标的的触发条件与风险预算。

## 数据来源

| 用途 | 数据源与处理方式 |
| --- | --- |
| 个股与 ETF 行情 | 腾讯提供实时报价。日线依次尝试通达信 `mootdx`、腾讯前复权 K 线、AKShare。 |
| 全市场扫描 | 默认先用东方财富，覆盖不足时再用新浪补充，按股票代码去重后统计涨跌家数和行业表现。 |
| 同花顺交叉核验（可选） | 对同一组股票分别判断上涨家数是否多于下跌家数。判断冲突时暂停新增风险。核验中断时保留原扫描结果并显示状态。 |
| 同花顺盘后研究（可选） | 补充板块相对强度、涨停与开板统计、龙虎榜机构数据和主题代表股年报归母净利润。 |

启用[同花顺 Financial-API](connectors/hithink.py) 时，在本地设置环境变量 `HITHINK_FINANCE_API_KEY`。云端运行时，在仓库 **Settings → Secrets and variables → Actions** 中添加同名 Secret，供盘中动作卡、手动邮件和全市场日报使用。密钥请保存在环境变量或 Secrets 中。

星耀用于可选的本地研究，iFind 默认关闭，期权用于研究与仿真。这三项均独立于默认行情刷新和云端任务。

## 事件跟踪

[全市场日报](docs/whole_market_watch.md#事件跟踪)按观察期限跟踪重大消息，把报道来源、待核实新闻、个股相对表现、资金变化和公告证据放在一起。首个案例为[银企直联与企业支付安全](watchlists/whole_market_watchlist.json)，覆盖金蝶国际、用友网络、拉卡拉、银行 ETF 和四家网络安全公司。

在仓库根目录运行 `python -m tools.event_watch` 可随时查看当前事件。事件用于研究，调仓仍按五项决策检查执行。

## 盘中与盘后任务

以下是 GitHub Actions 的北京时间计划。定时任务可能延迟，实际执行情况见[运行记录](https://github.com/Niki-Spatial-Art/Niki-Investment-Decision-Workbench/actions)。

| 任务 | 时间 | 用途 |
| --- | --- | --- |
| [盘前简报](.github/workflows/premarket-brief.yml) | 工作日 08:30 | 汇总开盘前的观察重点。 |
| [行情快照](.github/workflows/monitor.yml) | 工作日 09:10、15:35 | 保存公开行情快照，供后续核对。 |
| [盘中动作卡](.github/workflows/action-audit.yml) | 09:30 至 14:55 共 10 个检查点 | 核验当日行情，跟踪市场条件和候选变化，按规则发送提醒。 |
| [全市场日报](.github/workflows/whole-market-watch-daily.yml) | 工作日 15:40，15:50 和 16:00 补跑 | 从市场涨跌、行业强弱和成交情况筛出重点研究方向，生成[公开快照](reports/whole_market_watch_latest.json)。 |
| [主题日报](.github/workflows/theme-watch-daily.yml) | 工作日 16:00，也支持手动运行 | 跟踪[自定义主题](watchlists/theme_watchlist.json)，非交易日跳过发送。 |
| [手动邮件](.github/workflows/email-preview.yml) | 手动触发 | 选择盘中或盘后模式，向已配置的收件人发送邮件。 |

## 回测与文档

- [分层组合回测](tools/portfolio_sleeve_backtest.py)按逐日收益组合不同持有周期的策略，比较收益和回撤。[每周五 17:45](.github/workflows/portfolio-sleeve-backtest-weekly.yml)计划刷新[公开结果](reports/portfolio_sleeve_backtest_latest.json)。
- [固定股票池回测](tools/fair_universe_backtest.py)将主题股、控制样本和失败或退市样本与 510300 对照，报告[滚动样本外结果](reports/fair_universe_backtest_latest.json)。结论限于该固定样本，供历史研究使用。
- **使用指南**　[工作台说明](docs/investment_workbench.md) · [全市场日报](docs/whole_market_watch.md) · [主题观察](docs/theme_watch_modules.md) · [回测说明](backtests/README.md) · [组合研究方法](docs/portfolio_methodology_and_reading.md)
- **本地维护**　[运行约定](CODEX_PROJECT_MEMORY.md) · [行情依赖](requirements-a-stock.txt) · [工作台优化记录](docs/workbench_optimization_2026-09-18.md) · [开源项目调研](docs/github_learning_2026-09-18.md)
- **离线检查**　在 PowerShell 中运行 [`.\check_workbench_local.ps1`](check_workbench_local.ps1)，执行测试并生成本地健康报告和页面预览。
