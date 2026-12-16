"""Public-source discovery and bounded, conservative lifecycle checks."""
import re,time,urllib.parse
from datetime import datetime,timedelta
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
try:
 from market_history import market_offer
except ModuleNotFoundError:
 import sys
 from pathlib import Path
 sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
 from market_history import market_offer
import requests
from bs4 import BeautifulSoup
try:
 from scripts import document_analysis as docs
except ModuleNotFoundError:
 import document_analysis as docs

LISTS=[
 ("Nieruchomosci-online","https://blachownia.nieruchomosci-online.pl/sprzedaz/"),
 ("Nieruchomosci-online","https://czestochowa.nieruchomosci-online.pl/sprzedaz/"),
 ("Nieruchomosci-online","https://lubliniec.nieruchomosci-online.pl/sprzedaz/"),
 ("Nieruchomosci-online","https://konopiska.nieruchomosci-online.pl/sprzedaz/"),
 ("Morizon","https://www.morizon.pl/nieruchomosci/czestochowski/gmina-blachownia/"),
 ("Morizon","https://www.morizon.pl/nieruchomosci/czestochowski/"),
 ("Morizon","https://www.morizon.pl/nieruchomosci/lubliniecki/"),
 ("Morizon","https://www.morizon.pl/nieruchomosci/czestochowski/gmina-konopiska/konopiska/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-blachownia/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-herby/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-kochanowice/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-konopiska/"),
 ("Otoprzetargi","https://otoprzetargi.pl/nieruchomosci"),
 ("Otoprzetargi","https://alertyprzetargowe.pl/nieruchomosci"),
 ("IAS Katowice — archiwum","https://www.gov.pl/web/ias-katowice/obwieszczenia-o-licytacjach"),
 ("Gmina Konopiska","https://www.konopiska.pl/aktualnosci"),
 ("SM Nasza Praca","https://csmnp.com.pl/"),
]
MANUAL=[
 {"name":"KRZ","url":"https://krz.ms.gov.pl/","status":"manual","note":"Brak potwierdzonego odczytu automatycznego."},
]
def detail(source,link):
 p=urllib.parse.urlsplit(link);h=p.hostname or "";v=p.path
 if source=="Nieruchomosci-online":return h.endswith(".nieruchomosci-online.pl") and bool(re.search(r'/\d+\.html$',v))
 if source=="Morizon":return h in ("morizon.pl","www.morizon.pl") and v.startswith("/oferta/sprzedaz-")
 if source=="Adresowo":return h in ("adresowo.pl","www.adresowo.pl") and v.startswith("/o/")
 if source=="Otoprzetargi":return h in ("otoprzetargi.pl","www.otoprzetargi.pl","alertyprzetargowe.pl","www.alertyprzetargowe.pl") and bool(re.fullmatch(r"/nieruchomosci/[^/]+",v))
 if source=="AMW":return h in ("amw.com.pl","www.amw.com.pl") and bool(re.search(r'/przetargi-nieruchomosci/[^/]+-\d+$',v))
 if source.startswith("IAS"):return h=="www.gov.pl" and v.startswith("/web/ias-katowice/") and v!="/web/ias-katowice/obwieszczenia-o-licytacjach"
 if source=="SM Nasza Praca":return h in ("csmnp.com.pl","www.csmnp.com.pl") and bool(re.fullmatch(r"/[^/]*przetarg[^/]*/",v))
 if source=="Gmina Konopiska":return h in ("konopiska.pl","www.konopiska.pl") and bool(re.search(r'/aktualnosci/[^/]+/\d+$',v))
 return False

