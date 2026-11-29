# =========================================================
# 【Z哥·少妇战法】全自动量化交易系统 (满分70分体系 + 九大红线 + 实时砖型图修复版)
# =========================================================
import jqdata
import pandas as pd
import numpy as np

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_order_cost(OrderCost(close_tax=0.001, open_commission=0.0003, close_commission=0.0003, min_commission=5), type='stock')
    
    g.buy_list = []            
    g.pending_buy_list = []    
    g.trade_state = {}         
    
    # 【新增】必须在这里初始化大盘状态为开启
    g.is_market_active = True  
    
    # 【新增】必须在这里挂载定时器，否则14:55择时函数永远不会执行！
    run_daily(market_timing_check, time='14:55', reference_security='000300.XSHG')
    
    run_daily(market_open_execution, time='09:30', reference_security='000300.XSHG')     
    run_daily(morning_t1_sell, time='09:31', reference_security='000300.XSHG')            
    run_daily(morning_stop_loss_check, time='09:33', reference_security='000300.XSHG')   
    run_daily(morning_re_buy, time='09:35', reference_security='000300.XSHG')            
    run_daily(afternoon_brick_check, time='14:57', reference_security='000300.XSHG')     
    run_daily(daily_stock_selection, time='16:00', reference_security='000300.XSHG')
    
    # =========================================================
# 【一、大盘择时：全市场活跃度风控开关 (替代指南针活跃市值)】
# =========================================================
def get_market_active_rate(context, days_back=0):
    """
    平替指标：基于中证全指（000985.XSHG）的量价动量
    代表全市场的整体温度与资金活跃度。
    days_back=0 表示今天，days_back=1 表示昨天
    """
    # 使用 get_price 获取包含当天 14:55 实时状态的日线数据
    df = get_price('000985.XSHG', end_date=context.current_dt, frequency='1d', fields=['close', 'pre_close', 'money'], count=days_back + 3)
    
    if df is None or df.empty or len(df) < days_back + 1:
        return 0.0
        
    # 定位到目标日的数据
    target_idx = -(1 + days_back)
    target_close = df['close'].iloc[target_idx]
    target_pre_close = df['pre_close'].iloc[target_idx]
    
    # 【核心逻辑】：计算全市场涨跌幅
    # 如果你想纯粹一点，这里直接用涨跌幅就能完美平替 -2.3% 和 4% 的阈值
    price_rate = (target_close - target_pre_close) / target_pre_close
    
    return price_rate

def market_timing_check(context):
    """
    择时逻辑（14:55执行）：
    1. 当全市场活跃度 <= -2.3%，清仓，关闭系统（防范千股跌停/系统性杀跌）。
    2. 当系统关闭时，若某日全市场活跃度 >= 4% 或 连续两日相加 >= 4%，重启系统。
    """
    rate_today = get_market_active_rate(context, days_back=0)
    rate_yesterday = get_market_active_rate(context, days_back=1)
    
    # 触发熔断清仓
    if rate_today <= -0.023:
        if getattr(g, 'is_market_active', True):
            log.warning(f"🚨【系统警报】全市场冰点！大盘动量跌破阈值 ({round(rate_today*100, 2)}%)，触发一键清仓！")
        
        # 强制清空所有持仓
        for stock in list(context.portfolio.positions.keys()):
            order_target(stock, 0)
        
        # 重置所有交易状态和买入列表
        g.trade_state.clear()
        g.buy_list = []
        g.pending_buy_list = []
        g.is_market_active = False # 彻底拉闸
        
    # 触发重启选股
    elif not getattr(g, 'is_market_active', True):
        if rate_today >= 0.04 or (rate_today + rate_yesterday) >= 0.04:
            log.info(f"🟢【大盘回暖】全市场动量强势达标 (今日:{round(rate_today*100, 2)}%, 昨:{round(rate_yesterday*100, 2)}%)，系统重新启动！")
            g.is_market_active = True
        else:
            log.info(f"❄️【大盘冰点期】当前大盘动量: {round(rate_today*100, 2)}%，未达重启标准，空仓看戏...")

