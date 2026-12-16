"""Comparable asking-price screening; never a valuation."""
import math,re
from collections import defaultdict,Counter
from statistics import median
from offer_values import positive,kind
from property_groups import norm

BAD={'missing_signal','closed_signal','sold_signal','closed','redirected','blocked','unavailable'}
RISK=r'\budzial|wspolwlasn|\bpokoj\b|licytac|przetarg|syndyk|\bprojekt\b|w budowie|deweloper|do remontu|do rozbiorki|\brod\b|lokatorem|sluzebnos|pakiet|dwie dzialki'
def segment(o):
 t=norm(o.get('title'));k=kind(o)
 if k=='unit':return 'lokale użytkowe' if o.get('category')=='lokale_uzytkowe' or re.search(r'lokal (?:uzytk|handl|uslug|biur)',t) else 'mieszkania'
 if k=='building':return 'domy'
 if k=='land':
  tags=[name for pattern,name in [('budowlan','działki budowlane'),('roln|lesn','grunty rolne i leśne'),('rekreac','działki rekreacyjne'),('inwestycyjn|uslugow|przemyslow','działki inwestycyjne')] if re.search(pattern,t)]
  return tags[0] if len(tags)==1 else None
 return None
def comparable_area(o):
 s=segment(o);f=o.get('comparison_features') or {}
 if s=='domy':v=f.get('building_area_m2')
 elif s in ('mieszkania','lokale użytkowe'):v=f.get('unit_area_m2') or (o.get('area_m2') if s=='mieszkania' else None)
 elif s:v=f.get('land_area_m2') or o.get('area_m2')
 else:v=None
 return v if positive(v) else None
def audit(o):
 p=o.get('price_pln');a=comparable_area(o);s=segment(o);v=o.get('verification') or {};d=o.get('document_analysis') or {}
 flags=[];blocking=[]
 if not positive(p):flags.append('Brak ceny całkowitej')
 if not positive(o.get('area_m2')):flags.append('Brak powierzchni')
 if s=='domy' and not a:flags.append('Niepotwierdzona powierzchnia budynku');blocking.append('area_type')
 if v.get('status') in BAD:flags.append('Źródło niedostępne lub ogłoszenie zakończone');blocking.append('source')
 if d.get('conflicts'):flags.append('Sprzeczne dane dokumentu');blocking.append('conflict')
 if positive(a) and positive(p) and o.get('price_kind')=='asking':
  u=p/a;low,high=(100,100000) if s in ('mieszkania','domy','lokale użytkowe') else (.05,20000)
  if u<low or u>high:flags.append('Nietypowa cena za m² — sprawdź jednostkę i zakres sprzedaży');blocking.append('unit_outlier')
  if s in ('mieszkania','domy','lokale użytkowe') and (a<8 or a>5000):flags.append('Nietypowa powierzchnia budynku lub lokalu');blocking.append('area_outlier')
 observed=v.get('observed_asking_price')
 if v.get('status')=='reachable' and positive(p) and positive(observed) and abs(p-observed)/max(p,observed)>.15:
  flags.append('Cena na stronie różni się od ceny w katalogu');blocking.append('price_conflict')
 o['quality']={'flags':flags,'blocking':blocking,'status':'review' if flags else 'ok'}
 return o['quality']
def distance(a,b):
 x=a.get('geo') or {};y=b.get('geo') or {}
 try:
  if not x.get('radius_checked') or not y.get('radius_checked'):return math.inf
  lat1,lon1,lat2,lon2=map(math.radians,(x['lat'],x['lon'],y['lat'],y['lon']))
  h=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
  return 6371*2*math.asin(math.sqrt(min(1,h)))
 except (KeyError,ValueError,TypeError):return math.inf
def eligible(o):
 return (not o.get('institution') and not o.get('archived') and o.get('price_kind')=='asking' and bool(o.get('location')) and positive(o.get('price_pln')) and comparable_area(o) and not (o.get('quality') or {}).get('blocking') and not re.search(RISK,norm(str(o.get('title') or '')+' '+str(o.get('description') or ''))))
def comparables(offers):
 buckets=defaultdict(list)
 for o in offers:
  for k in ('relative_price_pct','comparable_count','comparable_basis','market_comparison'):o.pop(k,None)
  audit(o)
  if eligible(o):buckets[segment(o)].append(o)
 for s,items in buckets.items():
  unique={}
  for o in sorted(items,key=lambda x:((x.get('verification') or {}).get('status')!='reachable',x['price_pln'])):
   unique.setdefault(o.get('duplicate_group') or o.get('url') or id(o),o)
  peers=list(unique.values())
  for o in items:
   a=comparable_area(o);key=o.get('duplicate_group') or o.get('url') or id(o)
   pool=[x for x in peers if (x.get('duplicate_group') or x.get('url') or id(x))!=key and .75*a<=comparable_area(x)<=1.25*a]
   rooms=(o.get('comparison_features') or {}).get('rooms')
   pool=[x for x in pool if not rooms or not (x.get('comparison_features') or {}).get('rooms') or rooms==(x.get('comparison_features') or {}).get('rooms')]
   same=[x for x in pool if norm(x['location'])==norm(o['location'])]
   chosen=same;scope='miejscowość';km=0
   if len(chosen)<5:
    for limit in (10,20):
     chosen=[x for x in pool if norm(x['location'])==norm(o['location']) or distance(o,x)<=limit]
     scope='okolica';km=limit
     if len(chosen)>=5:break
   if len(chosen)<5:continue
   chosen=sorted(chosen,key=lambda x:(0 if x['location']==o['location'] else distance(o,x),abs(comparable_area(x)-a)/a))[:30]
   vals=[x['price_pln']/comparable_area(x) for x in chosen];m=median(vals)
   if not positive(m):continue
   u=o['price_pln']/a;rel=round((u/m-1)*100,1)
   reach=sum((x.get('verification') or {}).get('status')=='reachable' for x in chosen)
   confidence='umiarkowana' if km==0 and len(chosen)>=10 and reach>=len(chosen)*.7 else 'ograniczona'
   o.update(relative_price_pct=rel,comparable_count=len(chosen),comparable_basis=s+' · '+scope+(f' do {km} km' if km else ''),market_comparison={'version':2,'segment':s,'scope':scope,'radius_km':km,'sample':len(chosen),'reachable_sample':reach,'median_unit_pln':round(m,2),'subject_unit_pln':round(u,2),'reference_total_pln':round(m*a),'difference_pln':round(m*a-o['price_pln']),'relative_pct':rel,'confidence':confidence})
def quality_summary(offers):
 active=[o for o in offers if not o.get('archived')]
 counts=Counter(flag for o in active for flag in (o.get('quality') or {}).get('flags',[]))
 return {'version':2,'active':len(active),'review':sum(bool((o.get('quality') or {}).get('flags')) for o in active),'blocked_from_comparison':sum(bool((o.get('quality') or {}).get('blocking')) for o in active),'compared':sum(bool(o.get('market_comparison')) for o in active),'flags':dict(counts)}
