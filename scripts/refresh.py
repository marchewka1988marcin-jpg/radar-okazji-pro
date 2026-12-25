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
import argparse, threading
from concurrent.futures import ThreadPoolExecutor
import requests
from bs4 import BeautifulSoup
try:
 from scripts import document_analysis as docs
 from scripts import source_verification as extra
except ModuleNotFoundError:
 import document_analysis as docs
 import source_verification as extra

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from radius_policy import eligible, exact
from scripts import institutions as inst
from scripts import public_assets
from market_history import update_history, detached_checks
from offer_values import recover, area_from_text, extract_price, kind as area_kind, card_area, area_label, single

OUT=Path("data/verified.json")
PLACES=["Blachownia","Częstochowa","Kłobuck","Konopiska","Wręczyca Wielka","Poczesna","Myszków","Olsztyn śląskie","Kłomnice","Koniecpol","Herby","Lubliniec","Koziegłowy","Poraj","Mstów","Janów częstochowski","Przyrów","Rędziny","Kamienica Polska"]
PRIORITY_PLACES=["Łojki","Brzózka","Wyrazów","Cisie","Gać","Druga Gać","Konradów","Kolonia Łojki","Stara Gorzelnia","Nowa Gorzelnia","Gorzelnia","Pietrzaki","Ostrowy","Ottonów","Trzepizury","Błaszczyki","Malice","Aleksandria","Aleksandria Pierwsza","Aleksandria Druga","Rększowice","Hutki","Kopalnia","Korzonek","Łaziec","Wąsosz","Wygoda","Walaszczyki","Herby","Kochanowice","Kochcice","Jawornica","Lubecko","Lisów","Olszyna","Kalina","Chwostek","Mochala","Tanina","Hadra","Boronów","Cieszowa","Droniowice","Harbułtowice","Koszęcin","Sadów","Strzebiń","Borowe","Długi Kąt","Kalej","Szarlejka","Pierzchno","Truskolasy","Kuleje","Grodzisko","Golce","Biała","Kamyk","Libidza","Miedźno","Opatów","Panki","Przystajń","Krzepice","Lipie","Popów","Starcza","Wrzosowa","Huta Stara A","Huta Stara B","Brzeziny Nowe","Słowik","Korwinów","Nierada","Wanaty","Rudnik Wielki","Rędziny","Rudniki","Mykanów","Kruszyna","Żarki","Żarki-Letnisko","Olsztyn","Dobrodzień","Pawonków","Ciasna","Woźniki","Olesno","Gorzów Śląski","Pajęczno","Radomsko","Zawiercie","Kalety","Tworóg","Tarnowskie Góry"]
PLACES=list(dict.fromkeys(PLACES+PRIORITY_PLACES))
# Distinct source spellings, including cadastral and colloquial names.
ALIASES={"Aleksandria I":"Aleksandria Pierwsza","Aleksandria 1":"Aleksandria Pierwsza","Aleksandria-Pierwsza":"Aleksandria Pierwsza","Aleksandria II":"Aleksandria Druga","Aleksandria 2":"Aleksandria Druga","Aleksandria-Druga":"Aleksandria Druga","Kol. Łojki":"Kolonia Łojki","Olsztyn śląskie":"Olsztyn","Janów częstochowski":"Janów","Łojkach":"Łojki","Wyrazowie":"Wyrazów","Cisiu":"Cisie","Herbach":"Herby","Kochanowicach":"Kochanowice","Rększowicach":"Rększowice","Hutkach":"Hutki","Aleksandrii":"Aleksandria","Blachowni":"Blachownia","Konopiskach":"Konopiska","Brzózce":"Brzózka","Gaci":"Gać","Częstochowie":"Częstochowa","Kłobucku":"Kłobuck","Lublińcu":"Lubliniec","Myszkowie":"Myszków","Wręczycy Wielkiej":"Wręczyca Wielka","Boronowie":"Boronów","Kochcicach":"Kochcice","Konradowie":"Konradów","Kopalni":"Kopalnia","Łaźcu":"Łaziec","Jawornicy":"Jawornica","Lisowie":"Lisów","Pietrzakach":"Pietrzaki","Olszynie":"Olszyna","Chwostku":"Chwostek","Kochcicach":"Kochcice","Mochali":"Mochala","Mochale":"Mochala"}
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
_SOURCE_LOCAL=threading.local()
def record_error(message):
 getattr(_SOURCE_LOCAL,"errors",SOURCE_ERRORS).append(message)

def run_source_group(group):
 results=[]
 for name,fn in group:
  started=time.monotonic();_SOURCE_LOCAL.errors=[]
  try:hits=list(fn())
  except Exception as exc:
   record_error(name+": "+type(exc).__name__);hits=[]
  errors=list(_SOURCE_LOCAL.errors);del _SOURCE_LOCAL.errors
  results.append((name,list({o["url"]:o for o in hits if o.get("url")}.values()),errors,round(time.monotonic()-started,1)))
 return results

def collect_groups(groups):
 if not groups:return []
 with ThreadPoolExecutor(max_workers=min(4,len(groups))) as pool:
  return [item for group in pool.map(run_source_group,groups) for item in group]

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
  if old.get("schema")==3 and old.get("national_matches") and old.get("places") and datetime.fromisoformat(old.get("updated_at",""))>now-timedelta(days=30):return old
 except (ValueError,TypeError):pass
 try:
  r=requests.get(GEO_URL,headers=HEAD,timeout=(5,25));r.raise_for_status()
  if len(r.content)>40*1024*1024:raise ValueError("GeoNames archive too large")
  # Origin already independently identified in earlier GeoNames scan.
  origin=None;rows=[]
  with ZipFile(BytesIO(r.content)) as z:
   if z.getinfo("PL.txt").file_size>200*1024*1024:raise ValueError("GeoNames data too large")
   with z.open("PL.txt") as stream:
    for row in stream:
     x=row.decode("utf-8").rstrip("\n").split("\t")
     if len(x)<15 or x[6]!="P":continue
     xy=(float(x[4]),float(x[5]))
     if x[0]=="3103274":origin=xy
     # Nationwide records distinguish same-name settlements outside the circle.
     rows.append((x[1],xy,x[10],x[11],x[7]))
  if origin is None:raise ValueError("GeoNames origin missing")
  candidates={}
  for name,xy,region,district,feature in rows:
   dist=distance_km(origin,xy)
   if dist>100:continue
   candidates.setdefault(norm(name),[]).append((name,xy,dist,region,district,feature))
  national_keys={exact(name) for name,xy,region,district,feature in rows if distance_km(origin,xy)<=100}
  national={}
  for name,xy,region,district,feature in rows:
   key=exact(name)
   if key not in national_keys:continue
   national.setdefault(key,[]).append({"lat":xy[0],"lon":xy[1],"distance_km":round(distance_km(origin,xy),2),"admin1":region,"admin2":district})
  places={"Blachownia":{"lat":origin[0],"lon":origin[1],"distance_km":0}}
  ambiguous=[]
  preferred={norm(p):p for p in PLACES}
  for key,records in candidates.items():
   records.sort(key=lambda r:r[2])
   name,xy,dist,region,district,feature=records[0]
   # Do not silently assign one of two same-name towns. Explicitly named local
   # priority villages may use the unique nearby record within 20 km.
   competing=[v for v in records[1:] if distance_km(xy,v[1])>2]
   if competing and not (key in preferred and dist<=20 and all(v[2]>35 for v in competing)):
    ambiguous.append(preferred.get(key,name));continue
   name=preferred.get(key,name)
   places[name]={"lat":xy[0],"lon":xy[1],"distance_km":round(dist,1),"admin1":region,"admin2":district}
  if len(places)<100:raise ValueError("insufficient locality records")
  return {"schema":3,"updated_at":now.isoformat(),"source":"GeoNames — CC BY 4.0","places":places,"national_matches":national,"ambiguous":sorted(ambiguous),"radius_km":50}
 except Exception as exc:
  record_error("GeoNames: "+str(exc)[:100]);return old

