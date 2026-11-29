# qtp — A股量化自动交易平台

[![CI](https://github.com/<your-name>/<your-repo>/actions/workflows/ci.yml/badge.svg)](https://github.com/<your-name>/<your-repo>/actions)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

把聚宽上的两份策略脚本整理成一个**可本地运行、可测试、可扩展**的完整项目：

**择时（大盘熔断 + 板块广度/热度） → 选股（红线 + 砖型图买点 + 70 分打分） → 风控与离场 → A股规则回测 → 纸面交易/明日信号**

> ⚠️ 本项目仅供学习研究，不构成投资建议。内置的 `synthetic` 数据是随机生成的，**回测数字没有任何业绩参考意义**，它只用来证明流程能跑通。用真实数据验证前，请不要据此交易。

## 架构

```mermaid
flowchart LR
    D[数据层<br/>synthetic / CSV / akshare] --> M[MarketData<br/>无未来函数切片]
    M --> C[Context<br/>行情访问 + A股撮合规则]
    subgraph Strategy[策略 BrickStrategy]
        T[择时<br/>大盘熔断 · 板块广度] --> S[选股<br/>红线 → 砖型图 → 70分打分<br/>+ 板块热度过滤]
        S --> X[离场<br/>T+1减仓 · 止损 · 砖型图红绿]
    end
    C <--> Strategy
    C --> B[Broker<br/>SimBroker / 实盘适配器]
    B --> E[回测引擎 Engine] --> R[报告<br/>指标 · 净值图 · 成交明细]
    B --> P[PaperTrader<br/>状态落盘 + 明日信号 JSON]
```

一个交易日被拆成三个阶段，用日线近似原策略的分钟级定时任务：

| 阶段 | 对应原版 | 成交价 | 做什么 |
|---|---|---|---|
| `on_open` | 09:30–09:35 | 开盘价 | T+1 减仓 → 止损 → 买入昨夜名单 |
| `on_close` | 14:55–14:57 | 收盘价 | 大盘熔断择时 → 弱启动离场 → 砖型图红绿离场 |
| `after_close` | 16:00 | 不可下单 | 全市场选股打分，产生明日名单 |

## 快速开始

```bash
git clone https://github.com/<your-name>/<your-repo>.git && cd <your-repo>
pip install -e ".[dev]"

pytest -q                                    # 30 个测试
python -m qtp.cli backtest --config config/default.yaml   # 合成数据回测（约 25 秒）
# 结果：output/ 下的 report.md、equity.png、trades.csv、summary.json
```

### 用真实数据

```bash
pip install -e ".[data]"
python -m qtp.cli download --out data/csv --start 20220101 --limit 300   # 先小规模试跑
# 把 config/default.yaml 里 data.provider 改成 csv，然后
python -m qtp.cli backtest --config config/default.yaml
```

数据格式与局限见 [docs/data.md](docs/data.md)（`download` 未经联网实测，可能需要按 akshare 当前接口微调）。

### 纸面交易 / 每日信号

```bash
# 每个交易日收盘后：更新数据 → 推进一天 → 输出明日买入名单
python -m qtp.cli signal --config config/default.yaml
```

状态保存在 `state/paper_state.json`，信号保存在 `signals/YYYY-MM-DD.json`。对接真实券商见 [docs/live-trading.md](docs/live-trading.md)。

## 项目结构

```
qtp/
├── config.py            YAML → dataclass（未知字段直接报错）
├── data/                MarketData、合成数据、CSV、akshare 下载
├── indicators/tdx.py    SMA/EMA/砖型图/KDJ/MACD（通达信口径）
├── risk/red_lines.py    选股红线（可插拔规则表）
├── timing/              大盘涨跌幅熔断、板块广度择时、板块热度过滤
├── strategy/            Strategy 接口、70分打分、BrickStrategy
├── broker/              BrokerBase 接口、SimBroker（T+1/整手/佣金/印花税）
├── backtest/            Context、Engine、指标、报告
├── live/paper.py        纸面交易
└── cli.py               backtest | signal | download | export-demo
strategies/joinquant/    两份聚宽原始脚本（原样保留，可在聚宽直接运行）
config/default.yaml      全部参数
docs/                    架构、策略、数据、实盘说明
tests/                   单元测试 + 端到端
```

## 配置示例

打开板块择时（来自 `板块择时.py`），默认关闭：

```yaml
timing:
  sector_breadth:
    enabled: true
    action: block          # 或 liquidate
  sector_heat:
    enabled: true
    top_n: 3
    bottom_n: 3
```

## 扩展

- **新增择时**：继承 `qtp.timing.Timing`，实现 `evaluate(ctx)`，在 `build_timing` 里注册。
- **新增红线**：往 `qtp.risk.RED_LINES` 追加 `(名称, 函数)`。
- **新增策略**：继承 `qtp.strategy.Strategy`，实现 `on_open / on_close / after_close`，在 `build_strategy` 里注册。
- **接实盘**：实现 `qtp.broker.BrokerBase`。

## 文档

- [docs/architecture.md](docs/architecture.md) 设计与数据流
- [docs/strategy.md](docs/strategy.md) 策略规则、70 分体系、**与聚宽原版的差异**
- [docs/data.md](docs/data.md) 数据格式与局限
- [docs/live-trading.md](docs/live-trading.md) 纸面交易与实盘对接

## 来源与致谢

`strategies/joinquant/` 中的脚本克隆自聚宽社区（[板块热度评分股票筛选策略](https://www.joinquant.com/post/53457) by koeigmx，[多策略7.1](https://www.joinquant.com/post/52465) by O_iX）与你自己的 `TEST1.py`。公开发布前请确认这些原作的授权/转载许可，必要时移除 `strategies/joinquant/` 目录。

## License

MIT
