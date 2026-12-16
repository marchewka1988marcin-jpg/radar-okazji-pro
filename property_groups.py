"""Probable duplicate advertisements, never deletion or proof of property identity."""
import re, hashlib, unicodedata
from collections import defaultdict
from urllib.parse import urlsplit
from offer_values import kind, market, positive

def norm(t):
 return ''.join(c for c in unicodedata.normalize('NFKD',str(t or '').lower().replace('ł','l')) if not unicodedata.combining(c))
def host(o):
 h=(urlsplit(o.get('url') or '').hostname or '').removeprefix('www.')
 return 'nieruchomosci-online.pl' if h.endswith('.nieruchomosci-online.pl') else h
def title(o):
 return re.sub(r'[^a-z0-9]+',' ',norm(o.get('title'))).strip()
def tokens(o):
 stop={'sprzedam','sprzedaz','sprzedazy','mieszkanie','mieszkania','dom','domy','dzialka','dzialki','budowlana','budowlane','nieruchomosc','lokal','bez','posrednikow','pokojowe','oferta','pokoje','pokoi','z','na','ul','m2','m','zl'}
 return {x for x in title(o).split() if len(x)>2 and not x.isdigit() and x not in stop and x not in norm(o.get('location')).split()}
def address(o):
 # Never use the town name as a street. Only explicitly marked street or
 # structured portal location where the next segment is the actual town.
 text=norm(o.get('title'))+' '+norm(o.get('location_raw'))
 m=re.search(r'\bul(?:ica)?\.?\s+([a-z][a-z-]{2,})(?:\s+(\d+[a-z]?))?',text)
 if m:return m[1],m[2] or ''
 parts=[x.strip() for x in norm(o.get('location_raw')).split(',')]
 if len(parts)>=3 and parts[1]==norm(o.get('location')) and parts[0]!=parts[1] and re.fullmatch(r'[a-z-]{3,}(?: \d+[a-z]?)?',parts[0]):
  x=parts[0].split();return x[0],x[1] if len(x)>1 else ''
 return '', ''
def rooms(o):
 f=o.get('comparison_features') or {}
 if positive(f.get('rooms')):return int(f['rooms'])
 m=re.search(r'\b(\d{1,2})[- ]*(?:pokojow\w*|pokoje|pokoi|pok\.)',norm(o.get('title')))
 return int(m[1]) if m else None
def subtype(o):
 t=title(o)
 for x in ('roln','lesn','rekreacyjn','inwestycyjn','budowlan'):
  if re.search(r'\b'+x,t):return x
 return ''
def candidate(o):
 t=norm(o.get('title'))
 return (not o.get('archived') and o.get('price_kind')=='asking' and market(o) and kind(o) in ('building','unit','land') and bool(o.get('location')) and positive(o.get('price_pln')) and positive(o.get('area_m2')) and not re.search(r'\budzial|wspolwlasn|inwestycja deweloperska|w budowie|pakiet|kilka dzialek|dwie dzialki|licytac|przetarg|syndyk|\brod\b',t))
def description_tokens(o):
 # Ignore card boilerplate; use only substantive longer text.
 t=norm(o.get('description'))
 if len(t)<150:return set()
 return {x for x in re.findall(r'[a-z]{5,}',t) if x not in {'sprzedaz','powierzchnia','nieruchomosc','mieszkanie','dzialka','ogloszenie','posrednikow','czestochowski','slaskie','blachownia','zobacz','oferta','ulubionych'}}
def compatible(a,b):
 if norm(a['location'])!=norm(b['location']) or kind(a)!=kind(b):return False
 x,y=address(a),address(b)
 if x[0] and y[0] and (x[0]!=y[0] or x[1] and y[1] and x[1]!=y[1]):return False
 ar,br=rooms(a),rooms(b)
 if ar and br and ar!=br:return False
 at,bt=subtype(a),subtype(b)
 if kind(a)=='land' and at and bt and at!=bt:return False
 aa,ba=a['area_m2'],b['area_m2']; ap,bp=a['price_pln'],b['price_pln']
 same_area=abs(aa-ba)<=max(.1,min(aa,ba)*.001)
 if not same_area:return False
 ta,tb=tokens(a),tokens(b); common=ta&tb
 distinctive=len(common)>=2 and len(common)/max(1,min(len(ta),len(tb)))>=.75
 same_street=bool(x[0] and x[0]==y[0])
 same_title=title(a)==title(b) and len(ta)>=2
 da,db=description_tokens(a),description_tokens(b)
 similar_description=len(da&db)>=8 and len(da&db)/max(1,min(len(da),len(db)))>=.8
 price_equal=abs(ap-bp)<=1
 if host(a)==host(b):
  # Same portal often contains several units of one development; require
  # strong additional evidence, not just an identical price and size.
  return (price_equal and same_title and (same_street or len(ta)>=4)) or (similar_description and (same_street or distinctive) and abs(ap-bp)/max(ap,bp)<=.15)
 if price_equal:return (same_street and (distinctive or (ar and br and ar==br) or (x[1] and x[1]==y[1]))) or (similar_description and distinctive) or (same_title and len(ta)>=4)
 # Different prices only with a street and distinctive matching title.
 return ((same_street and distinctive) or (similar_description and (same_street or distinctive))) and abs(ap-bp)/max(ap,bp)<=.15

def mark_duplicates(offers):
 buckets=defaultdict(list)
 for o in offers:
  for k in ('duplicate_group','duplicate_count','duplicate_confidence'):o.pop(k,None)
  if candidate(o):buckets[(norm(o['location']),kind(o))].append(o)
 for bucket in buckets.values():
  # Pairwise clique check prevents chain merges. Refuse ambiguous alternatives
  # within one portal unless they are independently compatible with each other.
  bucket.sort(key=lambda o:o["area_m2"])
  n=len(bucket);adj=[set() for _ in bucket]
  for i in range(n):
   for j in range(i+1,n):
    if bucket[j]["area_m2"]-bucket[i]["area_m2"]>max(.1,bucket[i]["area_m2"]*.001):break
    if compatible(bucket[i],bucket[j]):adj[i].add(j);adj[j].add(i)
  seen=set()
  for i in range(n):
   if i in seen or not adj[i]:continue
   component={i};stack=[i]
   while stack:
    for j in adj[stack.pop()]-component:component.add(j);stack.append(j)
   seen.update(component)
   if any(not (component-{j})<=adj[j] for j in component):continue
   group=[bucket[j] for j in component]
   if len(group)<2:continue
   gid=hashlib.sha256('|'.join(sorted(x['url'] for x in group)).encode()).hexdigest()[:16]
   for o in group:o.update(duplicate_group=gid,duplicate_count=len(group),duplicate_confidence='probable')