NAME_INDEX={}
NAME_PATTERN=None
def configure_localities(geo):
 global NAME_INDEX,NAME_PATTERN,LOCAL
 records=geo.get("places",{}) if isinstance(geo,dict) else {}
 # Names of known villages remain searchable even when coordinates are missing.
 names=set(PLACES)|set(records)|set(geo.get("ambiguous",[]))
 NAME_INDEX={norm(p).replace("-"," "):p for p in sorted(names)}
 for alias,canonical in ALIASES.items():NAME_INDEX[norm(alias).replace("-"," ")]=canonical
 pattern="|".join(re.escape(p) for p in sorted(NAME_INDEX,key=len,reverse=True))
 NAME_PATTERN=re.compile(r"(?<![\w])(?:"+pattern+r")(?![\w])",re.I)
 LOCAL=LocalMatcher()

class LocalMatcher:
 def search(self,text):
  return locality_matches(text)

def locality_matches(text,free=False):
 if NAME_PATTERN is None:configure_localities({})
 text=str(text or "")
 normalized=norm(text).replace("-"," ")
 matches=[]
 for m in NAME_PATTERN.finditer(normalized):
  name=NAME_INDEX[m.group()]
  # Avoid dictionary words from generic descriptions: use proper-case or
  # explicit locality syntax in free text, never arbitrary URL substrings.
  if free and m.group() in {"dom","dzialka","mieszkanie","lokal","centrum","las","pole","ogrod","nowa","stara","gora","dol","piaski"}:continue
  if free and not (text[m.start():m.end()][:1].isupper() or re.search(r'(?:miejscowo[śs][ćc]|obr[eę]b|wie[śs]|w|we|gm\.|gmina)\s*[:.]?\s*$',text[:m.start()],re.I)):continue
  if name not in matches:matches.append(name)
 return matches

def resolve_locality(o):
 title=o.get("title","");desc=o.get("description","")
 loc=o.get("location_raw") or (desc.split("·")[-1] if desc.startswith("Sprzedaż ·") else "")
 # For OLX location-date, the first comma-separated component is the place,
 # not the street, county or date. Otodom uses an explicit locality field.
 if loc:
  loc=re.split(r'\s+-\s+|\s+–\s+',loc,maxsplit=1)[0].strip()
  # A conflicting explicit outside locality must not be rescued by title text.
  if re.search(r'Kędzierzyn[- ]Koźle|Wrocław|Warszawa|Kraków|Katowice|Sosnowiec|Gliwice|Łódź|Poznań|Gdańsk',loc,re.I):return None
  first=loc.split(",")[0]
  exact=NAME_INDEX.get(norm(first.strip()).replace("-"," "))
  if exact:
   specific=locality_matches(title,free=True)
   if exact=="Aleksandria":
    variants=[x for x in specific if x in ("Aleksandria Pierwsza","Aleksandria Druga")]
    if len(variants)==1:return variants[0]
   return exact
  # Otodom structured fields often contain street, village, gmina, powiat.
  segments=[x.strip() for x in loc.split(",")]
  found=[NAME_INDEX[norm(x).replace("-"," ")] for x in segments if norm(x).replace("-"," ") in NAME_INDEX]
  if found:return found[0]
  if len(segments)==1:
   found=locality_matches(loc,free=True)
   if len(found)==1 and re.search(r'(?:miejscowość|wieś|obręb|gm\.)\s*[:.]?',loc,re.I):return found[0]
  return None
 found=locality_matches(title,free=True)
 existing=o.get("location")
 if len(found)==1:return found[0]
 if len(found)>1:
  municipalities={"Blachownia","Konopiska","Herby","Kochanowice","Wręczyca Wielka","Częstochowa","Kłobuck","Lubliniec","Poczesna","Boronów"}
  smaller=[x for x in found if x not in municipalities]
  if len(smaller)==1 and re.search(r'gmin[ayieę]|gm\.',title,re.I):return smaller[0]
  return None
 if existing in NAME_INDEX.values() and not str(o.get("source","")).startswith("BIP"):return existing
 return None

configure_localities({})
from property_groups import mark_duplicates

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
 for key in ("price_from_document","area_from_document","document_estimate","document_end_date"):o.pop(key,None)
 m=re.search(r'^Sprzedaż\s*·\s*('+NUM+r')\s*zł(?!\s*/)',desc,re.I)
 start=re.search(r'cena (?:wywoławcza|wywołania)\s*[:–-]?\s*('+NUM+r')\s*zł(?!\s*/)',desc,re.I)
 p=number((start or m).group(1)) if start or m else None
 recovered_price,recovered_kind=extract_price(o)
 if not p or o.get("source")=="Adresowo":p=recovered_price or p
 if p and p>=1000:
  o["price_pln"]=p;o["price_kind"]="starting" if start or recovered_kind=="starting" else "asking"
  h=o.setdefault("price_history",[])
  if not h or h[-1].get("price_pln")!=p:h.append({"at":now.isoformat(),"price_pln":p})
  o["price_history"]=h[-100:]
 else:o.pop("price_pln",None);o.pop("price_kind",None)
 area_title=re.sub(r'\bM[-–]\d+\s+(?=\d)', '', title, flags=re.I)
 area_num=r'(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[,.]\d{1,4})?'
 matches=re.findall(r'('+area_num+r')\s*(m²|m2|ha)(?![\w])',area_title,re.I)
 # A balcony mentioned later is not the measured area; reject only ancillary-area labels immediately before the number.
 o.pop("area_m2",None)
 if len(matches)==1 and not re.search(r'(?:ogrod\w*|ogród\w*|ogródek\w*|taras\w*|balkon\w*|piwnic\w*|garaż\w*|komórk\w*)(?:\s*[:–-])?\s*\d',title,re.I) and not re.search(r'\d\s*[-–]\s*\d',title):
  a=number(matches[0][0])
  if a:o["area_m2"]=a*(10000 if matches[0][1].lower()=="ha" else 1)
 resolved=resolve_locality(o)
 if resolved:o["location"]=resolved
 else:o.pop("location",None)
 if not o.get("category"):
  t=title.lower()
  if re.search(r'mieszkan|apartament|kawalerka',t):o["category"]="mieszkania"
  elif re.search(r'\bdom\b|domu\b|bliźniak|szeregówk',t):o["category"]="domy"
  elif re.search(r'działk|grunt',t):o["category"]="dzialki"
 recover(o)
 docs.apply_fields(o,now)
 inst.apply_fields(o,now)
 return o

