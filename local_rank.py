"""Run after recover, duplicate detection and quality audit."""
import re
from collections import defaultdict
from statistics import median
from market_intelligence import comparable_area, eligible, segment, norm, positive, distance
from radius_policy import ORIGIN

CENTER = {'geo': dict(lat=ORIGIN[0], lon=ORIGIN[1], radius_checked=True)}


def candidate(o):
    v = o.get('verification') or {}
    if (v.get('status') != 'reachable' or not eligible(o) or
            not o.get('url') or not o.get('title') or o.get('outside_radius')
            or not distance(CENTER, o) <= 50):
        return False
    if re.search(r'komornik|przetarg|licytac|syndyk|wywolaw|wywolania|wynajem|czynsz miesieczny za najem|stan surowy|odstapienie',
                 norm(' '.join(str(o.get(k) or '') for k in ('title','source','query')))):
        return False
    a = comparable_area(o)
    if segment(o) in ('mieszkania','domy','lokale użytkowe'):
        sizes = re.findall(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*m(?:2|²|kw)', o['title'], re.I)
        if sizes and all(abs(float(x.replace(',', '.'))-a) > max(1, .03*a) for x in sizes):
            return False
    observed = v.get('observed_asking_price')
    if positive(observed) and abs(observed / o['price_pln'] - 1) > .05:
        return False
    u = o['price_pln'] / comparable_area(o)
    if segment(o) in ('mieszkania','domy','lokale użytkowe'):
        return 800 <= u <= 35000
    return 1 <= u <= 3000


def local_rank(rows):
    groups = defaultdict(list)
    seen = set()
    for o in rows:
        o.pop('local_rank', None)
    for o in sorted(filter(candidate, rows), key=lambda x: (x['price_pln'], x['url'])):
        key = o.get('duplicate_group') or o['url']
        if key in seen or o['url'] in seen:
            continue
        seen.update((key, o['url']))
        a = comparable_area(o)
        rooms = (o.get('comparison_features') or {}).get('rooms')
        groups[segment(o), norm(o['location'])].append((o, a, rooms, o['price_pln']/a))
    for (kind, place), items in groups.items():
        for o, area, rooms, unit in items:
            peers = [u for x, a, r, u in items if x is not o and .75*area <= a <= 1.25*area
                     and (not rooms or not r or rooms == r)]
            if len(peers) < 5:
                continue
            m = median(peers)
            discount = 1 - unit/m
            if .10 <= round(discount, 8) <= .55:
                o['local_rank'] = dict(discount=round(discount*100, 3), sample=len(peers),
                                       median=round(m, 2), unit=unit, segment=kind)
