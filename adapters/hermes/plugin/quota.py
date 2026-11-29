"""使用率の観測値から残量の推移と委任先を求める。時計・ファイル・Hermes に依存しない。"""
from datetime import datetime

WINDOWS = {"claude": ("Current session", "Current week", "Fable week"), "openai": ("Session", "Weekly")}
FABLE_WINDOW = "Fable week"  # Fable 専用の週枠（Max では週の上限の一部）。Claude 全体の判定には含めない
OPTIONS = ("quick", "standard", "deep", "fable", "openai-backup")
BACKUP = "openai-backup"  # Claude の枠が逼迫したときだけ使う OpenAI 側のルート
LEVELS = ("unknown", "ok", "warn", "high", "critical")
USAGE_THRESHOLDS = ((60, 75, 90), (80, 90, 97))
PROJECT_WARN, PROJECT_HIGH = 85, 100
ETA_CRITICAL_MIN = 15
LOOKBACK_SEC, MIN_SPAN_SEC = 900, 300
STATE_TTL_SEC = 900
# 予測は直近15分の速度を最大5時間先までだけ延ばす。週枠を数日先まで線形に延ばすと、
# 一時的な集中作業だけで予測が数百%になり、余裕があるのに振り替えてしまうため
PROJECT_HORIZON_MIN = 300


def reset_ts(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.timestamp() if dt.tzinfo is not None else 0
    except (AttributeError, ValueError, OSError, OverflowError):
        return 0


def valid_used(u):
    return type(u) in (int, float) and 0 <= u <= 100


def window_stats(row, history, now):
    reset = reset_ts(row.get("resets"))
    u = row.get("used")
    if reset <= now or not valid_used(u):
        return None
    # Claude の取得時刻由来の端数秒は呼ぶたびに変わる。同一リセットの判定は秒単位。
    prior = min((s for s in history if s['account'] == row['account'] and s['window'] == row['window']
                 and int(reset_ts(s['resets'])) == int(reset) and valid_used(s['used'])
                 and MIN_SPAN_SEC <= now - s['ts'] <= LOOKBACK_SEC),
                key=lambda s: s['ts'], default=None)
    b = max(0, (u - prior['used']) * 60 / (now - prior['ts'])) if prior else None
    minutes = (reset - now) / 60
    return dict(window=row['window'], used=u, resets=row['resets'], minutes_to_reset=minutes,
                burn_per_hour=b * 60 if b is not None else None,
                projected=u + b * min(minutes, PROJECT_HORIZON_MIN) if b is not None else None,
                eta_exhaust_min=(100 - u) / b if b else None)


def window_level(w, weekly):
    warn, high, critical = USAGE_THRESHOLDS[weekly]
    used, p, eta = w['used'], w['projected'], w['eta_exhaust_min']
    if used >= critical or (eta is not None and eta < min(ETA_CRITICAL_MIN, w['minutes_to_reset'])):
        return 'critical'
    if used >= high or (p is not None and p >= PROJECT_HIGH):
        return 'high'
    if used >= warn or (p is not None and p >= PROJECT_WARN):
        return 'warn'
    return 'ok'


def routing(openai, claude, options=OPTIONS, fable='unknown'):
    """Claude を優先する。OpenAI（BACKUP）へ回すのは Claude の枠が high / critical のときだけ。
    fable は deep と同じく扱い、さらに Fable 専用の週枠が high 以上なら deep に下げる。"""
    both = openai == claude == 'critical'
    busy = openai in ('high', 'critical')  # 予備の OpenAI 側にも余裕がない
    mapping = {name: name for name in options}
    for name in mapping:
        heavy = name in ('deep', 'fable')
        target = name
        if claude == 'critical':
            target = 'quick' if both else BACKUP
        elif claude == 'high' and (heavy or name == 'standard'):
            target = 'standard' if busy else BACKUP
        elif claude == 'warn' and heavy:
            target = 'deep' if name == 'fable' and fable not in ('high', 'critical') else 'standard'
        elif claude in ('ok', 'unknown', 'warn') and name == BACKUP:
            target = 'standard'  # Claude に余裕があれば OpenAI は使わない
        elif name == 'fable' and fable in ('high', 'critical'):
            target = 'deep'  # Fable の週枠だけが逼迫しているときは Opus で続ける
        if target not in mapping:
            target = 'deep' if name == 'fable' and 'deep' in mapping else name
        mapping[name] = target if target in mapping else name
    return mapping, both


def summarize(accounts, mapping):
    parts = []
    for account, info in accounts.items():
        windows = {w['window']: w for w in info['windows']}
        words = []
        for name, label in zip(WINDOWS[account], ('5h', '週', 'Fable週')):
            if name == FABLE_WINDOW and name not in windows:
                continue
            w = windows.get(name)
            value = f"{w['used']:g}%" if w else '?'
            if w and w['burn_per_hour'] is not None:
                value += f"（+{w['burn_per_hour']:.0f}%/h→予測 {min(999, w['projected']):.0f}%）"
            words.append(f'{label} {value}')
        parts.append(('Claude' if account == 'claude' else 'OpenAI') + ' ' + ' / '.join(words))
    changes = ', '.join(f'{k}→{v}' for k, v in mapping.items() if k != v)
    return '・'.join(parts) + (f' ⚠ 振替: {changes}' if changes else '')


def build_state(rows, history, now, options=OPTIONS) -> dict:
    windows = {account: [w for row in rows if row.get('account') == account and row.get('window') in labels
                         if (w := window_stats(row, history, now)) is not None]
               for account, labels in WINDOWS.items()}
    return state_from_windows(windows, now, options)


def state_from_windows(by_account, now, options) -> dict:
    accounts = {}
    fable = 'unknown'
    for account, labels in WINDOWS.items():
        windows = by_account[account]
        main = [w for w in windows if w['window'] != FABLE_WINDOW]
        level = max((window_level(w, w['window'] != labels[0]) for w in main),
                    key=LEVELS.index, default='unknown')
        accounts[account] = dict(level=level, windows=windows)
        if account == 'claude':
            fable = max((window_level(w, True) for w in windows if w['window'] == FABLE_WINDOW),
                        key=LEVELS.index, default='unknown')
            accounts[account]['fable_level'] = fable
    mapping, both = routing(accounts['openai']['level'], accounts['claude']['level'], options, fable)
    return dict(updated_at=now, accounts=accounts, mapping=mapping, both_critical=both,
                summary=summarize(accounts, mapping))
