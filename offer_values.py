"""Conservative recovery of advertised total prices and the correct area.
No guessed values, rates, deposits, valuations, unrelated cards or multi-lot totals."""
import re, math
from urllib.parse import urlsplit

NUM=r'(?:\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)(?:[,.]\d{1,4})?'
AMT=r'(?<![\d.,])('+NUM+r')\s*(?:zł(?:otych)?|PLN)(?!\w|\s*(?:/|za\s+(?:1\s*)?m|\/))'
AREA=r'(?<![\d.,])('+NUM+r')\s*(m²|m2|m\^2|ha)(?![\w/])'
MARKET=('olx.pl','otodom.pl','gratka.pl','posrednik.pl','nieruchomosci-online.pl','morizon.pl','adresowo.pl','sprzedajemy.pl')
def positive(v):
 return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>0
def number(v):
 try:
  s=re.sub(r'\s+','',str(v))
  if ',' in s:s=s.replace('.','').replace(',','.')
  elif re.fullmatch(r'\d{1,3}(?:\.\d{3})+',s):s=s.replace('.','')
  n=float(s)
  return n if positive(n) else None
 except (ValueError,TypeError):return None
def single(vals):
 vals={v for v in vals if positive(v)}
 return next(iter(vals)) if len(vals)==1 else None
def market(o):
 h=(urlsplit(o.get('url') or '').hostname or '').lower()
 return any(h==x or h.endswith('.'+x) for x in MARKET) and not re.search(r'licytac|przetarg|syndyk|komornik|wynajem|dzierżaw',o.get('title') or '',re.I)
def kind(o):
 t=o.get('title') or '';k=o.get('category')
 if re.search(r'\budzia[łl]|współwłasnoś|\bROD\b',t,re.I):return 'share'
 if k=='domy' or re.search(r'\bdom(?:u|y)?\b|budynek mieszkalny|bliźniak|szeregowiec',t,re.I):return 'building'
 if k in ('mieszkania','lokale_uzytkowe') or re.search(r'mieszkan|apartament|kawalerka|lokal',t,re.I):return 'unit'
 if k=='dzialki' or re.search(r'działk|grunt',t,re.I):return 'land'
 return ''
def extract_price(o):
 t=o.get('title') or '';d=o.get('description') or ''
 for pattern,typ in [(r'(?:cena wywoławcza|cena wywołania)\s*[:–-]?\s*'+AMT,'starting'),(r'^Sprzedaż\s*·\s*'+AMT,'asking')]:
  vals=[number(m[1]) for m in re.finditer(pattern,d,re.I)]
  if len(vals)==1 and positive(vals[0]) and vals[0]>=1000:return vals[0],typ
 if market(o):
  if o.get('source')=='Adresowo' and re.search(r'^\s*\d{1,2}\s+',d):
   # Adresowo prefix is a separate image count; the rest of the price must match the area field.
   m=re.match(r'^\s*\d{1,2}\s+('+NUM+r')\s*zł\s+'+AREA,d,re.I)
   if m:
    p=number(m[1])
    if p and p>=1000:return p,'asking'
  # Compact market result card or explicit label; not the entire detail page.
  if re.search(r'\b(?:od|do)\s+'+AMT,d,re.I) or re.search(r'\d\s*[-–]\s*\d[\d ]*\s*zł',d,re.I):return None,None
  vals=[number(m[1]) for m in re.finditer(AMT,d,re.I) if not re.search(r'(?:czynsz|wadium|kaucja|opłaty|oszacowanie|prowizja|rata)\s*[:–-]?\s*$',d[max(0,m.start()-40):m.start()],re.I)]
  # Some portal cards contain both total and unit price, which is excluded by AMT.
  p=single(v for v in vals if v and v>=1000)
  if p:return p,'asking'
 return None,None
def area_number(value,unit):
 if unit.lower()=='ha':
  try:
   n=float(re.sub(r'\s+','',value).replace(',','.'))
   return n*10000 if positive(n) else None
  except (TypeError,ValueError):return None
 return number(value)
def area_candidates(text):
 return [v for m in re.finditer(AREA,text,re.I) if (v:=area_number(m[1],m[2]))]
def card_area(text):
 # A portal's dedicated area field, optionally followed by its per-m² rate.
 m=re.match(r'^\s*'+AREA,text,re.I)
 return area_number(m[1],m[2]) if m else None
