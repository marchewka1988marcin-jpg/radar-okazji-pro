#!/usr/bin/env python3
"""Public search discovery. All search hits are leads, not verified auctions."""
import json, re, sys, time, hashlib, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path
from statistics import median
from math import radians, sin, cos, asin, sqrt
from io import BytesIO
from zipfile import ZipFile
import unicodedata
import requests
from bs4 import BeautifulSoup

OUT=Path("data/verified.json")
PLACES=["Blachownia","Częstochowa","Kłobuck","Konopiska","Wręczyca Wielka","Poczesna","Myszków","Olsztyn śląskie","Kłomnice","Koniecpol","Herby","Lubliniec","Koziegłowy","Poraj","Mstów","Janów częstochowski","Przyrów","Rędziny","Kamienica Polska"]
QUERIES=[
 '"licytacja nieruchomości" "Częstochowa"',
 '"licytacja nieruchomości" "Kłobuck"',
 '"licytacja nieruchomości" "Blachownia"',
 '"syndyk" "nieruchomości" "Częstochowa"',
 '"przetarg" "nieruchomości" "Częstochowa"',
 '"przetarg" "nieruchomości" "Blachownia"',
 '"sprzedaż nieruchomości" "BIP" "Kłobuck"',
 '"sprzedaż nieruchomości" "BIP" "Lubliniec"',
 '"licytacja nieruchomości" "Myszków"',
 '"przetarg" "nieruchomości" "Konopiska"',
 '"licytacja" "Wręczyca Wielka" nieruchomość',
 '"licytacja" "Poczesna" nieruchomość',
 '"KOWR" "przetarg" "śląskie" nieruchomości',
 'site:licytacje.komornik.pl "Częstochowa" nieruchomości',
 'site:licytacje.komornik.pl "Kłobuck" nieruchomości',
 'site:listaprzetargow.pl "Częstochowa" licytacje',
 'site:licytor.pl "Częstochowa" nieruchomość',
 'site:krz.ms.gov.pl "Częstochowa" nieruchomość',
 'site:olx.pl/d/oferta/ nieruchomości Częstochowa sprzedaż',
 'site:otodom.pl/pl/oferta/ Częstochowa działka dom mieszkanie',
 'site:posrednik.pl/listings/ Częstochowa sprzedaż',
 'site:gov.pl "KOWR" "Częstochowa" "sprzedaż"',
 'site:gov.pl "licytacja" "nieruchomości" "Częstochowa"',
 '"syndyk" "sprzedaż" "Kłobuck" nieruchomości',
 'site:gov.pl/web/kowr "Lubliniec" przetarg',
 'site:amw.com.pl "Częstochowa" nieruchomości',
 'site:powiatklobucki.pl "sprzedaży" "nieruchomości"'
]
PROPERTY=re.compile(r"nieruchom|dzia[łl]k|lokal|mieszkan|dom\b|grunt|licytac|przetarg|syndyk|komornik|zabudowan|budyn|kamienic|posesj|sprzeda[żz]",re.I)
TRUSTED=re.compile(r"(?:olx\.pl|otodom\.pl|posrednik\.pl|licytacje\.komornik\.pl|listaprzetargow\.pl|licytor\.pl|adradar\.pl|aukcjeskarbowe\.pl|amw\.com\.pl|powiatklobucki\.pl|gminaklobuck\.pl|(?:^|\.)bip\.|(?:^|\.)gov\.pl|(?:^|\.)kowa?nr?\.gov\.pl)",re.I)
LOCAL=re.compile(r"blachown|cz[eę]stochow|k[łl]obuck|konopisk|wr[eę]czyc|poczesn|myszk[oó]w|olsztyn|k[łl]omnic|koniecpol|herby|lubliniec|kozieg[łl]ow|poraj|mst[oó]w|przyr[oó]w|r[eę]dzin|kamienic[aey] polsk|jan[oó]w",re.I)
HEAD={"User-Agent":"Mozilla/5.0 (compatible; RadarOkazji/1.0; public search discovery)"}
SOURCE_ERRORS=[]
# Locality centres: GeoNames (CC BY 4.0), https://www.geonames.org/
# Coordinates are town centres, never assumed to identify a specific parcel.
GEO_URL="https://download.geonames.org/export/dump/PL.zip"
def norm(s):
 return "".join(c for c in unicodedata.normalize("NFKD",str(s).lower().replace("ł","l")) if not unicodedata.combining(c))
def distance_km(a,b):
 lat1,lon1,lat2,lon2=map(radians,[a[0],a[1],b[0],b[1]])
 h=sin((lat2-lat1)/2)**2+cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
 return 6371*2*asin(sqrt(min(1,h)))
