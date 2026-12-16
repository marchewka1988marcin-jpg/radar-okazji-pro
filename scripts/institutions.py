"""Public real-estate sales catalogues. No account, bypass or fabricated leads."""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urljoin, urlsplit, parse_qs, urlencode
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
from radius_policy import km, PROVINCES
from offer_values import card_area
try:
 from scripts import document_analysis as docs
except ModuleNotFoundError:
 import document_analysis as docs

PKP="https://www.pkp.pl/pl/sprzedaz"
AMW="https://amw.com.pl/pl/nieruchomosci/"
SRK="https://srk.com.pl/oferta/"
POCZTA="https://nieruchomosci.poczta-polska.pl/oferty/"
ORANGE="https://www.nieruchomosci.orange.pl/"
PKO="https://nieruchomosci.pkobp.pl/oferty-nieruchomosci-pko-banku-polskiego"
WARSAW=ZoneInfo("Europe/Warsaw")
CLOSED=r"sprzedan|zakończ|odwołan|unieważn|wycofan|nieaktualn|rozstrzyg"
RENT=r"najem|wynajem|dzierżaw"
PRICE_KINDS={"starting","asking","indicative","net","unknown"}

def txt(el):
 return el.get_text(" ",strip=True) if el else ""

def field_text(el):
 return re.sub(r"m\s+2\b","m²",txt(el))

def exact_link(base,a,pattern):
 if not a or not a.get("href"):return None
 url=urljoin(base,a["href"])
 if not docs.safe_url(url,urlsplit(base).hostname) or not re.fullmatch(pattern,urlsplit(url).path):return None
 return url.split("#")[0].split("?")[0]

def city_address(address):
 # The actual property address, not the institution's registered office.
 return re.sub(r"^\d{2}-\d{3}\s+","",address).split(",")[0].strip()

def prefix_city(address,geo):
 # For catalogues where a title begins with an explicit locality and street.
 for place in sorted(geo.get("places",{}),key=len,reverse=True):
  if re.match(re.escape(place)+r"(?=\s*(?:,|$)|\s+(?:ul\.?|al\.?|rejon|dz\.|plac|pl\.))",address,re.I):
   return place
 return None

def category(text):
 if re.search(r"lokal\w*\s+(?:użytk|usług|handl|biur)|biurow",text,re.I):return "lokale_uzytkowe"
 if re.search(r"mieszkan|kawalerka",text,re.I):return "mieszkania"
 if re.search(r"\bgrunty?\b|działk",text,re.I):return "dzialki"
 if re.search(r"\bdom\b|budynek mieszkalny",text,re.I):return "domy"
 return ""

def labelled_price(value):
 m=re.fullmatch(r"\s*("+docs.AMOUNT+r")\s*(?:PLN|zł)\s*",value,re.I)
 return docs.amount(m[1]) if m else None

def make_offer(source,url,title,place,region,stage,now,category_value="",price=None,price_kind="unknown",area=None,deadline=None,address="",status_label="",detail=""):
 if not place or not title:return None
 title=title[:205]
 # Keep the canonical locality first and do not infer price from descriptive prose.
 o={"title":f"{place} — {title}"[:250],"url":url,"source":source,"query":source+" — oficjalny katalog sprzedaży nieruchomości",
    "description":(" · ".join(s for s in (status_label,address,detail) if s))[:600],
    "category":category_value,"location":place,"location_raw":place+((", "+region) if region else ""),
    "institution":{"stage":stage,"status_label":status_label,"price_kind":price_kind,"price_pln":price,
       "area_m2":area,"address":address,"checked_at":now.isoformat()},
    "discovered_at":now.isoformat(),"verified_at":None,"auction_deadline":deadline}
 return o

def apply_fields(o,now):
 """Explicit institutional fields take precedence over generic text extraction.
 Indicated/net values are displayed, but must never become confirmed unit prices."""
 info=o.get("institution")
 if not isinstance(info,dict):return
 p=info.get("price_pln");typ=info.get("price_kind")
 if isinstance(p,(int,float)) and p>0 and typ in PRICE_KINDS:
  o["price_pln"]=p;o["price_kind"]=typ
  # Only like-for-like history; never record a provisional price as a price cut.
  if typ in ("starting","asking") and info.get("stage") not in ("preparing","review","closed"):
   h=o.setdefault("institution_price_history",[])
   if not h or h[-1]["price_kind"]!=typ or h[-1]["price_pln"]!=p:h.append({"at":now.isoformat(),"price_kind":typ,"price_pln":p})
   o["institution_price_history"]=h[-100:]
 elif not (info.get("stage")=="announced" and o.get("price_kind")=="starting" and o.get("price_from_document")):
  o.pop("price_pln",None);o.pop("price_kind",None)
 a=info.get("area_m2");k=o.get("category")
 if isinstance(a,(int,float)) and a>0 and k in ("mieszkania","lokale_uzytkowe","domy","dzialki"):
  o["area_m2"]=a
  key={"mieszkania":"unit_area_m2","lokale_uzytkowe":"unit_area_m2","domy":"building_area_m2","dzialki":"land_area_m2"}[k]
  o["comparison_features"]={**(o.get("comparison_features") or {}),key:a}