MONTHS={"stycznia":1,"lutego":2,"marca":3,"kwietnia":4,"maja":5,"czerwca":6,"lipca":7,"sierpnia":8,"września":9,"października":10,"listopada":11,"grudnia":12}
def notice_deadline(o):
 if o.get("auction_deadline"):
  try:return datetime.fromisoformat(o["auction_deadline"]).date()
  except (ValueError,TypeError):pass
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
 except requests.RequestException as exc:record_error("BIP "+place+": "+str(exc)[:85])
def bip_czestochowa():
 return municipal_bip("https://bip.czestochowa.pl/artykuly/71547/sprzedaz-nieruchomosci-i-lokali","Częstochowa",r'/artykul/')
def bip_herby():
 return municipal_bip("https://herby.bipgmina.pl/wiadomosci/311/sprzedaz","Herby",r"/wiadomosci/311/wiadomosc/\d+")
def bip_kochanowice():
 return municipal_bip("https://bip.kochanowice.pl/wiadomosci/3/lista/przetargi","Kochanowice",r"/wiadomosci/3/wiadomosc/\d+")
def bip_lubliniec():
 return municipal_bip("https://lubliniec.bip.info.pl/index,idmp,93,r,r","Lubliniec",r'/dokument(?:[.,?]|/)')

def rate_opportunities(offers,now):
 """Transparent screening signal, not market valuation or profit forecast."""
 for o in offers:
  o.pop("opportunity",None)
  if o.get("archived") or (o.get("institution") or {}).get("stage") in ("preparing","review","closed"):continue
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
   estimate=number(match.group(1)) if match else o.get("document_estimate")
   if estimate and estimate>=p:
    discount=round(100*(1-p/estimate),1)
    op.update({"score":round(min(100,max(0,50+discount*1.25))),"basis":"auction","confidence":"ograniczona","reference_price_pln":estimate})
    op["reasons"].append(f"Cena wywoławcza {discount:g}% poniżej oszacowania (nie ceny rynkowej).")
    op["checks"].append("Cena końcowa może wzrosnąć; sprawdź datę operatu, wadium i warunki licytacji.")
  elif o.get("price_kind")=="asking" and isinstance(rel,(int,float)) and n>=5 and p and o.get("area_m2") and not risks and not (o.get("quality") or {}).get("blocking"):
   op.update({"score":round(min(100,max(0,50-rel*1.25))),"basis":"comparable","confidence":(o.get("market_comparison") or {}).get("confidence","ograniczona")})
   op["reasons"].append("Grupa porównawcza: "+o.get("comparable_basis","podobne oferty")+".")
   op["reasons"].append(f"Cena za m² {'poniżej' if rel<0 else 'powyżej'} mediany o {abs(rel):g}% (n={n}, ceny ofertowe).")
   op["checks"].append("Brak pełnej korekty za stan, standard, mikrolokalizację i warunki sprzedaży.")
  elif o.get("price_kind")=="asking" and drop is not None:
   op["basis"]="price_drop";op["confidence"]="sygnał zmiany ceny"
   op["reasons"].append("Brak podstaw do oceny ceny względem rynku.")
  if op["basis"]=="insufficient":op["reasons"].append("Za mało porównywalnych danych do punktowej oceny.")
  o["opportunity"]=op

from market_intelligence import comparables, quality_summary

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
  record_error("BIP Wręczyca Wielka: "+str(exc)[:85])

def trusted_search_url(link):
 try:
  parts=urllib.parse.urlsplit(link)
  host=(parts.hostname or "").lower().rstrip(".")
  domains=("olx.pl","otodom.pl","gratka.pl","posrednik.pl","licytacje.komornik.pl","listaprzetargow.pl","licytor.pl","adradar.pl","aukcjeskarbowe.pl","amw.com.pl","powiatklobucki.pl","gminaklobuck.pl","gov.pl","nieruchomosci-online.pl","morizon.pl","adresowo.pl")
  return parts.scheme=="https" and not parts.username and not parts.password and (any(host==d or host.endswith("."+d) for d in domains) or host.startswith("bip.") or ".bip." in host or host.endswith(".bip.net.pl"))
 except ValueError:return False

