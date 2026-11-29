# 架构

## 分层

| 层 | 模块 | 职责 |
|---|---|---|
| 数据 | `qtp.data` | 把任意来源统一成 `MarketData`；负责涨跌停价、前收、停牌（缺行即停牌） |
| 指标/风控 | `qtp.indicators` `qtp.risk` | 纯函数，输入 DataFrame，输出数值/布尔，无副作用 |
| 择时 | `qtp.timing` | 每天 `close` 阶段给出 `TimingDecision(trade_ok, liquidate)`；多个模块取并集 |
| 策略 | `qtp.strategy` | 三个钩子 `on_open / on_close / after_close`；状态可序列化 |
| 执行 | `qtp.backtest.Context` | 策略唯一的交易入口：价格口径、涨跌停/停牌拒单、T+1、滑点 |
| 账户 | `qtp.broker` | 现金/持仓/费用；`BrokerBase` 是实盘适配边界 |
| 驱动 | `Engine` / `PaperTrader` | 按交易日循环调用 `Engine.step(date)`，回测与纸面交易共用同一条代码路径 |

## 无未来函数

`Context.history()` 在 `open` 阶段只返回截至**昨日**的数据，在 `close`/`after_close` 阶段包含当日。
`tests/test_engine.py::test_no_lookahead_in_open_phase` 覆盖了这一点。
`after_close` 阶段调用 `buy_value/sell` 会直接抛异常。

## 成交规则（`Context._quote` + `SimBroker`）

- 成交价：`open` 阶段取开盘价，`close` 阶段取收盘价，再叠加比例滑点（默认 0.1%/边）
- 停牌（当日无行情）：不成交
- 价格 ≥ 涨停价：买不进；价格 ≤ 跌停价：卖不出（涨跌停幅度：ST 5%、创业板/科创板 20%、其余 10%）
- T+1：当日买入的股数不进入 `closeable`
- 买入按 100 股整手；现金不足时按可负担的整手缩量；卖出非清仓时按整手
- 佣金 0.03%（最低 5 元），卖出印花税 0.1%

## 纸面交易 = 回测的增量版

`PaperTrader.run()` 读取 `state/paper_state.json`（券商 + 策略状态 + 最后处理日），对之后每个新交易日调用 `Engine.step`，再把状态写回。
`tests/test_strategy_e2e.py::test_paper_trader_incremental_equals_batch` 保证"每天跑一次"与"一次性跑完"结果完全一致。

## 数据流（一天）

```
broker.new_day()                     # T+1 解锁
strategy.on_open(ctx)                # 开盘价成交
strategy.on_close(ctx)               # 收盘价成交
broker.mark(收盘价)                  # 估值
strategy.after_close(ctx)            # 选股 → buy_list，明日 on_open 消费
记录净值
```