def cards(soup,source,url,resolve,geo,now):
 seen=set()
 for a in soup.select("a[href]"):
  p=urllib.parse.urlsplit(urllib.parse.urljoin(url,a["href"]))
  link=urllib.parse.urlunsplit((p.scheme,p.netloc,p.path,"",""))
  if link in seen or not docs.safe_url(link) or not detail(source,link):continue
  title=" ".join(a.stripped_strings)
  if len(title)<(2 if source=="AMW" else 8):continue
  card=a
  for parent in list(a.parents)[:4]:
   if parent.name in ("body","html","main","ul"):break
   unique={urllib.parse.urlsplit(urllib.parse.urljoin(url,q["href"])).path for q in parent.select("a[href]") if detail(source,urllib.parse.urljoin(url,q["href"]))}
   if len(unique)>1 or len(parent.get_text(" ",strip=True))>1600:break
   card=parent
  text=" ".join(card.stripped_strings)
  if source in ("Adresowo","Otoprzetargi","AMW") and not re.search(r'sprzedaż|sprzedam|syndyk',text,re.I):continue
  if re.search(r'\b(?:wynajem|na wynajem|najem|dzierżawa|odwołanie|unieważnienie|wynik przetargu)\b',title,re.I):continue
  if source.startswith(("IAS","BIP","Gmina","SM ")) and not (re.search(r'licytac|przetarg|sprzedaż|zbyci',title,re.I) and re.search(r'nieruchom|działk|grunt|lokal',title,re.I)):continue
  location=resolve({"title":title})
  # Prefer explicit region and locality evidence from a compact public card.
  address=None
  if source=="Otoprzetargi":
   m=re.search(r"(?:Sprzedaż|Zbycie)\s+(?:Działka|Grunt|Mieszkanie|Dom|Lokal użytkowy|garaż|Inne)\s+([^,]{2,45}),\s*(śląskie|slaskie|opolskie|łódzkie|lodzkie)\b",text,re.I)
   if m:address=m[1].strip()+", "+m[2];location=resolve({"location_raw":address,"title":title})
  elif source=="AMW":
   m=re.search(r"\bWoj\.?\s*:\s*(śląskie|slaskie|opolskie|łódzkie|lodzkie)\b",text,re.I)
   if m:address=title+", "+m[1];location=resolve({"location_raw":address,"title":title})
   else:continue
  if not location:
   m=re.search(r'(?:Miejscowość|Gmina)\s*:\s*([^,;·]{2,45})',text,re.I)
   if m:location=resolve({"location_raw":m[1].strip(),"title":title})
  if not location and source=="Nieruchomosci-online":
   # Explicit locality in compact card, never just the search page address.
   for name in sorted(geo.get("places",{}),key=len,reverse=True):
    if re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',text,re.I):
     location=resolve({"title":text[:500]});break
  # A municipality heading alone does not establish a specific property address.
  if source=="AMW" and not re.search(r"\bSprzedaż\b",text,re.I):continue
  if source=="Gmina Konopiska" and (not re.search(r"przetarg|wykaz nieruchomości",title,re.I) or re.search(r"sesj|uchwał|projekt|wynik|odwoł|unieważ",title,re.I)):continue
  if not location and source=="SM Nasza Praca" and re.search(r"lokal mieszkalny",title,re.I) and re.search(r"Częstochow",text,re.I):location=resolve({"title":"Częstochowa","location_raw":"Częstochowa"})
  if not location:continue
  g=geo.get("places",{}).get(location)
  if g and g.get("distance_km",999)>50:continue
  seen.add(link)
  kind="mieszkania" if re.search(r'mieszkan|apartament|kawalerka',title,re.I) else "domy" if re.search(r'\bdom\b|domy|domu',title,re.I) else "dzialki" if re.search(r'działk|grunt',title,re.I) else ""
  if source=="AMW":title=location+" — przetarg AMW: "+text[:130]
  yield {"title":title[:220],"url":link,"description":text[:500],"source":source,"query":"Publiczna lista — "+source,"category":kind,"location_raw":address or location,"verified_at":None,"discovered_at":now.isoformat()}

