# 数据

## CSV 目录约定

```
data/csv/
├── info.csv              symbol,name,industry,is_st,circulating_shares,pe,pb
├── stocks/600000.XSHG.csv   date,open,high,low,close,volume      # 可选列 pre_close
└── index/000985.XSHG.csv    date,open,high,low,close,volume
```

- 代码后缀沿用聚宽风格：沪 `.XSHG`、深 `.XSHE`
- `volume` 单位为**股**；`circulating_shares` 单位为**股**
- 至少需要 `000985.XSHG`（择时/选股范围）和 `000300.XSHG`（基准）两个指数；可在配置里改
- 停牌日不要补行（缺行即停牌）
- 想看一份样例：`python -m qtp.cli export-demo --out data/demo_csv`

## 下载（实验性）

`pip install -e ".[data]"` 后 `python -m qtp.cli download`，基于 akshare 的前复权日线。

- 未经联网实测，接口/列名变动时请调整 `qtp/data/akshare_fetch.py` 中的 `_fetch_*`
- 行业来自东方财富行业板块，**不是申万一级**；若板块择时的防御行业名单（银行/煤炭/采掘/钢铁）要对应你的行业口径，请改 `timing.sector_breadth.defensive`。行业获取失败时会留空，板块择时自动失效
- 前复权价格会让涨跌停价（按 `pre_close × (1±幅度)` 计算）出现偏差，严肃回测建议使用不复权价 + 复权因子，或提供 `pre_close` 列

## 已知局限

1. **基本面为静态快照**：`pe/pb/circulating_shares` 不随时间变化。打分里换手/PE/PB 三项排名分在回测中有前视偏差。要做严肃回测，需按日期提供基本面（可扩展 `MarketData.info` 为带日期索引的面板）。
2. **幸存者偏差**：只包含当前仍在交易的股票，已退市股票缺失。
3. **指数成分固定**：未做历史成分调整。
4. 涨跌停幅度按代码前缀/ST 静态判断，未处理新股上市前 5 日不设涨跌停、注册制板块的特殊规则。