# =========================================================
# 【底层指标与形态计算】
# =========================================================
def tdx_sma(S, N, M):
    """复刻通达信 SMA 算法"""
    S = S.fillna(0)
    res = []
    prev = S.iloc[0]
    for val in S:
        curr = (M * val + (N - M) * prev) / N
        res.append(curr)
        prev = curr
    return pd.Series(res, index=S.index)

def tdx_ema(S, N):
    return S.ewm(span=N, adjust=False).mean()

def calculate_brick_data(df):
    """计算砖型图核心红绿状态"""
    H, L, C = df['high'], df['low'], df['close']
    H_4 = H.rolling(4).max().bfill()
    L_4 = L.rolling(4).min().bfill()
    
    denom = H_4 - L_4
    denom = denom.replace(0, 0.001)
    
    VAR1A = (H_4 - C) / denom * 100 - 90
    VAR2A = tdx_sma(VAR1A, 4, 1) + 100
    VAR3A = (C - L_4) / denom * 100
    VAR4A = tdx_sma(VAR3A, 6, 1)
    VAR5A = tdx_sma(VAR4A, 6, 1) + 100
    VAR6A = VAR5A - VAR2A
    
    brick = np.where(VAR6A > 4, VAR6A - 4, 0)
    brick_s = pd.Series(brick, index=df.index)
    
    today_brick = brick_s.iloc[-1]
    yest_brick = brick_s.iloc[-2]
    day_before_yest = brick_s.iloc[-3]
    
    is_red = today_brick > yest_brick
    today_red_len = today_brick - yest_brick if is_red else 0
    yest_green_len = day_before_yest - yest_brick if day_before_yest > yest_brick else 0
    
    return today_brick, today_red_len, yest_green_len, is_red
    

# =========================================================
# 【核心防守：九大红线一票否决】
# =========================================================
def pass_red_lines(df):
    C, O, H, L, V = df['close'], df['open'], df['high'], df['low'], df['volume']
    today_C = C.iloc[-1]
    
    if today_C < C.rolling(60).mean().iloc[-1]: return False
    if (H.iloc[-20:].max() - today_C) / H.iloc[-20:].max() > 0.25: return False
    vol_ma10 = V.rolling(10).mean()
    for i in range(-5, 0):
        if V.iloc[i] > vol_ma10.iloc[i] * 2.5 and (C.iloc[i] - C.iloc[i-1])/C.iloc[i-1] < -0.04: return False
    high_120, low_120 = H.max(), L.min()
    if today_C > high_120 * 0.90 and (high_120 - low_120) / low_120 > 1.0: return False
    if (H.iloc[-10:].max() - L.iloc[-10:].min()) / C.iloc[-11] < 0.05: return False
    body = abs(C.iloc[-1] - O.iloc[-1])
    upper_shadow = H.iloc[-1] - max(C.iloc[-1], O.iloc[-1])
    if body > 0 and (upper_shadow / body > 3.0) and today_C > C.rolling(20).mean().iloc[-1]: return False
    
    return True

# =========================================================
# 【卖出防线与资金调度】
# =========================================================
def morning_t1_sell(context):
    for stock in list(context.portfolio.positions.keys()):
        if stock not in g.trade_state: continue
        state = g.trade_state[stock]
        if context.current_dt.date() > state['buy_date'] and not state['t1_sold']:
            hist = attribute_history(stock, 1, '1d', ['close', 'pre_close'])
            buy_day_pct = (hist['close'][0] - hist['pre_close'][0]) / hist['pre_close'][0]
            amount = context.portfolio.positions[stock].closeable_amount
            sell_amount = 0
            if buy_day_pct > 0.07:
                sell_amount = int(amount * 0.5 / 100) * 100
            elif buy_day_pct > 0.05:
                sell_amount = int(amount * 0.3333 / 100) * 100
            if sell_amount > 0: order(stock, -sell_amount)
            state['t1_sold'] = True