KOWR_URL="https://www.nieruchomoscikowr.gov.pl/nieruchomosci/oferty?advanced=1&distribution_type_id=4&local_branch_id=18"
def kowr_cards(soup,resolve,now):
 from offer_values import card_area
 for card in soup.select("ul.offers-list > li"):
  a=card.select_one("h3 a[href]")
  if not a:continue
  url=urllib.parse.urljoin(KOWR_URL,a["href"])
  if not docs.safe_url(url,"www.nieruchomoscikowr.gov.pl") or not re.fullmatch(r"/nieruchomosci/oferty/\d+",urllib.parse.urlsplit(url).path):continue
  title=a.get_text(" ",strip=True)
  fields={}
  for dt in card.select("dt"):
   dd=dt.find_next_sibling("dd")
   if dd:fields[dt.get_text(" ",strip=True).strip(":")]=dd.get_text(" ",strip=True)
  if fields.get("Typ rozdysponowania","").lower() not in ("sprzedaz","sprzedaż"):continue
  loc=re.search(r"\bobr[eę]b\s+([^,]+),\s*(?:gm\.|gmina)\s+([^,]+)",title,re.I)
  if not loc:continue
  village=re.sub(r"\s+(?:pow\.|dzia[łl]k).*$","",loc[1]).strip()
  # Ignore the office's city; resolve only the cadastral locality.
  place=resolve({"title":village,"location_raw":village})
  if not place:continue
  price=fields.get("Cena wywoławcza","")
  size=fields.get("Powierzchnia","")
  if not re.fullmatch(r"\s*"+docs.AMOUNT+r"\s*zł",price,re.I):continue
  area=card_area(size)
  if not area:continue
  desc="Cena wywoławcza "+price+" · Powierzchnia działki: "+str(area)+" m² · "+title
  yield {"title":village+" — KOWR sprzedaż działki "+title[:150],"url":url,"description":desc[:500],"source":"KOWR","query":"KOWR — publiczna lista sprzedaży","category":"dzialki","location":place,"location_raw":village,"discovered_at":now.isoformat(),"verified_at":None}
def kas_cards(soup,resolve,now):
 for a in soup.select('a[href*="/auction/announcements/"]'):
  url=urllib.parse.urljoin("https://elicytacje.mf.gov.pl/",a["href"])
  if not docs.safe_url(url,"elicytacje.mf.gov.pl") or not re.fullmatch(r"/auction/announcements/[0-9a-f-]{36}",urllib.parse.urlsplit(url).path):continue
  text=a.get_text(" ",strip=True)
  if not re.search(r"\b(?:nieruchomoś|działk|grunt|mieszkan|lokal|budyn|dom\b)",text,re.I) or re.search(r"opis(?:u)? i oszacowani|zakończon|odwołan",text,re.I):continue
  loc=re.search(r"([A-ZŁŚŻŹĆŃÓĘĄ][\wąęłóśżźćń -]{1,45}),\s*woj\.\s*(śląskie|opolskie|łódzkie)\b",text)
  if not loc:continue
  place=resolve({"title":loc[1].strip(),"location_raw":loc[1].strip()})
  if not place:continue
  yield {"title":place+" — licytacja skarbowa nieruchomości","url":url,"description":text[:700],"source":"eLicytacje KAS","query":"KAS — publiczne ogłoszenie","location":place,"location_raw":place+", "+loc[2],"discovered_at":now.isoformat(),"verified_at":None}

def download_source(url,end):
 # Bounded retry only for transient timeouts or server errors; never retry access blocks.
 try:return docs.download(url,end)
 except (requests.Timeout,requests.HTTPError) as exc:
  if isinstance(exc,requests.HTTPError) and (exc.response is None or exc.response.status_code not in (502,503,504)):raise
  if time.monotonic()+2>=end:raise
  time.sleep(1)
  return docs.download(url,end)

