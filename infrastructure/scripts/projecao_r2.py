#!/usr/bin/env python3
"""Monthly projection of the R2 cache. Arithmetic only: no network, no credential.

Every assumption is a named value below, so that measured numbers can replace it.
"""
from math import ceil

COURTS, BLOCK_SECONDS = 4, 30
HOURS = {d: (17, 24) for d in range(5)} | {5: (15, 24), 6: (15, 24)}  # Monday = 0, America/Fortaleza
FREE = {'GB-mês': 10, 'Classe A': 1_000_000, 'Classe B': 10_000_000}
PREVIEW_LIMIT_GB, ORDER_LIMIT_GB = 9, 1          # backend/r2_cache.py
PREVIEW_LANE_MBPS, ORDER_LANE_MBPS = 3, 5        # 3/8 and 5/8 of ARENA_R2_UPLOAD_MBPS=8
ORDER_STAY_HOURS = 2
FILMSTRIP_KB = 10
SCENARIOS = {
    #               MB per block; blocks watched and strips per client; share of blocks older than 24 h;
    #               share of clients who buy, seconds bought, Mbps of the original, downloads per purchase
    'realista': {'block': 1.88, 'blocks': 12, 'strips': 5, 'cold': .10, 'buy': .20, 'seconds': 60, 'mbps': 4, 'reads': 1.5},
    'conservador': {'block': 2.0, 'blocks': 40, 'strips': 15, 'cold': .30, 'buy': .50, 'seconds': 120, 'mbps': 6, 'reads': 3},
}


def recorded(hour):
    """1 when this hour of the week is recorded."""
    begin, end = HOURS[hour // 24 % 7]
    return begin <= hour % 24 < end


WEEK_HOURS = sum(recorded(h) for h in range(168))
MONTH_HOURS = WEEK_HOURS * 30 / 7


def warm(block_mb):
    """Average of the daily peaks (what Cloudflare bills) and the highest one, in GB."""
    hourly = COURTS * 3600 / BLOCK_SECONDS * block_mb / 1000
    held = [hourly * sum(recorded(h - back) for back in range(24)) for h in range(168, 336)]
    peaks = [max(held[d * 24:d * 24 + 24]) for d in range(7)]
    return sum(peaks) / 7, max(peaks), hourly


def project(clients, s):
    average, peak, hourly = warm(s['block'])
    warm_puts = COURTS * 3600 / BLOCK_SECONDS * MONTH_HOURS
    sessions = clients * MONTH_HOURS
    cold_puts = sessions * s['blocks'] * s['cold']  # worst case: nobody shares an old block
    order_mb = s['seconds'] * s['mbps'] / 8
    orders = sessions * s['buy']
    order_wanted = clients * s['buy'] * ORDER_STAY_HOURS * order_mb / 1000
    order_puts = orders * (1 if order_mb < 16 else 2 + ceil(order_mb / 8.39))
    # One listing every five minutes (1,000 objects per page), all day.
    lists = 30 * 288 * ceil(peak * 1000 / s['block'] / 1000 + .001)
    reads = sessions * s['blocks'] + orders * s['reads']
    return {
        'sessões por mês': sessions, 'pedidos por mês': orders,
        'armazenamento quente, média dos picos (GB)': average, 'maior pico diário de prévias (GB)': peak,
        'pedidos pagos guardados por 2 h, desejado (GB)': order_wanted, 'GB-mês total': average + min(order_wanted, ORDER_LIMIT_GB),
        'Classe A': warm_puts + cold_puts + order_puts + lists, 'Classe B': reads,
        'envio de prévias (Mbps, durante o jogo)': hourly * 8000 / 3600 + clients * s['blocks'] * s['cold'] * s['block'] * 8 / 3600,
        'envio de pedidos (Mbps)': clients * s['buy'] * order_mb * 8 / 3600,
        'entregue direto pelo R2 (GB/mês)': (sessions * s['blocks'] * s['block'] + orders * s['reads'] * order_mb) / 1000,
        'miniaturas pelo servidor local (GB/mês)': sessions * s['strips'] * FILMSTRIP_KB / 1e6,
        'miniaturas pelo servidor local (Mbps)': clients * s['strips'] * FILMSTRIP_KB * 8 / 1000 / 3600,
    }


def main():
    number = lambda v: f'{v:,.0f}' if v >= 100 else f'{v:,.2f}'
    fix = lambda text: text.replace(',', ' ').replace('.', ',')
    print(f'Horas gravadas por mês (30 dias): {fix(number(MONTH_HOURS))} · franquia: ' + ', '.join(f'{k} {fix(number(v))}' for k, v in FREE.items()))
    for name, scenario in SCENARIOS.items():
        table = {n: project(n, scenario) for n in (20, 40, 80, 160)}
        print(f'\n### Cenário {name}\n\n| Clientes por hora | ' + ' | '.join(map(str, table)) + ' |\n|---|' + '---:|' * len(table))
        for key in table[20]:
            print(f'| {key} | ' + ' | '.join(fix(number(row[key])) for row in table.values()) + ' |')
        # Little's law: arrivals per hour x time on the site.
        print('| pessoas ao mesmo tempo, se cada uma ficar 6 min | ' + ' | '.join(fix(number(n * 6 / 60)) for n in table) + ' |')


if __name__ == '__main__':
    main()