def morning_stop_loss_check(context):
    for stock in list(context.portfolio.positions.keys()):
        if stock not in g.trade_state: continue
        state = g.trade_state[stock]
        hist_1d = attribute_history(stock, 1, '1d', ['high', 'low', 'close', 'pre_close'])
        y_H, y_L, y_C, y_pre_C = hist_1d['high'][0], hist_1d['low'][0], hist_1d['close'][0], hist_1d['pre_close'][0]
        hist_1m = attribute_history(stock, 3, '1m', ['high', 'close'])
        if hist_1m.empty: continue
        high_3m, current_p = hist_1m['high'].max(), hist_1m['close'][-1]
        current_pct = (current_p - y_C) / y_C
        
        if state.get('wait_0933_check', False):
            if current_pct < 0.005:
                order_target(stock, 0)
                del g.trade_state[stock]
            else:
                state['wait_0933_check'] = False
                state['restarted'] = True
                state['red_count'] = 1
            continue

        if context.current_dt.date() > state['buy_date']:
            cost = context.portfolio.positions[stock].avg_cost
            if (y_C < cost) or (((y_H - y_L) / y_pre_C) < 0.015):
                high_pct = (high_3m - y_C) / y_C
                if current_pct < 0.005 or (high_pct >= 0.005 and current_p < high_3m * 0.995):
                    order_target(stock, 0)

def handle_data(context, data):
    for stock in list(context.portfolio.positions.keys()):
        if stock not in g.trade_state: continue
        state = g.trade_state[stock]
        if context.current_dt.date() == state['buy_date']: continue
        if 'is_weak_start' not in state:
            hist = attribute_history(stock, 1, '1d', ['close', 'pre_close'])
            state['is_weak_start'] = ((hist['close'][0] - hist['pre_close'][0]) / hist['pre_close'][0] < 0.05)
        if state['is_weak_start'] and context.portfolio.positions[stock].closeable_amount > 0:
            # 【修复点 1】：使用 get_price 实时获取含当天的最新数据
            df = get_price(stock, end_date=context.current_dt, frequency='1d', fields=['high', 'low', 'close'], count=100)
            if df is not None and not df.empty:
                _, _, _, is_red = calculate_brick_data(df)
                if not is_red:
                    order_target(stock, 0)
                    del g.trade_state[stock]

def afternoon_brick_check(context):
    for stock in list(context.portfolio.positions.keys()):
        if stock not in g.trade_state: continue
        state = g.trade_state[stock]
        if context.current_dt.date() == state['buy_date']: continue
        # 【修复点 2】：使用 get_price 确保 14:57 算的是今天的日线
        df = get_price(stock, end_date=context.current_dt, frequency='1d', fields=['high', 'low', 'close'], count=100)
        if df is None or df.empty: continue
        
        _, _, _, is_red = calculate_brick_data(df)
        amount = context.portfolio.positions[stock].closeable_amount
        if amount == 0: continue
        if is_red:
            state['red_count'] += 1
            if state['red_count'] == 4 and not state['half_sold']:
                order(stock, -int(amount * 0.5 / 100) * 100)
                state['half_sold'] = True
        else:
            if state['restarted'] or state['half_sold'] or state['red_count'] >= 4:
                order_target(stock, 0)
                del g.trade_state[stock]
            else:
                order(stock, -int(amount * 0.5 / 100) * 100)
                state['half_sold'] = True
                state['wait_0933_check'] = True

def market_open_execution(context):
    g.pending_buy_list = []
    if not hasattr(g, 'buy_list') or not g.buy_list: return
    bought_count = 0
    current_data = get_current_data() 
    for stock in g.buy_list:
        if bought_count >= 2: break
        if current_data[stock].paused: continue
        y_C = attribute_history(stock, 1, '1d', ['close'])['close'][0]
        open_gap = (current_data[stock].day_open - y_C) / y_C
        if open_gap >= 0.03 or open_gap <= -0.03: continue
        safe_cash = context.portfolio.available_cash * 0.99
        if safe_cash < 20000:
            g.pending_buy_list.append(stock)
            bought_count += 1
            continue
        theo_cash = safe_cash / (2 - bought_count)
        cash_for_this = min(safe_cash, 50000) if theo_cash < 20000 else min(theo_cash, 50000)
        curr_p = current_data[stock].last_price
        if cash_for_this > curr_p * 100:
            shares = int((cash_for_this / curr_p) / 100) * 100
            order(stock, shares)
            g.trade_state[stock] = {'buy_date': context.current_dt.date(), 't1_sold': False, 'red_count': 1, 'half_sold': False, 'wait_0933_check': False, 'restarted': False}
        bought_count += 1