def parse_pkp_map(soup):
 """Read the public map's embedded GeoJSON (never execute JavaScript)."""
 ids={}
 for s in soup.select("script"):
  match=re.search(r"\bvar\s+geoJsonData\s*=\s*",s.string or s.get_text())
  if not match:continue
  raw=(s.string or s.get_text())[match.end():]
  data,_=json.JSONDecoder(strict=False).raw_decode(raw)
  if data.get("type")!="FeatureCollection":continue
  for f in data.get("features",[]):
   if not isinstance(f,dict):continue
   ident=str(f.get("id",""))
   try:
    lon,lat=f["geometry"]["coordinates"]
    if not re.fullmatch(r"\d{1,9}",ident) or km(lat,lon)>52:continue
   except (ValueError,TypeError,KeyError,OverflowError):continue
   popup=BeautifulSoup(f.get("properties",{}).get("address",""),"html.parser")
   if not re.search(r"Typ:\s*sprzedaż\b",popup.get_text(" ",strip=True),re.I):continue
   if not any(parse_qs(urlsplit(a.get("href","")).query).get("show")==[ident] for a in popup.select("a[href]")):continue
   ids[ident]=km(lat,lon)
  return ids,True
 return ids,False

def parse_pkp_detail(soup,url,resolve,now):
 fields={}
 for tr in soup.select("tr"):
  cells=tr.find_all(["td","th"],recursive=False)
  if len(cells)==2:fields[txt(cells[0]).rstrip(":")]=field_text(cells[1])
 address=fields.get("Adres","");region=fields.get("Województwo","").lower()
 if region not in PROVINCES or not address or not fields.get("Status") or not fields.get("Typ nieruchomości"):return None
 place=city_address(address)
 if not place or not resolve({"location_raw":place+", "+region,"title":place}):return None
 # Match the requested offer ID when it appears in the detail page; not the recommended list.
 ident=parse_qs(urlsplit(url).query).get("show",[""])[0]
 if not re.search(r"Numer\s+oferty\s*:\s*"+re.escape(ident)+r"(?!\d)",soup.get_text(" ",strip=True),re.I):return None
 status=fields["Status"];proc=fields.get("Typ postępowania","")
 if re.search(RENT,status+" "+proc,re.I):return None
 if re.search(CLOSED,status,re.I):stage="closed"
 elif re.search(r"przygotowan|planowan",status,re.I):stage="preparing"
 elif re.search(r"ogłoszon|aktywn|aktualn|trwa|w sprzedaży",status,re.I):stage="announced"
 else:stage="review"
 k=category(fields["Typ nieruchomości"])
 size=card_area(fields.get("Powierzchnia gruntu","") if k=="dzialki" else fields.get("Powierzchnia",""))
 p,pt=None,"unknown"
 for label,typ in (("Cena wywoławcza","starting"),("Cena orientacyjna","indicative"),("Cena sprzedaży","asking")):
  if fields.get(label):
   p=labelled_price(fields[label]);pt=typ;break
 # If there is no explicit qualifier, do not claim a gross amount.
 title=address+" — "+fields["Typ nieruchomości"]
 return make_offer("PKP",url,title,place,region,stage,now,k,p,pt,size,address=address,status_label=status,detail=proc)