def scan_sources(geo,resolve,slot,now,budget=85,market=True):
 end=time.monotonic()+budget;hits=[];report=[]
 selected=[x for x in LISTS if x[0] not in ("Nieruchomosci-online","Morizon","Adresowo")]
 # Bounded regional KOWR search, and public KAS page without bypassing restrictions.
 for name,url,parser in [("KOWR",KOWR_URL,kowr_cards),("KOWR",KOWR_URL+"&page=2",kowr_cards),("eLicytacje KAS","https://elicytacje.mf.gov.pl/auction/",kas_cards)]:
  try:
   data,actual,_=download_source(url,end);soup=BeautifulSoup(data,"html.parser");found=list(parser(soup,resolve,now));hits+=found
   recognizable=bool(soup.select("ul.offers-list") if name=="KOWR" else soup.select('a[href*="/auction/announcements/"]'))
   report.append({"name":name,"url":url,"status":"hits" if found else "empty" if recognizable else "review","count":len(found),"note":"Publiczna lista; brak trafień nie oznacza braku ofert w całym portalu." if recognizable else "Brak rozpoznanej listy — możliwa strona dynamiczna."})
  except (requests.RequestException,ValueError,OSError) as exc:report.append({"name":name,"url":url,"status":"error","count":0,"note":type(exc).__name__})
 for name in (("Nieruchomosci-online","Morizon","Adresowo") if market else ()):
  family=[x for x in LISTS if x[0]==name]
  selected+=list(dict.fromkeys([family[0],family[1+slot%(len(family)-1)]]+[x for x in family if "konopiska" in x[1]]))
 for name,url in selected:
  if time.monotonic()>end:
   report.append({"name":name,"url":url,"status":"deferred","count":0});continue
  try:
   data,actual,_=download_source(url,end)
   if len(data)>docs.MAX_HTML:raise ValueError("HTML too large")
   found=list(cards(BeautifulSoup(data,"html.parser"),name,actual,resolve,geo,now))
   hits+=found;report.append({"name":name,"url":url,"status":"hits" if found else "empty","count":len(found)})
  except (requests.RequestException,ValueError,OSError) as exc:report.append({"name":name,"url":url,"status":"error","count":0,"note":type(exc).__name__})
 for item in report:item["checked_at"]=now.isoformat()
 return list({o["url"]:o for o in hits}.values()),report+MANUAL

def classify(soup):
 title=soup.title.get_text(" ",strip=True) if soup.title else ""
 text=(title+" "+" ".join(x.get_text(" ",strip=True) for x in soup.select("h1")[:2])).lower()
 if re.search(r'captcha|access denied|just a moment|verify you are human|odmowa dostępu',text):return "blocked"
 if re.search(r'(?:^|\b)(?:nieruchomość|oferta|działka|mieszkanie|dom) (?:zosta[łl][ao]? )?sprzedan[ayeo]\b',text) or any(x.get_text(" ",strip=True).lower() in ("sprzedane","sprzedana","sprzedany") for x in soup.select("h1")):return "sold_signal"
 if re.search(r'ogłoszenie (?:jest )?(?:nieaktualne|usunięte|zakończone|wygasło)|oferta (?:jest )?(?:nieaktualna|usunięta|zakończona|wygasła)|strona nie istnieje',text):return "closed_signal"
 return "reachable"

def verify_one(o,now,deadline,fetch=None):
 fetch=fetch or docs.download
 old=o.get("verification") or {};status="unknown";http=None;price=None;observed={}
 try:
  data,actual,_=fetch(o["url"],deadline)
  if urllib.parse.urlsplit(actual).path.rstrip("/")!=urllib.parse.urlsplit(o["url"]).path.rstrip("/") or any(urllib.parse.parse_qs(urllib.parse.urlsplit(actual).query).get(k)!=v for k,v in urllib.parse.parse_qs(urllib.parse.urlsplit(o["url"]).query).items() if k in ("show","propertyId")):status="redirected"
  elif data.startswith(b"%PDF"):status="reachable"
  else:
   if len(data)>docs.MAX_HTML:raise ValueError("HTML too large")
   soup=BeautifulSoup(data,"html.parser");status=classify(soup)
   if status=="reachable":
    fields=docs.detail_market_fields(soup,actual,o)
    values={r["value"] for r in fields.get("asking_price",[])}
    for key in ("unit_area_m2","land_area_m2","building_area_m2"):
     sizes={r["value"] for r in fields.get(key,[])}
     if len(sizes)==1:observed["observed_"+key]=next(iter(sizes))
    if len(values)==1:price=next(iter(values))
 except requests.HTTPError as e:
  http=e.response.status_code if e.response is not None else None
  status="missing_signal" if http in (404,410) else "blocked" if http in (401,403,429) else "unavailable"
 except (requests.RequestException,ValueError,OSError):status="unavailable"
 signal=status
 terminal=status in ("missing_signal","closed_signal","sold_signal")
 strikes=1 if terminal else 0
 if terminal and old.get("status") in ("missing_signal","closed_signal","sold_signal","closed"):
  strikes=old.get("closure_checks",1)
  try:
   if now-datetime.fromisoformat(old["checked_at"])>=timedelta(hours=6):strikes+=1
  except (KeyError,ValueError,TypeError):pass
 if terminal and strikes>=2:status="closed"
 v={"checked_at":now.isoformat(),"status":status,"closure_checks":strikes,"url":o["url"]}
 if terminal:
  v["first_closure_at"]=old.get("first_closure_at",now.isoformat()) if old.get("status") in ("missing_signal","closed_signal","sold_signal","closed") else now.isoformat()
  v["sold_label"]=signal=="sold_signal"
 if http is not None:v["http_status"]=http
 if price is not None:
  v["observed_asking_price"]=price
  prev=old.get("observed_asking_price")
  if prev and price<prev:v["price_drop_pct"]=round(100*(prev-price)/prev,1)
 v.update(observed)
 o["verification"]=v
 if status=="closed":o["archived"]=True;o["archive_reason"]="source_closed"
 elif status=="reachable" and o.get("archive_reason")=="source_closed":o["archived"]=False;o.pop("archive_reason",None)
 return status