def morning_re_buy(context):
    if not g.pending_buy_list: return
    current_data = get_current_data()
    bought_count = 0
    for stock in g.pending_buy_list:
        safe_cash = context.portfolio.available_cash * 0.99
        if safe_cash < 20000: break
        y_C = attribute_history(stock, 1, '1d', ['close'])['close'][0]
        curr_p = current_data[stock].last_price
        if (current_data[stock].day_open - y_C) / y_C >= 0.03 or (curr_p - y_C) / y_C >= 0.04:
            bought_count += 1; continue
        theo_cash = safe_cash / (len(g.pending_buy_list) - bought_count)
        cash_for_this = min(safe_cash, 50000) if theo_cash < 20000 else min(theo_cash, 50000)
        if cash_for_this > curr_p * 100:
            shares = int((cash_for_this / curr_p) / 100) * 100
            order(stock, shares)
            g.trade_state[stock] = {'buy_date': context.current_dt.date(), 't1_sold': False, 'red_count': 1, 'half_sold': False, 'wait_0933_check': False, 'restarted': False}
        bought_count += 1
    g.pending_buy_list = []

# =========================================================
# 【选股司令部：红线过滤 + 70分打分系统】
# =========================================================
def daily_stock_selection(context):
    # 【新增拦截器】如果大盘处于冰点，直接结束选股，空仓休息！
    if getattr(g, 'is_market_active', True) == False:
        log.info("🚫 触发系统级风控：大盘处于冰点期，今日暂停所有选股动作，空仓避险！")
        g.buy_list = []
        return

    log.info("=== 16:00 盘后决战：启动全市场扫描与动态打分 ===")
    all_stocks = get_index_stocks('000985.XSHG') 
    current_data = get_current_data()
    target_list = []
    
    for stock in all_stocks:
        if current_data[stock].paused or current_data[stock].is_st: continue
        
        # 【修复点 3】：使用 get_price 包含今天的数据，对齐通达信的盘面信号
        df = get_price(stock, end_date=context.current_dt, frequency='1d', fields=['open', 'close', 'high', 'low', 'volume'], count=120)
        if df is None or len(df) < 60: continue
            
        # 1. 执行九大红线一票否决
        if not pass_red_lines(df): continue 
            
        # 2. 核心买点：砖型图必须由绿翻红
        _, t_red, y_green, is_red_now = calculate_brick_data(df)
        if not (is_red_now and y_green > 0 and t_red >= y_green * 0.66):
            continue 
            
        C, H, L, O, V = df['close'], df['high'], df['low'], df['open'], df['volume']
        
        # 3. 换手率过滤
        q_cap = query(valuation.code, valuation.circulating_cap).filter(valuation.code == stock)
        cap_df = get_fundamentals(q_cap, date=context.current_dt.strftime('%Y-%m-%d'))
        if cap_df.empty: continue
        circulating_shares = cap_df['circulating_cap'].iloc[0] * 10000
        turnover_rate_10d = V.iloc[-10:].sum() / circulating_shares
        
        if turnover_rate_10d > 0.70: continue
            
        # =================打分项计算区=================
        L_9, H_9 = L.rolling(9).min(), H.rolling(9).max()
        rsv = np.where(H_9 == L_9, 0, (C - L_9) / (H_9 - L_9) * 100)
        K_val = tdx_sma(pd.Series(rsv, index=df.index), 3, 1)
        D_val = tdx_sma(K_val, 3, 1)
        J_val = 3 * K_val - 2 * D_val
        bonus_score = 5 if (J_val.iloc[-1] < 20 or (J_val.iloc[-2] < 20 and V.iloc[-1] > V.iloc[-2] and (C.iloc[-1]-C.iloc[-2])/C.iloc[-2] >= 0.03)) else 0
            
        C_max_3, L_min_3 = C.rolling(3).max(), L.rolling(3).min()
        C_max_21, L_min_21 = C.rolling(21).max(), L.rolling(21).min()
        short_line = np.where(C_max_3 == L_min_3, 0, 100*(C-L_min_3)/(C_max_3-L_min_3))[-1]
        long_line = np.where(C_max_21 == L_min_21, 0, 100*(C-L_min_21)/(C_max_21-L_min_21))[-1]
        bonus_score_2 = 5 if (short_line < 30 and long_line > 80) else 0

        m30, m60 = C.rolling(30).mean().iloc[-1], C.rolling(60).mean().iloc[-1]
        m120 = C.rolling(120).mean().iloc[-1]
        weekly_score = 0
        if m30 > m60: weekly_score += 4
        if m30 > m120: weekly_score += 6 

        dif = tdx_ema(C, 12) - tdx_ema(C, 26)
        dea = tdx_ema(dif, 9)
        macd_score = 0
        if dif.iloc[-1] > 0:
            if (dif.iloc[-1] > dea.iloc[-1]) and (dif.iloc[-2] <= dea.iloc[-2]): macd_score += 10
            elif dif.iloc[-1] > dif.iloc[-2]: macd_score += 5

        # =========================================================
        # 【修复升级版】打分项 8：红砖剪刀差性价比因子
        # =========================================================
        today_pct = (C.iloc[-1] - C.iloc[-2]) / C.iloc[-2]
        brick_ratio = t_red / y_green if y_green > 0 else 0
        adjusted_pct = max(today_pct, 0) + 0.01 
        divergence_factor = (brick_ratio ** 2) / adjusted_pct
        
        target_list.append({
            'stock': stock, 'turnover_rate_10d': turnover_rate_10d, 
            'bonus_score': bonus_score, 'bonus_score_2': bonus_score_2, 
            'weekly_score': weekly_score, 'macd_score': macd_score, 
            'divergence_factor': divergence_factor
        })

    # =================全局横向评比排名=================
    if len(target_list) > 0:
        df_survivors = pd.DataFrame(target_list)
        q = query(valuation.code, valuation.pe_ratio, valuation.pb_ratio).filter(valuation.code.in_(df_survivors['stock'].tolist()))
        fund_df = get_fundamentals(q, date=context.current_dt.strftime('%Y-%m-%d'))
        df_survivors = pd.merge(df_survivors, fund_df, left_on='stock', right_on='code', how='left')
        
        df_survivors.loc[df_survivors['pe_ratio'] <= 0, 'pe_ratio'] = 99999
        df_survivors.loc[df_survivors['pb_ratio'] <= 0, 'pb_ratio'] = 99999
        
        step = 10.0 / len(df_survivors)
        
        df_survivors['turnover_score'] = 10.0 - (df_survivors['turnover_rate_10d'].rank(method='min', ascending=True) - 1) * step
        df_survivors['pe_score'] = 10.0 - (df_survivors['pe_ratio'].rank(method='min', ascending=True) - 1) * step
        df_survivors['pb_score'] = 10.0 - (df_survivors['pb_ratio'].rank(method='min', ascending=True) - 1) * step
        df_survivors['brick_score'] = 10.0 - (df_survivors['divergence_factor'].rank(method='min', ascending=False) - 1) * step
        
        df_survivors['total_score'] = (
            df_survivors['turnover_score'] + df_survivors['pe_score'] + df_survivors['pb_score'] + 
            df_survivors['bonus_score'] + df_survivors['bonus_score_2'] + df_survivors['weekly_score'] + 
            df_survivors['macd_score'] + df_survivors['brick_score']
        )
        
        df_survivors = df_survivors.sort_values(by='total_score', ascending=False)
        g.buy_list = df_survivors['stock'].head(2).tolist()
        log.info(f"选股打分完毕！脱颖而出 {len(df_survivors)} 只，明日锁定：{g.buy_list}")
    else:
        g.buy_list = []
        log.info("防守极其森严，今日无股票符合安全区要求。")