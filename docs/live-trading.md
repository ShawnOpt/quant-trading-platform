# 纸面交易与实盘

## 现状

| 能力 | 状态 |
|---|---|
| 回测 | ✅ 已实现并测试 |
| 纸面交易（每日推进 + 状态落盘 + 明日信号 JSON） | ✅ 已实现并测试 |
| 真实券商下单 | ⛔ 未实现，仅提供 `BrokerBase` 接口 |
| 分钟级盘中监控（止损/弱启动盘中触发） | ⛔ 未实现，日线近似见 [strategy.md](strategy.md) |

## 每日流程（纸面交易）

```
15:30  更新行情 CSV（qtp download 或你自己的脚本）
16:30  python -m qtp.cli signal            # 推进到最新交易日，写 signals/<date>.json
次日   09:30 对照 buy_list_next_open 手动/自动下单
```

`signals/<date>.json` 字段：`buy_list_next_open`（明日开盘买入名单）、`trade_ok`（择时是否放行）、`top_scores`（前 10 名打分明细）、`positions`、`trade_state`（各持仓的离场状态机）。

## 接入实盘

1. 实现 `qtp.broker.BrokerBase`（`buy / sell / new_day / mark`，以及 `cash`、`positions`），把 `SimBroker` 换成你的适配器（QMT / easytrader / 券商柜台 API 等）。
2. 给 `Context` 提供实盘版行情（当前 `Context` 读 `MarketData`，实盘需用实时报价替换 `open_price / price / history`）。
3. 把 `on_open` 挂在 09:30 后，`on_close` 挂在 14:55 后，`after_close` 挂在收盘后。

**上线前必做**：真实数据回测 → 纸面交易至少跑数周对账 → 小资金试运行。实盘下单涉及真金白银，请自行承担风险并遵守券商与监管对程序化交易的规定。
