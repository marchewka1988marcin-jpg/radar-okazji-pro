"""Defensive normalization at the boundary of the public, read-only catalog.
Source JSON is never rewritten by this module; questionable records remain in
GitHub for inspection, not in the live comparison set.
"""
import math
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

def safe_url(value):
    if not isinstance(value, str) or not value or len(value) > 4096 or any(c.isspace() or ord(c)<32 for c in value) or '\\' in value:
        return False
    try:
        p = urlsplit(value)
        return p.scheme == "https" and bool(p.hostname) and p.username is None and p.password is None and (p.port is None or 0 < p.port <= 65535)
    except (ValueError, TypeError):
        return False

def number(value):
    try:
        return value if isinstance(value, (int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>0 else None
    except OverflowError:
        return None

def stamp(value):
    try:
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError, TypeError, OverflowError):
        return None

def canonical(url):
    p=urlsplit(url)
    q=sorted((k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid','dclid','msclkid','tracking_id'))
    return urlunsplit((p.scheme,p.netloc.lower(),p.path.rstrip('/') or '/',urlencode(q),''))
def obj(value):
    return value if isinstance(value,dict) else {}
def arr(value):
    return value if isinstance(value,list) else []
def strings(value):
    return [v for v in arr(value) if isinstance(v,str)]
def text(value):
    return value if isinstance(value,str) else ''
def clean_history(rows):
    by={}
    for x in arr(rows):
        if not isinstance(x,dict):continue
        at=stamp(x.get('at'));price=number(x.get('price_pln'))
        if at and price is not None:by[at]={'at':at.isoformat(),'price_pln':price}
    return [by[at] for at in sorted(by)][-200:]

def clean_record(raw):
    if not isinstance(raw,dict) or not text(raw.get('title')).strip() or not safe_url(raw.get('url')):return None
    o=dict(raw)
    for k in ('title','description','query','source','location','location_raw','category','segment','status','price_kind','krk_address_region','krk_address_evidence'):
        o[k]=text(o.get(k))
    o['location_aliases']=strings(o.get('location_aliases'))
    for key in ('price_pln','area_m2','first_price_pln','last_price_pln','deposit_pln','estimate_pln'):
        if key in o:o[key]=number(o[key])
    for key in ('deadline','auction_deadline','discovered_at','verified_at','last_seen_at','first_observed_at','last_observed_at','first_missing_at','disappeared_at','last_returned_at','verification_checked_at'):
        if key in o and not isinstance(o[key],str):o[key]=None
    if o['price_kind'] not in ('asking','starting','estimate','valuation','indicative','net'):
        o['price_kind']='unknown'
    o['archived']=o.get('archived') is True
    o['price_history']=clean_history(o.get('price_history'))
    for key in ('comparison_features','verification','document_analysis','opportunity','quality'):
        o[key]=dict(obj(o.get(key)))
    f=o['comparison_features']
    for k in ('building_area_m2','unit_area_m2','land_area_m2','rooms','year_built'):
        if k in f:f[k]=number(f[k])
    v=o['verification']
    for k in ('observed_asking_price','observed_building_area_m2','observed_unit_area_m2','observed_land_area_m2'):
        if k in v:v[k]=number(v[k])
    for k in ('status','checked_at'):
        if k in v and not isinstance(v[k],str):v[k]=None
    d=o['document_analysis'];d['conflicts']=strings(d.get('conflicts'))
    d['documents']=[x for x in arr(d.get('documents')) if isinstance(x,dict)]
    fields={}
    for k,values in obj(d.get('fields')).items():
        fields[k]=[r for r in arr(values) if isinstance(r,dict) and isinstance(r.get('value'),(int,float,str)) and not isinstance(r.get('value'),bool)]
    d['fields']=fields
    opp=o['opportunity'];opp['score']=opp.get('score') if isinstance(opp.get('score'),(int,float)) and not isinstance(opp.get('score'),bool) and 0<=opp['score']<=100 else None
    opp['reasons']=strings(opp.get('reasons'));opp['checks']=strings(opp.get('checks'))
    o['quality']['flags']=strings(o['quality'].get('flags'));o['quality']['blocking']=strings(o['quality'].get('blocking'))
    for k in ('duplicate_group','duplicate_confidence'):
        if not isinstance(o.get(k),str):o.pop(k,None)
    for key in ('comparison_features','verification','document_analysis','opportunity','quality'):
        if not isinstance(raw.get(key),dict) or not raw[key]:o.pop(key,None)
    return o

def clean_rows(rows):
    valid={};rejected=duplicates=0
    for raw in arr(rows):
        o=clean_record(raw)
        if o is None:rejected+=1;continue
        key=canonical(o['url'])
        if key in valid:
            duplicates+=1;prev=valid[key]
            def freshness(x):return stamp(x.get('last_seen_at') or x.get('last_observed_at') or x.get('discovered_at')) or datetime.min.replace(tzinfo=timezone.utc)
            latest,older=(o,prev) if freshness(o)>=freshness(prev) else (prev,o)
            latest['price_history']=clean_history(older['price_history']+latest['price_history'])
            valid[key]=latest
        else:valid[key]=o
    return list(valid.values()),rejected,duplicates

def clean_catalog(data):
    if not isinstance(data,dict) or not isinstance(data.get('offers'),list):
        raise ValueError('Nieprawidłowy katalog')
    geo=data.get('geography')
    if data['offers'] and (not isinstance(geo,dict) or not (isinstance(geo.get('places'),dict) or isinstance(geo.get('national_matches'),dict))):
        raise ValueError('Brak indeksu geograficznego')
    rows,rejected,duplicates=clean_rows(data['offers'])
    if data['offers'] and not rows:raise ValueError('Wszystkie rekordy katalogu są nieprawidłowe')
    rental=re.compile(r"\b(?:wynajem\s+(?:mieszkania|domu|lokalu)|na\s+wynajem|do\s+wynajęcia|najem\s+instytucjonalny)\b",re.I)
    non_sale=sum(bool(rental.search(o["title"])) for o in rows)
    rows=[o for o in rows if not rental.search(o["title"])]
    hist=dict(obj(data.get('market_history')))
    hist['records'],history_rejected,history_duplicates=clean_rows(hist.get('records'))
    health=dict(obj(data.get('source_health')))
    health['catalog_validation']={'rejected':rejected,'duplicates':duplicates,'non_sale':non_sale,'history_rejected':history_rejected,'history_duplicates':history_duplicates}
    return dict(data,offers=rows,geography=obj(geo),market_history=hist,source_health=health)