def locality_data(previous,now):
 old=previous if isinstance(previous,dict) else {}
 try:
  if old.get("places") and datetime.fromisoformat(old.get("updated_at",""))>now-timedelta(days=30):return old
 except (ValueError,TypeError):pass
 try:
  r=requests.get(GEO_URL,headers=HEAD,timeout=(5,25));r.raise_for_status()
  if len(r.content)>40*1024*1024:raise ValueError("GeoNames archive too large")
  names={norm(p.replace(" śląskie","").replace(" częstochowski","")):p for p in PLACES}
  candidates={p:[] for p in PLACES};origin=None
  with ZipFile(BytesIO(r.content)) as z:
   if z.getinfo("PL.txt").file_size>200*1024*1024:raise ValueError("GeoNames data too large")
   with z.open("PL.txt") as stream:
    for row in stream:
     x=row.decode("utf-8").rstrip("\n").split("\t")
     if len(x)<15 or x[6]!="P":continue
     xy=(float(x[4]),float(x[5]))
     if x[0]=="3103274":origin=xy
     p=names.get(norm(x[1]))
     if p:candidates[p].append(xy)
  if origin is None:raise ValueError("GeoNames origin missing")
  places={"Blachownia":{"lat":origin[0],"lon":origin[1],"distance_km":0}}
  for p,coords in candidates.items():
   if p=="Blachownia":continue
   near=[xy for xy in coords if distance_km(origin,xy)<=120]
   if not near:continue
   # Only accept a unique locality, or records of essentially the same centre.
   if any(distance_km(near[0],xy)>2 for xy in near[1:]):continue
   xy=near[0];places[p]={"lat":xy[0],"lon":xy[1],"distance_km":round(distance_km(origin,xy),1)}
  if len(places)<5:raise ValueError("insufficient locality records")
  return {"updated_at":now.isoformat(),"source":"GeoNames — CC BY 4.0","places":places}
 except (requests.RequestException,ValueError,KeyError,OSError) as exc:
  SOURCE_ERRORS.append("GeoNames: "+str(exc)[:100]);return old
 except Exception as exc:
  SOURCE_ERRORS.append("GeoNames: "+type(exc).__name__);return old

def mark_duplicates(offers):
 # Cross-portal duplicate candidates; never delete an ad or claim identity.
 groups={}
 for o in offers:
  o.pop("duplicate_group",None);o.pop("duplicate_count",None)
  title=norm(o.get("title",""))
  title=re.sub(r'[^a-z0-9]+',' ',title).strip()
  if o.get("archived") or o.get("price_kind")!="asking" or len(title)<24 or len(title.split())<4:continue
  if not all(o.get(k) for k in ("location","category","price_pln","area_m2")):continue
  k=(o["location"],o["category"],round(o["price_pln"]),round(o["area_m2"],1),title)
  groups.setdefault(k,[]).append(o)
 for k,group in groups.items():
  hosts={urllib.parse.urlsplit(o["url"]).hostname.removeprefix("www.") for o in group}
  if len(hosts)<2:continue
  ident=hashlib.sha256(repr(k).encode()).hexdigest()[:16]
  for o in group:o["duplicate_group"]=ident;o["duplicate_count"]=len(group)

def bip_klobuck():
 return municipal_bip("https://gminaklobuck.pl/ogloszenia","Kłobuck",r'/ogloszenie/[^/?#]+')

NUM=r'\d[\d \u00a0\u202f]*(?:[,.]\d{1,2})?'
def number(v):
 try:
  n=float(re.sub(r'\s+','',v).replace(',','.'))
  return n if n>0 else None
 except (ValueError,TypeError):return None

def enrich(o,now):
 title=o.get("title","");desc=o.get("description","")
 m=re.search(r'^Sprzedaż\s*·\s*('+NUM+r')\s*zł(?!\s*/)',desc,re.I)
 start=re.search(r'cena wywoławcza\s*[:–-]?\s*('+NUM+r')\s*zł(?!\s*/)',desc,re.I)
 p=number((start or m).group(1)) if start or m else None
 if p and p>=1000:
  o["price_pln"]=p;o["price_kind"]="starting" if start else "asking"
  h=o.setdefault("price_history",[])
  if not h or h[-1].get("price_pln")!=p:h.append({"at":now.isoformat(),"price_pln":p})
  o["price_history"]=h[-100:]
 else:o.pop("price_pln",None);o.pop("price_kind",None)
 matches=re.findall(r'('+NUM+r')\s*(m²|m2|ha)(?![\w])',title,re.I)
 # A balcony mentioned later is not the measured area; reject only ancillary-area labels immediately before the number.
 o.pop("area_m2",None)
 if len(matches)==1 and not re.search(r'(?:ogrod\w*|ogród\w*|ogródek\w*|taras\w*|balkon\w*|piwnic\w*|garaż\w*|komórk\w*)(?:\s*[:–-])?\s*\d',title,re.I) and not re.search(r'\d\s*[-–]\s*\d',title):
  a=number(matches[0][0])
  if a:o["area_m2"]=a*(10000 if matches[0][1].lower()=="ha" else 1)
 loc=o.get("location") or (desc.split("·")[-1] if desc.startswith("Sprzedaż ·") else title)
 found=[p for p in PLACES if re.search(r'(?<!\w)'+re.escape(p)+r'(?!\w)',loc,re.I)]
 if len(found)==1:o["location"]=found[0]
 elif len(found)>1:o.pop("location",None)
 if not o.get("category"):
  t=title.lower()
  if re.search(r'mieszkan|apartament|kawalerka',t):o["category"]="mieszkania"
  elif re.search(r'\bdom\b|domu\b|bliźniak|szeregówk',t):o["category"]="domy"
  elif re.search(r'działk|grunt',t):o["category"]="dzialki"
 return o