def parse_amw(soup,url,resolve,now):
 hits=[]
 for card in soup.select(".real-estate-list-container .element"):
  a=card.select_one(".col-title h2 a[href]");link=exact_link(url,a,r"/pl/nieruchomosci/(?:nieruchomosci-amw|przetargi-nieruchomosci)/[^/]+-\d+")
  if not link:continue
  place=txt(a);title=txt(card.select_one(".col-title h2"))
  region=next((txt(p).split(":",1)[1].strip().lower() for p in card.select(".col-location p") if re.match(r"Woj\.?\s*:",txt(p))),"")
  if region not in PROVINCES or not resolve({"location_raw":place+", "+region,"title":place}):continue
  status=" ".join(txt(x) for x in card.select(".col-category p,.col-informations strong"))
  if not re.search(r"\bsprzedaż\b",status,re.I) or re.search(RENT+"|"+CLOSED,status,re.I):continue
  stage="preparing" if re.search(r"wykaz",status,re.I) else "announced" if "/przetargi-nieruchomosci/" in link else "review"
  vals={}
  for p in card.select(".col-informations p"):
   label=txt(p.select_one("span")); val=field_text(p)
   if label:vals[label]=val[len(label):].strip()
  date=None
  if vals.get("Data przetargu"):
   try:date=datetime.strptime(vals["Data przetargu"][:10],"%d.%m.%Y").date().isoformat()
   except ValueError:pass
  if date and date<now.astimezone(WARSAW).date().isoformat():continue
  k=category(title+" "+status)
  if not k and re.search(r"\bdz\.|nieruchomość niezabudowana",title,re.I):k="dzialki"
  if not k and vals.get("Powierzchnia","").endswith("ha"):k="dzialki"
  # A single area is only assigned for clearly typed single property listings.
  multi=bool(re.search(r"\b(?:garaże|lokale|działki)\b|\d+\s*,\s*\d+(?:\s*,|\s+i\s+\d+)",title,re.I))
  hits.append(make_offer("AMW",link,title,place,region,stage,now,k,
    None if multi else labelled_price(vals.get("Cena wywoławcza","")),"starting",
    None if multi else card_area(vals.get("Powierzchnia","")),date,status_label=status))
 return hits,bool(soup.select(".article--real-estate__listing,.real-estate-list-container"))

def parse_srk(soup,url,resolve,now,geo):
 hits=[]
 for row in soup.select("tr.przetarg__item"):
  cells=row.find_all("td",recursive=False)
  if len(cells)!=3:continue
  title,address=txt(cells[0]),txt(cells[1])
  if not re.search(r"sprzedaż|zbyci",title,re.I) or re.search(RENT+"|"+CLOSED,title,re.I):continue
  link=exact_link(url,cells[2].select_one("a[href]"),r"/oferta/przetargi-(?:nieruchomosci|mieszkania)/\d+")
  place=prefix_city(address,geo)
  if not link or not place or not resolve({"location_raw":place+", śląskie","title":place}):continue
  date=txt(row.select_one(".przetarg__data"))
  try:date=datetime.fromisoformat(date).date().isoformat()
  except ValueError:continue
  if date<now.astimezone(WARSAW).date().isoformat():continue
  hits.append(make_offer("SRK",link,title,place,"śląskie","announced",now,category(title),deadline=date,address=address,status_label="Przetarg sprzedaży"))
 return hits,bool(soup.select("table.przetargi"))

def parse_poczta(soup,url,resolve,now):
 hits=[]
 stage="preparing" if urlsplit(url).path.endswith("/w-przygotowaniu") else "review"
 for card in soup.select(".property-item"):
  a=card.select_one("h2 a[href]");link=exact_link(url,a,r"/oferta/[\w-]+/[\w-]+")
  address=txt(card.select_one("h6"));parts=[v.strip() for v in address.split(",")]
  if not link or len(parts)<3:continue
  place,region=parts[-2],parts[-1].lower();title=txt(a)
  if region not in PROVINCES or not resolve({"location_raw":place+", "+region,"title":place}) or re.search(RENT+"|"+CLOSED,title,re.I):continue
  actual_stage="preparing" if stage=="preparing" or "przygotowywan" in title.lower() else "announced" if re.search(r"aukcja|przetarg",title,re.I) else "review"
  # Price field does not say net/gross. It is not a confirmed final total.
  p=labelled_price(txt(card.select_one(".price")))
  hits.append(make_offer("Poczta Polska",link,title,place,region,actual_stage,now,category(title),p,"unknown",address=address,status_label="W przygotowaniu" if actual_stage=="preparing" else "Katalog sprzedaży"))
 return hits,bool(soup.select(".property-item") or soup.select('a[href*="/oferty/sprzedaz"]') and re.search(r"brak ofert|nie znaleziono",txt(soup),re.I))