def host_key(url):
 h=(urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")
 return "nieruchomosci-online.pl" if h.endswith(".nieruchomosci-online.pl") else h

def parse_time(s):
 try:return datetime.fromisoformat(s)
 except (TypeError,ValueError):return None

def verify_batch(offers,now,budget=150,limit=72,cooldowns=None):
 end=time.monotonic()+budget;queues=defaultdict(list)
 cool={k:v for k,v in (cooldowns or {}).items() if parse_time(v) and parse_time(v)>now}
 deferred=0
 seen=set()
 for o in offers:
  url=o.get("url","")
  if url in seen or not docs.safe_url(url) or o.get("outside_radius"):continue
  seen.add(url)
  if o.get("archived") and o.get("archive_reason")!="source_closed" and not market_offer(o):continue
  v=o.get("verification") or {}
  try:
   elapsed=now-datetime.fromisoformat(v["checked_at"])
   retry=timedelta(hours=6) if v.get("status") in ("missing_signal","closed_signal","sold_signal","blocked","unavailable") else timedelta(days=7 if v.get("status")=="closed" else 1)
   if v.get("status")=="closed" and o.get("last_seen_at","")>v.get("checked_at",""):retry=timedelta(hours=6)
   if elapsed<retry:continue
  except (KeyError,ValueError,TypeError):pass
  host=host_key(url)
  if host in cool:deferred+=1;continue
  queues[host].append(o)
 priority=lambda o:((o.get("verification") or {}).get("status") not in ("missing_signal","closed_signal","sold_signal"),(o.get("verification") or {}).get("checked_at",""),not bool(o.get("deadline")),o.get("discovered_at",""))
 for items in queues.values():items.sort(key=priority)
 chosen=defaultdict(list);remaining=sum(map(len,queues.values()))
 for i in range(limit):
  available=[h for h in queues if len(queues[h])>len(chosen[h])]
  if not available:break
  h=min(available,key=lambda h:(len(chosen[h]),priority(queues[h][len(chosen[h])])))
  chosen[h].append(queues[h][len(chosen[h])])
 def worker(pair):
  host,items=pair;counts=Counter();blocked=None
  for o in items:
   if time.monotonic()>end:break
   status=verify_one(o,now,end);counts[status]+=1
   if status=="blocked":
    blocked=(now+timedelta(hours=6 if o.get("verification",{}).get("http_status")==429 else 3)).isoformat()
    break
   time.sleep(.35)
  return host,counts,blocked
 counts=Counter()
 if chosen:
  with ThreadPoolExecutor(max_workers=min(4,len(chosen))) as pool:
   for host,c,blocked in pool.map(worker,chosen.items()):
    counts.update(c)
    if blocked:cool[host]=blocked
 return {"checked":sum(counts.values()),"results":dict(counts),"pending":max(0,remaining+deferred-sum(counts.values())),"host_cooldowns":cool,"checked_at":now.isoformat(),"limit":limit}