MONTHS={"stycznia":1,"lutego":2,"marca":3,"kwietnia":4,"maja":5,"czerwca":6,"lipca":7,"sierpnia":8,"września":9,"października":10,"listopada":11,"grudnia":12}
def notice_deadline(o):
 text=o.get("title","")+" · "+o.get("description","")
 # Only explicit auction dates, never publication, deposit, or valuation dates.
 m=re.search(r'(?:przetarg(?:i)?\s+w dniu|licytacja\s*[:–-]?)\s*(?:\d{1,2}\s*[-–]\s*)?(\d{1,2})[.](\d{1,2})[.](20\d{2})',text,re.I)
 n=re.search(r'(?:przetarg(?:i)?\s+w dniu|licytacja\s*[:–-]?)\s*(\d{1,2})\s+('+"|".join(MONTHS)+r')\s+(20\d{2})',text,re.I)
 try:
  if m:return datetime(int(m[3]),int(m[2]),int(m[1])).date()
  if n:return datetime(int(n[3]),MONTHS[n[2].lower()],int(n[1])).date()
 except ValueError:pass
 return None

def municipal_bip(url,place,path_pattern):
 try:
  r=requests.get(url,headers=HEAD,timeout=(5,16));r.raise_for_status()
  soup=BeautifulSoup(r.text,"html.parser")
  seen=set()
  for a in soup.select("a[href]"):
   title=" ".join(a.stripped_strings)
   if len(title)<25 or not re.search(r'sprzeda[żz]|zbyci',title,re.I) or not re.search(r'nieruchom|działk|grunt|lokal',title,re.I):continue
   if re.search(r'wynik|odwoł|unieważ|rozstrzyg|najemc|bezprzetarg|dzierżaw|informacja pozytywna|informacja negatywna',title,re.I):continue
   link=urllib.parse.urljoin(url,a["href"])
   if urllib.parse.urlsplit(link).hostname!=urllib.parse.urlsplit(url).hostname or not re.search(path_pattern,link) or link in seen:continue
   seen.add(link)
   o={"title":title[:240],"url":link,"description":"Oficjalny BIP — dokument sprzedaży; termin i aktualność sprawdź u źródła.","query":"BIP — sprzedaż nieruchomości","source":"BIP "+place,"location":place,"verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
   deadline=notice_deadline(o)
   if deadline and deadline<datetime.now(timezone.utc).date():continue
   yield o
 except requests.RequestException as exc:SOURCE_ERRORS.append("BIP "+place+": "+str(exc)[:85])
def bip_czestochowa():
 return municipal_bip("https://bip.czestochowa.pl/artykuly/71547/sprzedaz-nieruchomosci-i-lokali","Częstochowa",r'/artykul/')
def bip_lubliniec():
 return municipal_bip("https://lubliniec.bip.info.pl/index,idmp,93,r,r","Lubliniec",r'/dokument(?:[.,?]|/)')

def rate_opportunities(offers,now):
 """Transparent screening signal, not market valuation or profit forecast."""
 for o in offers:
  o.pop("opportunity",None)
  if o.get("archived"):continue
  t=o.get("title","")+" "+o.get("description","")
  risks=[]
  for pattern,label in [(r'\budzia[łl]|\bwsp[oó][łl]w[łl]as','Udział / współwłasność'),(r'\bdo (?:generalnego )?remontu|\bdo rozbi[oó]rki','Możliwe nakłady remontowe'),(r'\bzaj[eę]t[ay]\b|\blokatorem\b|\bzamieszka[łl]|\bs[łl]u[żz]ebno[śs]','Sprawdź zajęcie lub prawa osób trzecich'),(r'\bROD\b|\b(?:dzia[łl]ka|ogr[oó]d) rekreacyjna\b','Sprawdź przedmiot prawa (np. ROD)'),(r'\bprojekt\b|\bw budowie\b|\bdeweloper','Sprawdź etap inwestycji i zakres ceny')]:
   if re.search(pattern,t,re.I):risks.append(label)
  op={"score":None,"basis":"insufficient","confidence":"brak danych","reasons":[],"checks":risks+["Potwierdź aktualność, stan prawny i techniczny u źródła."]}
  if o.get("duplicate_group"):op["checks"].append("Możliwe powtórzenie ogłoszenia na innym portalu.")
  p=o.get("price_pln")
  rel=o.get("relative_price_pct")
  n=o.get("comparable_count",0)
  h=o.get("price_history",[])
  drop=None
  if p and len(h)>1 and h[-1].get("price_pln")==p and h[-2].get("price_pln",0)>p:
   drop=round(100*(1-p/h[-2]["price_pln"]),1)
   op["reasons"].append(f"Spadek ceny ofertowej o {drop:g}% względem poprzedniej obserwacji.")
  if o.get("price_kind")=="starting" and p:
   match=re.search(r'(?:suma oszacowania|oszacowanie|wartość oszacowania|wartość szacunkowa)\s*[:–-]?\s*('+NUM+r')\s*zł(?!\s*/)',t,re.I)
   estimate=number(match.group(1)) if match else None
   if estimate and estimate>=p:
    discount=round(100*(1-p/estimate),1)
    op.update({"score":round(min(100,max(0,50+discount*1.25))),"basis":"auction","confidence":"ograniczona","reference_price_pln":estimate})
    op["reasons"].append(f"Cena wywoławcza {discount:g}% poniżej oszacowania (nie ceny rynkowej).")
    op["checks"].append("Cena końcowa może wzrosnąć; sprawdź datę operatu, wadium i warunki licytacji.")
  elif o.get("price_kind")=="asking" and isinstance(rel,(int,float)) and n>=5 and p and o.get("area_m2") and not risks:
   op.update({"score":round(min(100,max(0,50-rel*1.25))),"basis":"comparable","confidence":"umiarkowana" if n>=10 else "ograniczona"})
   op["reasons"].append("Grupa porównawcza: "+o.get("comparable_basis","podobne oferty")+".")
   op["reasons"].append(f"Cena za m² {'poniżej' if rel<0 else 'powyżej'} mediany o {abs(rel):g}% (n={n}, ceny ofertowe).")
   op["checks"].append("Brak pełnej korekty za stan, standard, mikrolokalizację i warunki sprzedaży.")
  elif o.get("price_kind")=="asking" and drop is not None:
   op["basis"]="price_drop";op["confidence"]="sygnał zmiany ceny"
   op["reasons"].append("Brak podstaw do oceny ceny względem rynku.")
  if op["basis"]=="insufficient":op["reasons"].append("Za mało porównywalnych danych do punktowej oceny.")
  o["opportunity"]=op

def comparables(offers):
 groups={}
 for o in offers:
  o.pop("relative_price_pct",None);o.pop("comparable_count",None);o.pop("comparable_basis",None)
  if o.get("archived") or o.get("price_kind")!="asking" or not o.get("location") or not o.get("price_pln") or not o.get("area_m2"):continue
  t=o.get("title","")+" "+o.get("description","")
  if re.search(r'udział|\bpokój\b|licytac|przetarg|syndyk|\bprojekt\b|w budowie|deweloper|\bdo remontu\b|\bROD\b|\blokatorem\b|do rozbiórki|służebnoś',t,re.I):continue
  category=o.get("category")
  if category=="mieszkania":basis="mieszkania"
  elif category=="dzialki" and re.search(r'\bbudowlan\w*',o.get("title",""),re.I) and not re.search(r'\broln\w*|\bleśn\w*|\brekreacyjn\w*|\binwestycyjn\w*|\busługow\w*|\bprzemysłow\w*',t,re.I):basis="działki budowlane"
  else:continue
  key=(o["location"],basis)
  if o.get("duplicate_group") and any(x.get("duplicate_group")==o["duplicate_group"] for x in groups.get(key,[])):continue
  groups.setdefault(key,[]).append(o)
 for key,group in groups.items():
  for o in group:
   peers=[x["price_pln"]/x["area_m2"] for x in group if x is not o and .75*o["area_m2"]<=x["area_m2"]<=1.25*o["area_m2"]]
   if len(peers)>=5:
    o["relative_price_pct"]=round(100*((o["price_pln"]/o["area_m2"])/median(peers)-1),1)
    o["comparable_count"]=len(peers)
    o["comparable_basis"]=key[1]

def public_bip_wreczyca():
 url="https://www.bip.wreczyca-wielka.akcessnet.net/index.php?id=227&idg=5&x=4&y=4"
 try:
  r=requests.get(url,headers=HEAD,timeout=(5,16));r.raise_for_status()
  soup=BeautifulSoup(r.text,"html.parser")
  seen=set()
  for a in soup.select("a[href]"):
   title=" ".join(a.stripped_strings)
   if len(title)<25 or not re.search(r'sprzeda[żz]|zbyci',title,re.I) or not re.search(r'nieruchom|działk|grunt|lokal',title,re.I):continue
   if re.search(r'wynik|odwoł|unieważ|najem|dzierżaw',title,re.I):continue
   link=urllib.parse.urljoin(url,a["href"])
   if urllib.parse.urlsplit(link).hostname not in ("www.bip.wreczyca-wielka.akcessnet.net","bip.wreczyca-wielka.akcessnet.net") or link==url or link in seen:continue
   seen.add(link)
   yield {"title":title[:180],"url":link,"description":"Oficjalny BIP Wręczycy Wielkiej — termin i aktualność do sprawdzenia w dokumencie.","query":"BIP — sprzedaż nieruchomości","source":"BIP Wręczyca Wielka","location":"Wręczyca Wielka","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
 except requests.RequestException as exc:
  SOURCE_ERRORS.append("BIP Wręczyca Wielka: "+str(exc)[:85])

def get_items(url):
 r=requests.get(url,headers=HEAD,timeout=(5,12))
 r.raise_for_status()
 root=ET.fromstring(r.content)
 for item in root.findall(".//item"):
  title=" ".join((item.findtext("title") or "").split())
  summary=re.sub(r"<[^>]+>"," ",item.findtext("description") or "")
  summary=" ".join(summary.split())[:500]
  link=(item.findtext("link") or "").strip()
  if title and link.startswith("https://") and TRUSTED.search(urllib.parse.urlparse(link).netloc) and PROPERTY.search(title+" "+summary) and LOCAL.search(title+" "+summary+" "+urllib.parse.unquote(link)):
   yield {"title":title[:180],"url":link,"description":"Trop z wyszukiwarki — wymaga sprawdzenia u źródła. "+summary[:250],"query":"Automatyczne wyszukiwanie — wymaga weryfikacji","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
def search(q):
 encoded=urllib.parse.quote(q)
 for url in ["https://www.bing.com/search?format=rss&q="+encoded, "https://news.google.com/rss/search?"+urllib.parse.urlencode({"q":q,"hl":"pl","gl":"PL","ceid":"PL:pl"})]:
  try:
   items=list(get_items(url))
   if items: return items
  except (requests.RequestException, ET.ParseError) as e: print("source unavailable",type(e).__name__,file=sys.stderr)
 return []
def official_notices():
 """Read public cards from the National Bailiffs Council website, no paywall."""
 for kind in ["obwieszczenia-o-licytacji","obwieszczenia-o-terminie-opisu-i-oszacowania"]:
  url="https://licytacje.komornik.pl/wyszukiwarka/"+kind
  try:
   r=requests.get(url,headers=HEAD,timeout=(5,18))
   if r.status_code==404: r=requests.get(url+"?page=1",headers=HEAD,timeout=(5,18))
   r.raise_for_status()
   soup=BeautifulSoup(r.text,"html.parser")
   for a in soup.select("a.notice[href]"):
    title=" ".join(a.stripped_strings)
    link=a.get("href","")
    if not link.startswith("https://licytacje.komornik.pl/"): continue
    if not LOCAL.search(title): continue
    stage="Licytacja" if kind=="obwieszczenia-o-licytacji" else "Opis i oszacowanie (przed licytacją)"
    yield {"title":stage+" — "+title[:150],"url":link,"description":"Oficjalny portal komorniczy. "+title[:350],"query":"Komornik — oficjalne obwieszczenie","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
  except requests.RequestException as exc:
   SOURCE_ERRORS.append("Portal komorniczy: "+str(exc)[:90])
   print("official source error",str(exc)[:120],file=sys.stderr)

def bailiff_office():
 """Official local bailiff's public auction list; excludes cars and finished sales."""
 url="https://www.czestochowa-komornik.com.pl/licytacje/"
 try:
  r=requests.get(url,headers=HEAD,timeout=(5,18));r.raise_for_status()
  soup=BeautifulSoup(r.text,"html.parser")
  for card in soup.select("article.b-auctions__item"):
   if card.get("data-type")!="nieruchomosc" or card.get("data-status")!="active": continue
   a=card.select_one('a[href*="licytacje.komornik.pl/licytacje/"]')
   if not a: continue
   title=" ".join(card.select_one(".b-auctions__title").stripped_strings) if card.select_one(".b-auctions__title") else ""
   if not title: title="Nieruchomość — licytacja komornicza"
   details=" ".join(card.stripped_strings)
   yield {"title":title[:180],"url":a["href"],"description":"Komornik Częstochowa · "+details[:380],"query":"Licytacja — kancelaria komornicza Częstochowa","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
 except requests.RequestException as exc:
  SOURCE_ERRORS.append("Kancelaria: "+str(exc)[:90])
  print("bailiff office error",str(exc)[:120],file=sys.stderr)

def posrednik_listings():
 """Public sale cards from Pośrednik Częstochowa, not rental or swaps."""
 url="https://posrednik.pl/nieruchomosci?sort=newest"
 try:
  r=requests.get(url,headers=HEAD,timeout=(5,18));r.raise_for_status()
  soup=BeautifulSoup(r.text,"html.parser")
  for card in soup.select("article.listing"):
   category=card.select_one(".listing-category-line")
   if not category or "Sprzedaż" not in category.get_text(" ",strip=True): continue
   a=card.select_one("a.listing-body-link[href]")
   title=card.select_one(".listing-title")
   price=card.select_one(".listing-price")
   meta=card.select_one(".listing-meta")
   if not a or not title: continue
   location=meta.get_text(" ",strip=True) if meta else ""
   if not LOCAL.search(location+" "+title.get_text(" ",strip=True)): continue
   if re.search(r"radomsko|zawiercie|katowice|sosnowiec|gliwice",location,re.I): continue
   link=urllib.parse.urljoin(url,a["href"])
   desc="Sprzedaż · "+(price.get_text(" ",strip=True) if price else "cena niepodana")+" · "+location
   yield {"title":title.get_text(" ",strip=True)[:180],"url":link,"description":desc[:380],"query":"Pośrednik — ogłoszenie sprzedaży","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
 except requests.RequestException as exc:
  SOURCE_ERRORS.append("Pośrednik: "+str(exc)[:90])
  print("posrednik error",str(exc)[:120],file=sys.stderr)

def otodom_listings():
 """Public Otodom sale results; no results reported if access is blocked."""
 urls=[
  "https://www.otodom.pl/pl/wyniki/sprzedaz/mieszkanie/slaskie/czestochowa/czestochowa/czestochowa",
  "https://www.otodom.pl/pl/wyniki/sprzedaz/dom/slaskie/czestochowa/czestochowa/czestochowa",
  "https://www.otodom.pl/pl/wyniki/sprzedaz/dzialka/slaskie/czestochowa/czestochowa/czestochowa",
 ]
 seen=set()
 for url in urls:
  try:
   r=requests.get(url,headers={**HEAD,"Accept-Language":"pl-PL,pl;q=0.9"},timeout=(5,18));r.raise_for_status()
   soup=BeautifulSoup(r.text,"html.parser")
   for a in soup.select('a[href*="/pl/oferta/"]'):
    link=urllib.parse.urljoin("https://www.otodom.pl",a.get("href","")).split("?")[0]
    if link in seen or not re.match(r"^https://www\.otodom\.pl/pl/oferta/[^/?#]+-ID[a-zA-Z0-9]+$",link): continue
    seen.add(link)
    title=" ".join(a.stripped_strings)
    if len(title)<8:
     img=a.select_one("img[alt]")
     title=img.get("alt","") if img else ""
    if len(title)<8: continue
    card=a.find_parent("article") or a.parent
    details=" ".join(card.stripped_strings)[:500] if card else title
    if not LOCAL.search(details): continue
    yield {"title":title[:180],"url":link,"description":"Otodom · oferta sprzedaży · "+details[:300],"query":"Otodom — ogłoszenie sprzedaży","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
  except requests.RequestException as exc:
   SOURCE_ERRORS.append("Otodom: "+str(exc)[:90])
   print("otodom unavailable",str(exc)[:140],file=sys.stderr)


def olx_listings():
 """Collect public sale cards from OLX (no account, captcha bypass or paid content).
 Each card must contain a direct OLX sale URL and a matching locality.
 """
 places=("blachownia","czestochowa","klobuck","konopiska","lubliniec","myszkow")
 kinds=("mieszkania","domy","dzialki")
 for place in places:
  for kind in kinds:
   url=f"https://www.olx.pl/nieruchomosci/{kind}/sprzedaz/{place}/"
   try:
    r=requests.get(url,headers={**HEAD,"Accept-Language":"pl-PL,pl;q=0.9"},timeout=(5,16))
    if getattr(r,"status_code",200) in (401,403,429):
     SOURCE_ERRORS.append("OLX: HTTP "+str(r.status_code)+" — automatyczny dostęp zablokowany")
     print("OLX access blocked: HTTP",r.status_code,file=sys.stderr)
     return
    r.raise_for_status()
    soup=BeautifulSoup(r.text,"html.parser")
    cards=soup.select('[data-cy="l-card"]')
    if not cards: print("OLX no public cards:",kind,place,file=sys.stderr)
    for card in cards:
     a=card.select_one('a[data-testid="card-title-link"]')
     if not a: continue
     link=urllib.parse.urljoin("https://www.olx.pl/",a.get("href",""))
     parts=urllib.parse.urlsplit(link)
     if parts.hostname not in ("www.olx.pl","olx.pl") or not parts.path.startswith("/d/oferta/") or not parts.path.endswith(".html"): continue
     link=urllib.parse.urlunsplit(("https","www.olx.pl",parts.path,"",""))
     title=" ".join((a.get("aria-label") or a.get_text(" ",strip=True)).split())
     loc_el=card.select_one('[data-testid="location-date"]')
     location=loc_el.get_text(" ",strip=True) if loc_el else ""
     if not title or not LOCAL.search(location): continue
     price_el=card.select_one('[data-testid="ad-price"]')
     price=price_el.get_text(" ",strip=True) if price_el else "cena do sprawdzenia"
     yield {"title":title[:180],"url":link,"description":f"Sprzedaż · {price} · {location}"[:380],
            "query":"OLX — ogłoszenie sprzedaży","source":"OLX","category":kind,
            "verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
   except requests.RequestException as exc:
    SOURCE_ERRORS.append("OLX: "+str(exc).split("for url:")[0][:70])
    print("OLX source unavailable:",kind,place,str(exc)[:110],file=sys.stderr)
   time.sleep(0.35)


def bip_blachownia():
 """Watch official municipal property-sale notices; skip results and rentals."""
 url="https://blachownia.bip.net.pl/kategorie/175-przetargi-na-zbycie-nieruchomosci-stanowiacych-wlasnosc-gminy-blachownia"
 try:
  r=requests.get(url,headers=HEAD,timeout=(5,16));r.raise_for_status()
  soup=BeautifulSoup(r.text,"html.parser")
  for li in soup.select("li"):
   a=li.select_one('a[href*="/artykuly/"]')
   if not a: continue
   title=" ".join(a.stripped_strings)
   low=title.lower()
   if not re.search(r"przetarg|sprzeda[żz]|zbyci",low): continue
   if re.search(r"wynik|negatywn|najem|dzier[żz]aw|u[żz]yczen|bezprzetarg",low): continue
   stamp=re.search(r"Opublikowano:\s*(20\d{2}-\d\d-\d\d)",li.get_text(" ",strip=True))
   published=stamp.group(1) if stamp else None
   if published:
    try:
     if datetime.fromisoformat(published).replace(tzinfo=timezone.utc)<datetime.now(timezone.utc)-timedelta(days=45): continue
    except ValueError: continue
   link=urllib.parse.urljoin(url,a.get("href",""))
   if urllib.parse.urlsplit(link).hostname!="blachownia.bip.net.pl":continue
   yield {"title":title[:180],"url":link,"description":"Oficjalny BIP Blachowni · sprzedaż nieruchomości · publikacja "+(published or "data nieznana"),
          "query":"BIP Blachownia — ogłoszenie przetargowe","source":"BIP Blachownia","verified_at":None,
          "discovered_at":datetime.now(timezone.utc).isoformat()}
 except requests.RequestException as exc:
  SOURCE_ERRORS.append("BIP Blachownia: "+str(exc)[:90])
  print("BIP Blachownia unavailable",str(exc)[:110],file=sys.stderr)


def gratka_listings():
 """Read sale cards with canonical source links from public Gratka category pages."""
 for place in ("blachownia","czestochowa","klobuck","konopiska","lubliniec","myszkow"):
  url="https://gratka.pl/nieruchomosci/"+place
  try:
   r=requests.get(url,headers={**HEAD,"Accept-Language":"pl-PL,pl;q=0.9"},timeout=(5,16))
   if getattr(r,"status_code",200) in (401,403,429):
    SOURCE_ERRORS.append("Gratka: HTTP "+str(r.status_code))
    return
   r.raise_for_status()
   soup=BeautifulSoup(r.text,"html.parser")
   for card in soup.select('[data-cy="card"]'):
    link_el=card.select_one("a.property-card__link[href]")
    title_el=card.select_one('[data-cy="propertyCardTitle"]')
    location_el=card.select_one('[data-cy="propertyCardLocation"]')
    price_el=card.select_one('[data-cy="propertyCardPrice"]')
    if not link_el or not title_el or not location_el: continue
    link=urllib.parse.urljoin(url,link_el.get("href","")).split("?")[0]
    parsed=urllib.parse.urlsplit(link)
    if parsed.hostname not in ("gratka.pl","www.gratka.pl") or not parsed.path.startswith("/nieruchomosci/") or "/oi/" not in parsed.path:continue
    title=title_el.get_text(" ",strip=True)
    location=location_el.get_text(" ",strip=True)
    if not title or not LOCAL.search(location): continue
    price=price_el.get_text(" ",strip=True) if price_el else "cena do sprawdzenia"
    slug=parsed.path.lower()
    category="mieszkania" if "mieszkanie-" in slug else "domy" if "dom-" in slug else "dzialki" if "dzialka-" in slug else ""
    yield {"title":title[:180],"url":link,"description":("Sprzedaż · "+price+" · "+location)[:380],
           "query":"Gratka — ogłoszenie sprzedaży","source":"Gratka","category":category,
           "verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
  except requests.RequestException as exc:
   SOURCE_ERRORS.append("Gratka: "+str(exc)[:85])
   print("Gratka unavailable",place,str(exc)[:110],file=sys.stderr)
  time.sleep(0.3)

def main():
 data=json.loads(OUT.read_text(encoding="utf-8"))
 now=datetime.now(timezone.utc)
 original=data.get("offers",[])
 offers={o["url"]:o for o in original if o.get("url") and (o.get("verified_at") or o.get("discovered_at")) and not ("/hpr/pl/oferta/" in o["url"])}
 discovered=0; worked=0
 source_diagnostics={}
 source_counts={"komornik_portal":0,"kancelaria_czestochowa":0,"posrednik":0,"otodom":0,"olx":0,"bip_blachownia":0,"gratka":0,"bip_wreczyca":0,"bip_czestochowa":0,"bip_lubliniec":0,"bip_klobuck":0}
 for name,fn in [("komornik_portal",official_notices),("kancelaria_czestochowa",bailiff_office),("posrednik",posrednik_listings),("otodom",otodom_listings),("olx",olx_listings),("bip_blachownia",bip_blachownia),("gratka",gratka_listings),("bip_wreczyca",public_bip_wreczyca),("bip_czestochowa",bip_czestochowa),("bip_lubliniec",bip_lubliniec),("bip_klobuck",bip_klobuck)]:
  errors_before=len(SOURCE_ERRORS)
  try:hits=list(fn())
  except Exception as exc:
   SOURCE_ERRORS.append(name+": "+type(exc).__name__);hits=[]
  hits=list({o["url"]:o for o in hits if o.get("url")}.values())
  source_counts[name]=len(hits)
  errors=SOURCE_ERRORS[errors_before:]
  source_diagnostics[name]={"count":len(hits),"status":"partial" if hits and errors else "error" if errors else "hits" if hits else "empty","errors":errors[:8]}
  for o in hits:
   if o["url"] not in offers: offers[o["url"]]=o; discovered+=1
   else:
    enrich(offers[o["url"]],now)
    offers[o["url"]].update({k:v for k,v in o.items() if k not in ("verified_at","discovered_at")})
   offers[o["url"]]["last_seen_at"]=now.isoformat()
   enrich(offers[o["url"]],now)
 for q in QUERIES:
  hits=search(q)
  if hits: worked+=1
  for o in hits:
   if o["url"] not in offers:
    offers[o["url"]]=o
    discovered+=1
   else:
    offers[o["url"]]["last_seen_at"]=now.isoformat()
  time.sleep(0.4)
 # Preserve history, flag old leads without claiming they are sold.
 final=[]
 for o in offers.values():
  enrich(o,now)
  stamp=o.get("last_seen_at") or o.get("discovered_at") or o.get("verified_at")
  try:
   dt=datetime.fromisoformat(stamp)
   if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
   age=(now-dt).days
  except (ValueError,TypeError):age=999
  deadline=notice_deadline(o)
  if deadline:o["deadline"]=deadline.isoformat()
  o["archived"]=(deadline<now.date()) if deadline else age>=14
  if age<180 or o.get("verified_at"):final.append(o)
 final.sort(key=lambda x:(not x.get("archived"),x.get("last_seen_at") or x.get("discovered_at") or x.get("verified_at") or ""),reverse=True)
 final=final[:2000]
 geo=locality_data(data.get("geography"),now)
 for o in final:
  o.pop("geo",None)
  if o.get("location") in geo.get("places",{}):o["geo"]={**geo["places"][o["location"]],"precision":"locality"}
 mark_duplicates(final)
 comparables(final)
 rate_opportunities(final,now)
 data["geography"]=geo
 data.update({"updated_at":now.isoformat(),"offers":final,"status":f"Bezpośrednie źródła: komornik {source_counts['komornik_portal']}, kancelaria {source_counts['kancelaria_czestochowa']}, Pośrednik {source_counts['posrednik']}. Wyszukiwarki RSS z trafieniami: {worked}/{len(QUERIES)}. Otodom: {source_counts['otodom']}, OLX: {source_counts['olx']}, BIP: {source_counts['bip_blachownia']}, Gratka: {source_counts['gratka']}. Nowych: {discovered}. Weryfikuj u źródła.","source_health":{"diagnostics":source_diagnostics,"queries":len(QUERIES),"responding":worked,"new":discovered,"direct_sources":source_counts,"scan_completed_at":now.isoformat(),"source_errors":sorted(set(SOURCE_ERRORS))[:12]}})
 OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(data["status"],"Total",len(final))
if __name__=="__main__":main()