def parse_orange(soup,url,resolve,now,geo):
 hits=[]
 for a in soup.select('a[href*="/szczegoly_ogloszenia/"]'):
  link=exact_link(url,a,r"/szczegoly_ogloszenia/\d+/\d+/[A-Za-z0-9_-]+")
  addr=a.select_one(".offer-tile__address");address=txt(addr)
  if not addr or not link:continue
  city_node=addr.select_one("span");parts=list(city_node.stripped_strings) if city_node else []
  place=parts[0] if parts else None
  # No region on simple Orange cards. Only unambiguous exact locality is admitted by radius gate.
  if not place or not resolve({"location_raw":place,"title":place}):continue
  fields=field_text(a.select_one(".offer-tile__details"))
  m=re.search(r"Cena netto:\s*([\d, ]+)\s*PLN",fields,re.I)
  p=float(m[1].replace(",","").replace(" ","")) if m else None
  stage="preparing" if "przygotowaniu" in urlsplit(url).path else "review"
  hits.append(make_offer("Orange",link,address,place,None,stage,now,price=p,price_kind="net",status_label="W przygotowaniu" if stage=="preparing" else "Katalog sprzedaży — cena netto",detail=fields))
 return hits,bool(soup.select(".offer-tile__address"))

def parse_pko(soup,url,resolve,now):
 hits=[]
 for a in soup.select('a[href*="/oferty-nieruchomosci-pko-banku-polskiego/"]'):
  link=exact_link(url,a,r"/oferty-nieruchomosci-pko-banku-polskiego/[\w-]+")
  addr=a.select_one('[class*="PKOBPEstateOfferGridItem-addressContainer"]')
  if not addr:continue
  parts=[txt(p) for p in addr.select("p")]
  if len(parts)<2 or "," not in parts[1] or not link:continue
  place=parts[0];region=parts[1].rsplit(",",1)[1].strip().lower()
  if region not in PROVINCES or not resolve({"location_raw":place+", "+region,"title":place}):continue
  address=place+", "+parts[1]
  p=labelled_price(parts[2]) if len(parts)>2 else None
  hits.append(make_offer("PKO BP",link,address,place,region,"review",now,category(txt(a)),p,"unknown",address=address,status_label="Katalog sprzedaży banku"))
 return hits,bool(soup.select('[class*="PKOBPEstateOfferGridItem-addressContainer"]'))

def parse_tauron(soup,url,resolve,now):
 hits=[]
 for card in soup.select(".property__list--item"):
  a=card.select_one('a[href*="propertyId="]')
  if not a:continue
  link=urljoin(url,a["href"]);p=urlsplit(link)
  ident=parse_qs(p.query).get("propertyId",[""])[0]
  if not docs.safe_url(link,"nieruchomosci.tauron.pl") or p.path!="/szczegoly" or not re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}",ident):continue
  link="https://nieruchomosci.tauron.pl/szczegoly?"+urlencode({"propertyId":ident})
  address=txt(card.select_one(".property__list--item--adress"))
  place=city_address(address)
  if not resolve({"location_raw":place,"title":place}):continue
  vals={txt(x.select_one(".property__list--item--detail--label")).strip(":"):field_text(x.select_one(".property__list--item--detail--text")) for x in card.select(".property__list--item--detail")}
  if vals.get("Typ ogłoszenia","").lower()!="sprzedaż":continue
  title=txt(card.select_one(".property__list--item--name"))
  typ=vals.get("Rodzaj nieruchomości","")
  k="dzialki" if typ=="gruntowa niezabudowana" else category(title)
  # For improved properties, land area is not the building's usable area.
  size=card_area(vals.get("Powierzchnia gruntu","")) if k=="dzialki" and typ=="gruntowa niezabudowana" else None
  p=labelled_price(txt(card.select_one(".property__list--item--price")))
  price_kind="net" if vals.get("Cena","").lower()=="netto" else "asking" if vals.get("Cena","").lower()=="brutto" else "unknown"
  date=None
  try:date=datetime.strptime(vals.get("Data składania ofert",""),"%d.%m.%Y").date().isoformat()
  except ValueError:pass
  if date and date<now.astimezone(WARSAW).date().isoformat():continue
  hits.append(make_offer("TAURON",link,title,place,None,"announced" if date else "review",now,k,p,price_kind,size,date,address,status_label="Sprzedaż — termin składania ofert" if date else "Katalog sprzedaży"))
 return hits,bool(soup.select(".property__list--item"))

def get_soup(url,end):
 if time.monotonic()>=end:raise ValueError("budget")
 data,actual,_=docs.download(url,end,urlsplit(url).hostname)
 if len(data)>docs.MAX_HTML:raise ValueError("HTML too large")
 return BeautifulSoup(data,"html.parser"),actual