def area_label(category):
 return {'mieszkania':'Powierzchnia mieszkania','domy':'Powierzchnia domu','dzialki':'Powierzchnia działki'}.get(category)
def labelled_area(text,k):
 labels={'building':r'pow(?:ierzchnia)?\.?\s+(?:użytkowa\s+)?(?:domu|budynku)|powierzchnia\s+użytkowa|metraż\s+domu',
 'unit':r'pow(?:ierzchnia)?\.?\s+(?:użytkowa\s+)?(?:mieszkania|lokalu)|metraż(?:\s+mieszkania)?|powierzchnia\s+użytkowa',
 'land':r'pow(?:ierzchnia)?\.?\s+(?:działki|gruntu|nieruchomości gruntowej)|działka\s+o\s+powierzchni'}
 if k not in labels:return None
 vals=[]
 for m in re.finditer(r'(?:'+labels[k]+r')\s*[:–-]?\s*'+AREA,text,re.I):
  v=area_number(m[1],m[2])
  if v and not (k!='land' and m[2].lower()=='ha'):vals.append(v)
 return single(vals)
def area_from_text(o):
 t=o.get('title') or '';d=o.get('description') or '';k=kind(o)
 if k in ('share',''):return None
 both=t+' · '+d
 explicit=labelled_area(both,k)
 if explicit:return explicit
 # Never take plot area as house area, or ancillary area as dwelling area.
 if k=='building' and re.search(r'działk|grunt|parcel',both,re.I):return None
 def safe_generic(s):
  if re.search(r'(?:ogrod\w*|ogród\w*|ogródek\w*|taras\w*|balkon\w*|piwnic\w*|garaż\w*|komórk\w*)\s*[:–-]?\s*\d|\d\s*[-–]\s*\d',s,re.I):return None
  s=re.sub(r'\bM[-–]\d+\s+(?=\d)','',s,flags=re.I)
  vals=area_candidates(s)
  return single(vals)
 v=safe_generic(t)
 if v:return v
 if market(o):
  return safe_generic(d)
 return None
def doc_value(o,key):
 a=o.get('document_analysis') or {}
 if a.get('status') in ('unavailable','unreadable') or a.get('limited') or a.get('conflicts') or any(d.get('status')!='text' for d in a.get('documents',[])):return None
 if len({r.get('value') for r in a.get('fields',{}).get('parcels',[])})>1:return None
 return single(r.get('value') for r in a.get('fields',{}).get(key,[]) if r.get('method')!='ocr')
def recover(o):
 """Fill missing data from evidence already associated with this exact URL."""
 k=kind(o);v=o.get('verification') or {};f=o.get('comparison_features') or {}
 p,typ=extract_price(o)
 if market(o) and v.get('status')=='reachable' and positive(v.get('observed_asking_price')):
  # Do not replace a more recently observed list price with older detail evidence.
  if not p or str(v.get('checked_at') or '')>=str(o.get('last_seen_at') or ''):p,typ=v['observed_asking_price'],'asking'
 if not p and not positive(o.get('price_pln')):
  p=doc_value(o,'asking_price' if market(o) else 'starting_price');typ='asking' if market(o) else 'starting'
 if p and (not positive(o.get('price_pln')) or (o.get('source')=='Adresowo' and extract_price(o)[0]==p and o.get('price_pln')!=p)):
  o['price_pln']=p;o['price_kind']=typ;o['price_recovered']=True
 key={'building':'building_area_m2','unit':'unit_area_m2','land':'land_area_m2'}.get(k)
 a=area_from_text(o)
 # Use explicitly typed area, including a detail-page observation.
 if key:
  explicit=labelled_area((o.get('title') or '')+' · '+(o.get('description') or ''),k)
  a=explicit or (v.get('observed_'+key) if v.get('status')=='reachable' else None) or f.get(key) or doc_value(o,key) or a
 if positive(a):
  if not positive(o.get('area_m2')) or (key and (explicit or v.get('observed_'+key) or f.get(key) or doc_value(o,key))):
   if o.get('area_m2')!=a:o['area_m2']=a;o['area_recovered']=True
  if key:
   o['comparison_features']={**f,key:a}
 return o