def get_items(url):
 r=requests.get(url,headers=HEAD,timeout=(5,12))
 r.raise_for_status()
 root=ET.fromstring(r.content)
 for item in root.findall(".//item"):
  title=" ".join((item.findtext("title") or "").split())
  summary=re.sub(r"<[^>]+>"," ",item.findtext("description") or "")
  summary=" ".join(summary.split())[:500]
  link=(item.findtext("link") or "").strip()
  if title and trusted_search_url(link) and PROPERTY.search(title+" "+summary) and locality_matches(title+" "+summary,free=True):
   yield {"title":title[:180],"url":link,"description":"Trop z wyszukiwarki — wymaga sprawdzenia u źródła. "+summary[:250],"query":"Automatyczne wyszukiwanie — wymaga weryfikacji","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
def search(q):
 encoded=urllib.parse.quote(q)
 for url in ["https://www.bing.com/search?format=rss&q="+encoded, "https://news.google.com/rss/search?"+urllib.parse.urlencode({"q":q,"hl":"pl","gl":"PL","ceid":"PL:pl"})]:
  try:
   items=list(get_items(url))
   if items: return items
  except (requests.RequestException, ET.ParseError) as e:
   provider=urllib.parse.urlsplit(url).hostname or "RSS"
   record_error("RSS "+provider+": "+type(e).__name__)
   print("source unavailable",provider,type(e).__name__,file=sys.stderr)
 return []
KRK_BASE="https://licytacje.komornik.pl"
KRK_REGIONS=("śląskie","opolskie","łódzkie")

KRK_COURT="https://licytacje.komornik.pl/wyszukiwarka-licytacji?mainCategory=REAL_ESTATE&regionalCourtId=39f0f786-3140-4c20-b8d1-48cbf4eb4b4f&appealCourtId=0dcbc63a-87e8-48c3-a59c-88c8e51966d6"

def krk_pages(url,selector,max_pages=40):
 """Follow the public search's offset pagination, checking for ignored offsets."""
 if "/wyszukiwarka-licytacji?" not in url:
  yield from krk_browser_pages(url,selector,max_pages)
  return
 seen=set()
 offset=0
 for index in range(max_pages):
  target=url+("&offset="+str(offset) if offset else "")
  try:
   response=requests.get(target,headers=HEAD,timeout=(5,15))
   response.raise_for_status()
   soup=BeautifulSoup(response.text,"html.parser")
   cards=soup.select(selector)
   signature=tuple(a["href"] for a in cards)
   if not signature or signature in seen:raise ValueError("empty or repeated results")
  except (requests.RequestException,ValueError) as exc:
   record_error("KRK offset "+str(offset)+": "+type(exc).__name__)
   yield from krk_browser_pages(target,selector,max_pages-index)
   return
  seen.add(signature)
  yield soup
  nxt=soup.select_one(".v-pagination__next button")
  if not nxt or nxt.has_attr("disabled") or nxt.get("aria-disabled")=="true":return
  offset+=len(cards)
  time.sleep(0.65)
 record_error("KRK: limit stron, niepełne pokrycie")

def krk_browser_pages(url,selector,max_pages=40):
 """Read the actual public pagination UI; never guess internal API or credentials."""
 import os
 if os.environ.get("RADAR_KRK_BROWSER")=="1":
  emitted=False
  try:
   from playwright.sync_api import sync_playwright
   with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    try:
     page=browser.new_page(locale="pl-PL")
     page.route("**/*",lambda route:route.abort() if route.request.resource_type in ("image","font","media") else route.continue_())
     page.goto(url,wait_until="domcontentloaded",timeout=25000)
     page.wait_for_selector(selector,state="attached",timeout=17000)
     def cookies():
      necessary=page.get_by_role("button",name="Zaakceptuj niezbędne",exact=True).first
      if necessary.is_visible():necessary.click(timeout=3500)
     cookies()
     signatures=set()
     for idx in range(max_pages):
      cards=page.locator(selector)
      signature=tuple(cards.evaluate_all("(els) => els.map(a => a.getAttribute('href'))"))
      if not signature or signature in signatures:
       record_error("KRK: powtórzona strona wyników");break
      signatures.add(signature)
      emitted=True
      yield BeautifulSoup(page.content(),"html.parser")
      nxt=page.locator('button[aria-label="Następna strona"], .v-pagination__next button').first
      if not nxt.count() or not nxt.is_enabled():break
      if idx==max_pages-1:
       record_error("KRK: limit stron, niepełne pokrycie");break
      first=signature[0]
      cookies()
      try:nxt.click(timeout=6000)
      except Exception:
       cookies()
       nxt.click(timeout=6000)
      page.wait_for_function("(x) => {const a=document.querySelector(x.selector);return a && a.getAttribute('href') !== x.first}",arg={"selector":selector,"first":first},timeout=15000)
      page.wait_for_timeout(350)
    finally:browser.close()
   return
  except Exception as exc:
   record_error("KRK przeglądarka: "+type(exc).__name__)
   if emitted:return
 # Fallback is deliberately marked incomplete if more pages are visible.
 r=requests.get(url,headers=HEAD,timeout=(5,18));r.raise_for_status()
 soup=BeautifulSoup(r.text,"html.parser")
 nxt=soup.select_one(".v-pagination__next button")
 if nxt is not None and not nxt.has_attr("disabled") and nxt.get("aria-disabled")!="true":
  record_error("KRK: odczyt tylko pierwszej strony (brak przeglądarki)")
 yield soup

def krk_card_location(text):
 """Use the property address on the card, not office/court/title matches."""
 locs=list(re.finditer(r'\b\d{2}-\d{3}\s+(.+?)(?=Termin licytacji|Początek|Zakończenie|Cena wywołania|$)',text,re.I))
 if not locs:return None,""
 raw=locs[-1][1].strip(" ,;.")
 # Strip only explicit cadastral annotations; never choose a nearby name
 # from an arbitrary address or from a street.
 raw=re.split(r'\s*\(|\s*,\s*(?:działk|obręb)|\s+nr\s+działk',raw,maxsplit=1,flags=re.I)[0].strip(" ,;.")
 return NAME_INDEX.get(norm(raw).replace("-"," ")),raw

def krk_document_location(analysis):
 """Only explicitly labelled, unique, text-based property localities."""
 raw=docs.trusted_value(analysis,"property_locality")
 if not raw:return None
 return NAME_INDEX.get(norm(raw).replace("-"," "))

def krk_scan(kind="auctions"):
 is_auction=kind=="auctions"
 base=KRK_BASE+("/wyszukiwarka-licytacji" if is_auction else "/wyszukiwarka/"+kind)
 selector='a[href*="/licytacje/"]' if is_auction else 'a[href*="/wyszukiwarka/'+kind+'/"]'
 seen=set()
 pending=[]
 searches=[("SO Częstochowa",KRK_COURT)] if is_auction else []
 for province in KRK_REGIONS:
  url=base+"?"+urllib.parse.urlencode({"mainCategory":"REAL_ESTATE","province":province})
  searches.append((province,url))
 for province,url in searches:
  count=0
  try:
   for soup in krk_pages(url,selector):
    for a in soup.select(selector):
     link=urllib.parse.urljoin(base,a["href"])
     pattern=r'/licytacje/\d+/' if is_auction else r'/wyszukiwarka/'+re.escape(kind)+r'/\d+/'
     if urllib.parse.urlsplit(link).hostname!="licytacje.komornik.pl" or not re.search(pattern,link):continue
     text=" ".join(a.stripped_strings)
     if is_auction and "Cena wywołania" not in text:continue
     if not is_auction and not re.search(r'nieruchom',text,re.I):continue
     count+=1
     if link in seen:continue
     # Verify the province actually displayed on the card, even when a server
     # ignores the query on the notices search.
     region_matches=list(re.finditer(r'(?<![\w-])('+"|".join(re.escape(p) for p in KRK_REGIONS)+r')(?![\w-])',text,re.I))
     if not region_matches:continue
     displayed=region_matches[-1][0].lower()
     if url!=KRK_COURT and displayed!=province:continue
     seen.add(link)
     place,raw=krk_card_location(text)
     finish=re.search(r'(?:Zakończenie|Termin licytacji)\s*:\s*(\d{1,2}\.\d{1,2}\.20\d{2})',text)
     begin=re.search(r'Początek\s*:\s*(\d{1,2}\.\d{1,2}\.20\d{2})',text)
     def iso(m):
      try:return datetime.strptime(m[1],"%d.%m.%Y").date().isoformat() if m else None
      except ValueError:return None
     deadline=iso(finish)
     if deadline and deadline<datetime.now(timezone.utc).date().isoformat():continue
     desc=text.replace("Cena wywołania","Cena wywoławcza")
     pos=desc.find("Cena wywoławcza")
     stage="Licytacja nieruchomości" if is_auction or kind=="obwieszczenia-o-licytacji" else "Opis i oszacowanie (przed licytacją)"
     # Retain original card text for category, share and area detection.
     category=next((v for k,v in (("mieszkania","mieszkania"),("domy","domy"),("grunty","dzialki"),("lokale użytkowe","lokale")) if re.search(r'\b'+k+r'\b',text[:80],re.I)),None)
     o={"title":(place+" — " if place else "")+stage+" — "+text[:220],"url":link,"description":desc[:800]+(" · "+desc[pos:pos+180] if pos>=0 else ""),"query":"Komornik — "+("regionalna lista licytacji" if is_auction else "oficjalne obwieszczenie"),"source":"Komornik KRK","location_raw":place or raw,"krk_address_region":{"śląskie":"24","opolskie":"16","łódzkie":"10"}[displayed],"auction_start":iso(begin),"auction_deadline":deadline,"verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
     if category:o["category"]=category
     if place:
      o["krk_address_evidence"]="card";yield o
     elif not raw or raw.startswith(("(","działka","działki","nr ")):
      # Read a missing/blank address BEFORE the global geographic gate. Never
      # replace an explicit out-of-area address with a local court name.
      pending.append(o)
   if not count:record_error("KRK "+province+" "+kind+": brak kart")
  except requests.RequestException as exc:record_error("KRK "+province+": "+str(exc)[:85])
 # Rotate bounded pre-location document work. Unknown/ambiguous addresses
 # remain excluded; OCR-only geography is never silently accepted.
 budget=time.monotonic()+70
 if pending:
  offset=int(datetime.now(timezone.utc).timestamp()//3600)*8%len(pending)
  pending=pending[offset:]+pending[:offset]
  for o in pending[:8]:
   if time.monotonic()>budget:
    record_error("KRK: limit czasu PDF przed geolokalizacją");break
   analysis=docs.analyze_offer(o,budget,[1])
   place=krk_document_location(analysis)
   if not place:continue
   o["document_analysis"]=analysis
   o["location_raw"]=place;o["krk_address_evidence"]="document"
   o["title"]=place+" — "+o["title"]
   yield o
  if len(pending)>8:record_error("KRK: oczekujące dokumenty bez adresu: "+str(len(pending)-8))

def regional_auctions():
 yield from krk_scan()

def official_notices():
 for kind in ("obwieszczenia-o-licytacji","obwieszczenia-o-terminie-opisu-i-oszacowania"):
  yield from krk_scan(kind)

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
  record_error("Kancelaria: "+str(exc)[:90])
  print("bailiff office error",str(exc)[:120],file=sys.stderr)

def court_czestochowa():
 """Independent official court index; use property-specific evidence, never office locality."""
 root="https://czestochowa.sr.gov.pl/ogloszenia-komornicze"
 host="czestochowa.sr.gov.pl"
 deadline=time.monotonic()+120
 now=datetime.now(timezone.utc)
 def links(url,pattern):
  try:
   r=requests.get(url,headers=HEAD,timeout=(4,9));r.raise_for_status()
   soup=BeautifulSoup(r.text,"html.parser")
   for a in soup.select("a[href]"):
    u=urllib.parse.urljoin(url,a["href"])
    if urllib.parse.urlsplit(u).hostname==host and re.search(pattern,urllib.parse.unquote(urllib.parse.urlsplit(u).path)):
     yield u,a.get_text(" ",strip=True),a.parent.get_text(" ",strip=True)
  except requests.RequestException as e:record_error("SR Częstochowa: "+type(e).__name__)
 offices=list(dict.fromkeys(u for u,_,_ in links(root,r',k,\d+$')))
 if not offices:record_error("SR Częstochowa: brak listy kancelarii");return
 def office(url):
  return list(links(url,r',lic,\d+$'))
 with ThreadPoolExecutor(max_workers=5) as pool:
  cards=[x for group in pool.map(office,offices) for x in group]
 candidates={}
 for url,title,context in cards:
  if not title or re.search(r'odwołan|ruchomości(?!\s+gruntow)',title,re.I) and not re.search(r'nieruchom',title,re.I):continue
  # The date in the index is publication, not the auction date.
  pub=re.search(r'\b(\d{2}-\d{2}-20\d{2})\b',context)
  if pub:
   try:
    if (now.date()-datetime.strptime(pub[1],"%d-%m-%Y").date()).days>100:continue
   except ValueError:pass
  candidates[url]=title
 if not candidates:record_error("SR Częstochowa: brak aktualnych obwieszczeń");return
 # Bounded hourly rotation prevents old notices starving newly published ones.
 items=list(candidates.items())
 offset=(int(now.timestamp()//3600)*30)%len(items)
 items=items[offset:]+items[:offset]
 if len(items)>30:record_error("SR Częstochowa: rotacja dokumentów "+str(len(items)))
 ocr=[3]
 for url,title in items[:30]:
  if time.monotonic()>deadline:record_error("SR Częstochowa: limit czasu");break
  analysis=docs.analyze_offer({"url":url},deadline,ocr)
  place=krk_document_location(analysis)
  if not place:continue
  # Only publish with a property-specific address and an explicit current date.
  end=docs.trusted_value(analysis,"end_date")
  start=docs.trusted_value(analysis,"event_date")
  if not (end or start) or (end or start)<now.date().isoformat():continue
  o={"title":place+" — licytacja — "+title,"url":url,"description":"Oficjalne obwieszczenie Sądu Rejonowego w Częstochowie.","source":"Komornik KRK","query":"Sąd Rejonowy — obwieszczenia komornicze","location_raw":place,"krk_address_evidence":"document","auction_start":start,"auction_deadline":end or start,"document_analysis":analysis,"discovered_at":now.isoformat(),"verified_at":None}
  yield o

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
   if not resolve_locality({"location_raw":location,"title":title.get_text(" ",strip=True)}): continue
   if re.search(r"katowice|sosnowiec|gliwice",location,re.I): continue
   link=urllib.parse.urljoin(url,a["href"])
   desc="Sprzedaż · "+(price.get_text(" ",strip=True) if price else "cena niepodana")+" · "+location
   yield {"title":title.get_text(" ",strip=True)[:180],"url":link,"description":desc[:380],"query":"Pośrednik — ogłoszenie sprzedaży","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
 except requests.RequestException as exc:
  record_error("Pośrednik: "+str(exc)[:90])
  print("posrednik error",str(exc)[:120],file=sys.stderr)

def otodom_listings(extra_urls=()):
 """Public Otodom sale results; no results reported if access is blocked."""
 urls=[
  "https://www.otodom.pl/pl/wyniki/sprzedaz/mieszkanie/slaskie/czestochowa/czestochowa/czestochowa",
  "https://www.otodom.pl/pl/wyniki/sprzedaz/dom/slaskie/czestochowa/czestochowa/czestochowa",
  "https://www.otodom.pl/pl/wyniki/sprzedaz/dzialka/slaskie/czestochowa/czestochowa/czestochowa",
 ]
 urls+=list(extra_urls)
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
    location_el=card.select_one('[data-cy="ad-card-location"],[data-testid="ad-card-location"],[data-testid="location"],[data-cy="listing-item-address"]') if card else None
    location=location_el.get_text(" ",strip=True) if location_el else ""
    if not location and not locality_matches(title,free=True):continue
    if location and not resolve_locality({"location_raw":location,"title":title}):continue
    yield {"title":title[:180],"url":link,"description":"Otodom · oferta sprzedaży · "+details[:300],"location_raw":location,"query":"Otodom — ogłoszenie sprzedaży","verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
  except requests.RequestException as exc:
   record_error("Otodom: "+str(exc)[:90])
   print("otodom unavailable",str(exc)[:140],file=sys.stderr)


def olx_listings(extra_places=()):
 """Collect public sale cards from OLX (no account, captcha bypass or paid content).
 Each card must contain a direct OLX sale URL and a matching locality.
 """
 places=tuple(dict.fromkeys(("blachownia","czestochowa","klobuck","konopiska","lubliniec","myszkow")+tuple(extra_places)))
 kinds=("mieszkania","domy","dzialki")
 for place in places:
  for kind in kinds:
   url=f"https://www.olx.pl/nieruchomosci/{kind}/sprzedaz/{place}/"
   try:
    r=requests.get(url,headers={**HEAD,"Accept-Language":"pl-PL,pl;q=0.9"},timeout=(5,16))
    if getattr(r,"status_code",200) in (401,403,429):
     record_error("OLX: HTTP "+str(r.status_code)+" — automatyczny dostęp zablokowany")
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
     if not title or not resolve_locality({"location_raw":location,"title":title}): continue
     price_el=card.select_one('[data-testid="ad-price"]')
     price=price_el.get_text(" ",strip=True) if price_el else "cena do sprawdzenia"
     # The public listing has a dedicated parameter icon inside the area/rate span.
     areas=[]
     for icon in card.select('[data-testid="blueprint-card-param-icon"]'):
      if icon.parent:areas.append(card_area(icon.parent.get_text(" ",strip=True)))
     size=single(areas)
     params=card.select_one('[data-testid="ad-params"],[data-testid="ad-parameters"]')
     label=area_label(kind)
     param_text=(" · "+label+": "+str(size)+" m²") if size and label else ((" · "+params.get_text(" ",strip=True)) if params else "")
     yield {"title":title[:180],"url":link,"description":f"Sprzedaż · {price} · {location}{param_text}"[:650],
            "query":"OLX — ogłoszenie sprzedaży","source":"OLX","category":kind,"location_raw":location,
            "verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
   except requests.RequestException as exc:
    record_error("OLX: "+str(exc).split("for url:")[0][:70])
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
  record_error("BIP Blachownia: "+str(exc)[:90])
  print("BIP Blachownia unavailable",str(exc)[:110],file=sys.stderr)


def gratka_listings(extra_places=()):
 """Read sale cards with canonical source links from public Gratka category pages."""
 for place in ("gmina-blachownia","gmina-konopiska","blachownia","czestochowa","klobuck","lubliniec","myszkow"):
  url="https://gratka.pl/nieruchomosci/"+place
  try:
   r=requests.get(url,headers={**HEAD,"Accept-Language":"pl-PL,pl;q=0.9"},timeout=(5,16))
   if getattr(r,"status_code",200) in (401,403,429):
    record_error("Gratka: HTTP "+str(r.status_code))
    return
   r.raise_for_status()
   soup=BeautifulSoup(r.text,"html.parser")
   cards=soup.select('[data-cy="card"],article.property-card,.property-card')
   if not cards:record_error("Gratka: brak rozpoznanych kart dla "+place)
   for card in cards:
    link_el=card.select_one("a.property-card__link[href],a[href*='/oi/'],a[href*='/ob/']")
    title_el=card.select_one('[data-cy="propertyCardTitle"]')
    location_el=card.select_one('[data-cy="propertyCardLocation"]')
    price_el=card.select_one('[data-cy="propertyCardPrice"]')
    if not link_el or not title_el or not location_el: continue
    link=urllib.parse.urljoin(url,link_el.get("href","")).split("?")[0]
    parsed=urllib.parse.urlsplit(link)
    if parsed.hostname not in ("gratka.pl","www.gratka.pl") or not parsed.path.startswith("/nieruchomosci/") or not re.search(r"/(?:oi|ob)/\d+/?$",parsed.path):continue
    title=title_el.get_text(" ",strip=True)
    location=location_el.get_text(" ",strip=True)
    if not title or re.search(r"na wynajem|do wynajęcia|dzierżawa",title,re.I) or not resolve_locality({"location_raw":location,"title":title}): continue
    price=price_el.get_text(" ",strip=True) if price_el else "cena do sprawdzenia"
    slug=parsed.path.lower()
    category="mieszkania" if "mieszkanie-" in slug else "domy" if "dom-" in slug else "dzialki" if "dzialka-" in slug else ""
    # Actual public field verified on Gratka cards.
    params=card.select_one('[data-cy="cardPropertyInfoArea"],[data-cy="propertyCardArea"]')
    size=card_area(params.get_text(" ",strip=True)) if params else None
    label=area_label(category)
    param_text=(" · "+label+": "+str(size)+" m²") if size and label else ""
    yield {"title":title[:180],"url":link,"description":("Sprzedaż · "+price+" · "+location+param_text)[:650],
           "query":"Gratka — ogłoszenie sprzedaży","source":"Gratka","category":category,"location_raw":location,
           "verified_at":None,"discovered_at":datetime.now(timezone.utc).isoformat()}
  except requests.RequestException as exc:
   record_error("Gratka: "+str(exc)[:85])
   print("Gratka unavailable",place,str(exc)[:110],file=sys.stderr)
  time.sleep(0.3)

# Bounded rotating coverage; priority villages and nearby gminy are searched
# directly, county pages also cover villages without their own portal page.
OLX_PRIORITY=("herby","kochanowice","aleksandria","lojki_101029","cisie_79685","wyrazow")
COUNTIES=[("slaskie","lubliniecki"),("slaskie","czestochowski"),("slaskie","klobucki"),("slaskie","myszkowski"),("slaskie","tarnogorski"),("slaskie","zawiercianski"),("opolskie","oleski"),("opolskie","strzelecki"),("lodzkie","radomszczanski"),("lodzkie","pajeczanski"),("lodzkie","wielunski")]
def rotate(items,slot,size):
 if not items:return []
 start=(slot*size)%len(items)
 return [items[(start+i)%len(items)] for i in range(min(size,len(items)))]
def slug(name):return re.sub(r"[^a-z0-9]+","-",norm(name)).strip("-")
def scan_plan(geo,slot):
 places=geo.get("places",{})
 nearby=sorted([p for p,g in places.items() if 0<g.get("distance_km",999)<=50 and p not in PRIORITY_PLACES],key=lambda p:(places[p]["distance_km"],p))
 # Priority first; rotating additional locality searches in a bounded workload.
 priority=rotate(list(OLX_PRIORITY),slot,3)
 extra=rotate([slug(p) for p in PRIORITY_PLACES if p not in ("Aleksandria Pierwsza","Aleksandria Druga","Łojki","Cisie","Herby","Kochanowice","Aleksandria","Wyrazów") and (p not in places or places[p]["distance_km"]<=50)],slot,2)
 counties=[COUNTIES[0]]+rotate(COUNTIES[1:],slot,2)
 urls=["https://www.otodom.pl/pl/wyniki/sprzedaz/"+kind+"/"+region+"/"+county for region,county in counties for kind in ("mieszkanie","dom","dzialka")]
 # Search for auctions/syndics by actual villages, not just their gmina.
 village_names=rotate([p for p in PRIORITY_PLACES if p in places and places[p].get("distance_km",999)<=50],slot,8)+rotate(nearby,slot,6)
 focus=['("Łojki" OR "Brzózka" OR "Wyrazów" OR "Cisie" OR "Gać") ("licytacja" OR "przetarg" OR "syndyk") nieruchomość','("Aleksandria" OR "Rększowice" OR "Hutki") ("licytacja" OR "przetarg" OR "syndyk") nieruchomość','("Herby" OR "Kochanowice" OR "Kochcice" OR "Lisów") ("licytacja" OR "przetarg" OR "syndyk") nieruchomość']
 queries=rotate(QUERIES,slot,7)+focus+['"'+p+'" ("licytacja" OR "przetarg" OR "syndyk") nieruchomość' for p in village_names]
 dynamic=rotate([slug(p) for p in nearby if len(p)>=4],slot,2)
 return list(dict.fromkeys(priority+extra+dynamic)),urls,queries,village_names,counties

def scan_mode(mode):
 # The workflow has already checked whether a scheduled run is due.
 # Never turn an eligible scheduled discovery into a public-only scan.
 return "discovery" if mode=="scheduled" else mode

def scan_slot(pipeline,now):
 # Step through locality groups once per published market discovery.
 # Wall-clock slots may skip groups after a delayed or dropped trigger.
 cursor=pipeline.get("next_market_slot")
 return cursor if type(cursor) is int and cursor>=0 else int(now.timestamp()//3600)

def main(mode="all"):
 started=time.monotonic()
 data=json.loads(OUT.read_text(encoding="utf-8"))
 now=datetime.now(timezone.utc)
 health=dict(data.get("source_health") or {})
 pipeline=dict(health.get("pipeline") or {})
 def due(key,hours):
  try:return now-datetime.fromisoformat(pipeline[key])>=timedelta(hours=hours)
  except (KeyError,ValueError,TypeError):return True
 mode=scan_mode(mode)
 discovery=mode in ("all","discovery","public")
 market=mode in ("all","discovery")
 maintenance=mode in ("all","maintenance")
 geo=locality_data(data.get("geography"),now)
 configure_localities(geo)
 slot=scan_slot(pipeline,now)
 extra_places,county_urls,queries,village_names,counties=scan_plan(geo,slot)
 original=data.get("offers",[])
 offers={o["url"]:o for o in original if o.get("url") and (o.get("verified_at") or o.get("discovered_at")) and not ("/hpr/pl/oferta/" in o["url"])}
 discovered=0; worked=0
 source_diagnostics=dict(health.get("diagnostics") or {})
 source_counts=dict(health.get("direct_sources") or {})
 extra_report=list(health.get("additional_sources") or [])
 def merge_hit(o):
  nonlocal discovered
  if o["url"] not in offers:offers[o["url"]]=o;discovered+=1
  else:
   enrich(offers[o["url"]],now)
   offers[o["url"]].update({k:v for k,v in o.items() if k not in ("verified_at","discovered_at")})
  offers[o["url"]]["last_seen_at"]=now.isoformat()
  enrich(offers[o["url"]],now)
 if discovery:
  groups=[
   [("komornik_regionalny",regional_auctions),("komornik_portal",official_notices),("kancelaria_czestochowa",bailiff_office)],
   [("sad_czestochowa",court_czestochowa)],
   [("bip_blachownia",bip_blachownia),("bip_wreczyca",public_bip_wreczyca),("bip_czestochowa",bip_czestochowa)],
   [("bip_lubliniec",bip_lubliniec),("bip_klobuck",bip_klobuck),("bip_herby",bip_herby),("bip_kochanowice",bip_kochanowice)]
  ]
  if market:groups += [[("olx",lambda:olx_listings(extra_places))],[("otodom",lambda:otodom_listings(county_urls))],[("gratka",lambda:gratka_listings(extra_places))],[("posrednik",posrednik_listings)]]
  for name,hits,errors,duration in collect_groups(groups):
   source_counts[name]=len(hits);SOURCE_ERRORS.extend(errors)
   source_diagnostics[name]={"count":len(hits),"status":"partial" if hits and errors else "error" if errors else "hits" if hits else "empty","errors":errors[:8],"duration_seconds":duration,"checked_at":now.isoformat()}
   for o in hits:merge_hit(o)
  try:
   institutional,ireport=inst.scan_institutions(geo,resolve_locality,int(now.timestamp()//3600),now)
   for o in institutional:merge_hit(o)
   names={x["name"] for x in ireport}
   extra_report=[x for x in extra_report if x["name"] not in names]+ireport
   source_diagnostics["institutional_sources"]={"count":len(institutional),"status":"partial" if any(x.get("status") in ("error","partial","review","deferred") for x in ireport) else "hits" if institutional else "empty","checked_at":now.isoformat()}
  except Exception as exc:
   record_error("Instytucjonalne źródła: "+type(exc).__name__)
   source_diagnostics["institutional_sources"]={"count":0,"status":"error","errors":[type(exc).__name__],"checked_at":now.isoformat()}
  try:
   assets,areport=public_assets.scan_public_assets(geo,resolve_locality,int(now.timestamp()//3600),now)
   for o in assets:merge_hit(o)
   names={x["name"] for x in areport}
   extra_report=[x for x in extra_report if x["name"] not in names]+areport
   source_diagnostics["public_asset_sources"]={"count":len(assets),"status":"partial" if any(x["status"] in ("error","partial","review") for x in areport) else "hits" if assets else "empty","checked_at":now.isoformat()}
  except Exception as exc:
   record_error("Źródła aktywów publicznych: "+type(exc).__name__)
   source_diagnostics["public_asset_sources"]={"count":0,"status":"error","errors":[type(exc).__name__],"checked_at":now.isoformat()}
  try:
   additional,report=extra.scan_sources(geo,resolve_locality,slot,now,market=market)
   for o in additional:merge_hit(o)
   names={x["name"] for x in report}
   extra_report=[x for x in extra_report if x["name"] not in names and x["name"]!="BIP Konopiska"]+report
   source_diagnostics["additional_sources"]={"count":len(additional),"status":"partial" if any(x.get("status")=="error" for x in report) else "hits" if additional else "empty","checked_at":now.isoformat()}
  except Exception as exc:
   record_error("Dodatkowe źródła: "+type(exc).__name__)
   source_diagnostics["additional_sources"]={"count":0,"status":"error","errors":[type(exc).__name__],"checked_at":now.isoformat()}
  rss_streak=int(pipeline.get("rss_empty_streak",2 if health.get("queries") and health.get("responding")==0 else 0) or 0)
  rss_due=due("rss_at",6 if rss_streak>=2 else 2)
  if rss_due:
   selected=queries if rss_streak<2 else rotate(queries,slot,6)
   rss_error_start=len(SOURCE_ERRORS)
   for q in selected:
    hits=search(q)
    if hits:worked+=1
    for o in hits:
     if o["url"] not in offers:offers[o["url"]]=o;discovered+=1
     else:offers[o["url"]]["last_seen_at"]=now.isoformat()
    time.sleep(.4)
   health["queries"]=len(selected);health["responding"]=worked
   rss_errors=SOURCE_ERRORS[rss_error_start:]
   source_diagnostics["rss_discovery"]={"count":worked,"status":"partial" if worked and rss_errors else "error" if rss_errors else "hits" if worked else "empty","errors":sorted(set(rss_errors))[:8],"checked_at":now.isoformat()}
   pipeline["rss_at"]=now.isoformat();pipeline["rss_empty_streak"]=0 if worked else rss_streak+1
  pipeline["rss_deferred"]=not rss_due
  pipeline["public_at"]=now.isoformat()
  if market:
   pipeline["market_at"]=now.isoformat()
   pipeline["next_market_slot"]=slot+1
   if source_counts.get("olx",0)>0 and source_counts.get("gratka",0)>0:pipeline["card_values_version"]=2
 # Preserve history, flag old leads without claiming they are sold.
 final=[]
 rejected_radius={}
 for o in offers.values():
  enrich(o,now)
  o["location_aliases"]=[alias for alias,canonical in ALIASES.items() if canonical==o.get("location")]
  g,why=eligible(o,geo)
  if g is None:
   rejected_radius[why]=rejected_radius.get(why,0)+1
   continue
  o["geo"]=g;o["outside_radius"]=False
  stamp=o.get("last_seen_at") or o.get("discovered_at") or o.get("verified_at")
  try:
   dt=datetime.fromisoformat(stamp)
   if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
   age=(now-dt).days
  except (ValueError,TypeError):age=999
  deadline=notice_deadline(o)
  if deadline:o["deadline"]=deadline.isoformat()
  elif o.get("institution"):o.pop("deadline",None)
  stage=(o.get("institution") or {}).get("stage")
  o["archived"]=bool(stage=="closed" or o.get("archive_reason")=="source_closed" or ((deadline<now.date()) if deadline else age>=14))
  if age<180 or o.get("verified_at"):final.append(o)
 final.sort(key=lambda x:(not x.get("archived"),x.get("last_seen_at") or x.get("discovered_at") or x.get("verified_at") or ""),reverse=True)
 final=final[:2000]
 document_health=health.get("document_analysis") or {}
 verification_health=health.get("verification") or {}
 detached=[]
 if maintenance:
  detached=detached_checks(data.get("market_history"),final,geo,eligible,now)
  verification_health=extra.verify_batch(final+detached,now,cooldowns=verification_health.get("host_cooldowns"))
  document_health=docs.process_batch(final,now,blocked_hosts=verification_health.get("host_cooldowns"))
  pipeline["maintenance_at"]=now.isoformat()
 for o in final:
  docs.apply_fields(o,now)
  recover(o)
  inst.apply_fields(o,now)
  if (o.get("institution") or {}).get("stage") not in ("preparing","review"):
   if o.get("document_end_date") and o["document_end_date"]<now.date().isoformat():o["archived"]=True
   if o.get("document_end_date"):o["deadline"]=o["document_end_date"]
 mark_duplicates(final)
 data["market_history"]=update_history(data.get("market_history"),final+detached,now,eligible)
 comparables(final)
 rate_opportunities(final,now)
 data["geography"]=geo
 data["radius_policy"]={"radius_km":50,"strict":True,"rejected":sum(rejected_radius.values()),"reasons":rejected_radius}
 pipeline["last_phase"]=mode
 pipeline["duration_seconds"]=round(time.monotonic()-started,1)
 if discovery:
  known={o["url"] for o in original}
  health.update({"diagnostics":source_diagnostics,"additional_sources":extra_report,"new":sum(o["url"] not in known for o in final),"direct_sources":source_counts,"scan_completed_at":now.isoformat(),"source_errors":sorted(set(SOURCE_ERRORS))[:16],"coverage":{"radius_km":50,"localities_in_radius":sum(g.get("distance_km",999)<=50 for g in geo.get("places",{}).values()),"named_priority":len(PRIORITY_PLACES),"olx_extra":extra_places if market else (health.get("coverage") or {}).get("olx_extra",[]),"otodom_counties":[c[1] for c in counties] if market else (health.get("coverage") or {}).get("otodom_counties",[]),"village_queries":village_names,"geography_schema":geo.get("schema")}})
 health.update({"pipeline":pipeline,"document_analysis":document_health,"verification":verification_health,"data_quality":quality_summary(final)})
 data.update({"updated_at":now.isoformat(),"offers":final,"status":f"Katalog: {len(final)} pozycji w promieniu 50 km. Ostatni proces: {mode}. Nowe zaakceptowane w ostatnim wyszukiwaniu: {health.get('new',0)}. Weryfikuj u źródła.","source_health":health})
 OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(data["status"],"Total",len(final))
if __name__=="__main__":
 parser=argparse.ArgumentParser();parser.add_argument("--mode",choices=("all","scheduled","public","discovery","maintenance"),default="all")
 main(parser.parse_args().mode)