def scan_institutions(geo,resolve,slot,now,budget=115):
 """Independent budget and concurrent source families prevent a slow portal blocking others."""
 end=time.monotonic()+budget
 def report(name,url,hits,recognized,note=""):
  return {"name":name,"url":url,"count":len(hits),"status":"hits" if hits else "empty" if recognized else "review","note":note or ("Rozpoznano publiczny katalog; zero lokalnych trafień nie oznacza braku ofert." if recognized else "Nie rozpoznano katalogu — wymaga sprawdzenia."),"checked_at":now.isoformat()}
 def pkp():
  hits=[];errors=0
  try:
   soup,_=get_soup(PKP,end);ids,recognized=parse_pkp_map(soup)
   if not recognized:return hits,[report("PKP",PKP,hits,False)]
   ordered=sorted(ids,key=lambda i:(ids[i],i))
   rest=ordered[5:];start=(slot*15)%len(rest) if rest else 0
   selected=ordered[:5]+[rest[(start+i)%len(rest)] for i in range(min(15,len(rest)))]
   # Five nearest every run; rotate remaining map hits by stable ID order.
   def read(ident):
    if time.monotonic()>=end:return None,"deferred"
    url=PKP+"?menu=2&show="+ident
    try:
     detail,actual=get_soup(url,end)
     if parse_qs(urlsplit(actual).query).get("show")!=[ident]:return None,"error"
     return parse_pkp_detail(detail,url,resolve,now),"checked"
    except (requests.RequestException,ValueError,OSError):return None,"error"
   checked=0;deferred=0
   with ThreadPoolExecutor(max_workers=3) as pool:
    for o,status in pool.map(read,selected):
     if o:hits.append(o)
     if status=="deferred":deferred+=1
     else:checked+=1
     if status=="error":errors+=1
   r=report("PKP",PKP,hits,True,f"Mapa: {len(ids)} pobliskich identyfikatorów; sprawdzono {checked}/{len(selected)} szczegółów, {errors} błędów; pozostałe rotacyjnie.")
   if errors and not hits:r["status"]="error"
   elif errors or deferred:r["status"]="partial"
   return hits,[r]
  except (requests.RequestException,ValueError,OSError,TypeError,KeyError) as e:
   r=report("PKP",PKP,hits,False,type(e).__name__);r["status"]="error";return hits,[r]
 def family(name,urls,parse):
  hits=[];reports=[]
  for url in urls:
   if time.monotonic()>=end:
    r=report(name,url,[],False,"Limit czasu; kolejny skan ponowi odczyt.");r["status"]="deferred";reports.append(r);continue
   try:
    soup,actual=get_soup(url,end);found,recognizable=parse(soup,actual);hits+=found;reports.append(report(name,url,found,recognizable))
   except (requests.RequestException,ValueError,OSError,TypeError,KeyError) as e:
    r=report(name,url,[],False,type(e).__name__);r["status"]="error";reports.append(r)
  return hits,reports
 amw_urls=[AMW+section+"/wyniki-wyszukiwania/search,,city,,zone,"+str(zone)+",company,,category,,dev_forms,;,useful_area_from,,useful_area_to,,surface_from,,surface_to,,surface_unit,ha,price_from,,price_to,,page,0,limit,50,sort,estate_desc" for section in ("nieruchomosci-amw","przetargi-nieruchomosci") for zone in (91,88,87)]
 jobs=[pkp,
  lambda:family("AMW",amw_urls,lambda s,u:parse_amw(s,u,resolve,now)),
  lambda:family("SRK",[SRK+kind+"?strona="+str(page) for kind in ("przetargi-nieruchomosci","przetargi-mieszkania") for page in (1,2+slot%4)],lambda s,u:parse_srk(s,u,resolve,now,geo)),
  lambda:family("Poczta Polska",[POCZTA+"sprzedaz",POCZTA+"w-przygotowaniu"],lambda s,u:parse_poczta(s,u,resolve,now)),
  lambda:family("Orange",[ORANGE+"sprzedaz?page="+str(p) for p in (1,2+(slot*3)%25,2+(slot*3+1)%25,2+(slot*3+2)%25)],lambda s,u:parse_orange(s,u,resolve,now,geo)),
  lambda:family("PKO BP",[PKO+"?transaction_type=sale"],lambda s,u:parse_pko(s,u,resolve,now)),
  lambda:family("TAURON",["https://nieruchomosci.tauron.pl/lista"],lambda s,u:parse_tauron(s,u,resolve,now))]
 hits=[];reports=[]
 with ThreadPoolExecutor(max_workers=7) as pool:
  for h,r in pool.map(lambda fn:fn(),jobs):hits.extend(h);reports.extend(r)
 return list({o["url"]:o for o in hits if o}.values()),reports
