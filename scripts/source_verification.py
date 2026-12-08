"""Public-source discovery and bounded, conservative lifecycle checks."""
import re,time,urllib.parse
from datetime import datetime,timedelta
from collections import Counter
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
 ("Morizon","https://www.morizon.pl/nieruchomosci/czestochowski/gmina-blachownia/"),
 ("Morizon","https://www.morizon.pl/nieruchomosci/czestochowski/"),
 ("Morizon","https://www.morizon.pl/nieruchomosci/lubliniecki/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-blachownia/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-herby/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-kochanowice/"),
 ("Adresowo","https://adresowo.pl/nieruchomosci/gmina-konopiska/"),
 ("AMW","https://amw.com.pl/pl/nieruchomosci/przetargi-nieruchomosci"),
 ("Otoprzetargi","https://www.otoprzetargi.pl/nieruchomosci"),
 ("IAS Katowice — archiwum","https://www.gov.pl/web/ias-katowice/obwieszczenia-o-licytacjach"),
 ("BIP Konopiska","https://www.bip.konopiska.pl/aktualnosci"),
]
MANUAL=[
 {"name":"eLicytacje KAS","url":"https://elicytacje.mf.gov.pl/","status":"manual","note":"Nowy portal od 1.07.2026; brak potwierdzonego odczytu listy."},
 {"name":"KOWR","url":"https://www.nieruchomoscikowr.gov.pl/","status":"manual","note":"Potrzebny dedykowany adapter."},
 {"name":"KRZ","url":"https://krz.ms.gov.pl/","status":"manual","note":"Brak potwierdzonego odczytu automatycznego."},
]
def detail(source,link):
 p=urllib.parse.urlsplit(link);h=p.hostname or "";v=p.path
 if source=="Nieruchomosci-online":return h.endswith(".nieruchomosci-online.pl") and bool(re.search(r'/\d+\.html$',v))
 if source=="Morizon":return h in ("morizon.pl","www.morizon.pl") and v.startswith("/oferta/sprzedaz-")
 if source=="Adresowo":return h in ("adresowo.pl","www.adresowo.pl") and v.startswith("/o/")
 if source=="Otoprzetargi":return h in ("otoprzetargi.pl","www.otoprzetargi.pl") and bool(re.fullmatch(r"/nieruchomosci/[^/]+",v))
 if source=="AMW":return h in ("amw.com.pl","www.amw.com.pl") and bool(re.search(r'/przetargi-nieruchomosci/[^/]+-\d+$',v))
 if source.startswith("IAS"):return h=="www.gov.pl" and v.startswith("/web/ias-katowice/") and v!="/web/ias-katowice/obwieszczenia-o-licytacjach"
 if source=="BIP Konopiska":return h in ("bip.konopiska.pl","www.bip.konopiska.pl") and bool(re.search(r'/aktualnosci/[^/]+/\d+$',v))
 return False

def cards(soup,source,url,resolve,geo,now):
 seen=set()
 for a in soup.select("a[href]"):
  p=urllib.parse.urlsplit(urllib.parse.urljoin(url,a["href"]))
  link=urllib.parse.urlunsplit((p.scheme,p.netloc,p.path,"",""))
  if link in seen or not docs.safe_url(link) or not detail(source,link):continue
  title=" ".join(a.stripped_strings)
  if len(title)<8:continue
  card=a
  for parent in list(a.parents)[:4]:
   if parent.name in ("body","html","main","ul"):break
   unique={urllib.parse.urlsplit(urllib.parse.urljoin(url,q["href"])).path for q in parent.select("a[href]") if detail(source,urllib.parse.urljoin(url,q["href"]))}
   if len(unique)>1 or len(parent.get_text(" ",strip=True))>1600:break
   card=parent
  text=" ".join(card.stripped_strings)
  if source in ("Adresowo","Otoprzetargi","AMW") and not re.search(r'sprzedaż|sprzedam|syndyk',text,re.I):continue
  if re.search(r'\b(?:wynajem|na wynajem|najem|dzierżawa|odwołanie|unieważnienie|wynik przetargu)\b',title,re.I):continue
  if source.startswith(("IAS","BIP")) and not (re.search(r'licytac|przetarg|sprzedaż|zbyci',title,re.I) and re.search(r'nieruchom|działk|grunt|lokal',title,re.I)):continue
  location=resolve({"title":title})
  if not location:
   m=re.search(r'(?:Miejscowość|Gmina)\s*:\s*([^,;·]{2,45})',text,re.I)
   if m:location=resolve({"location_raw":m[1].strip(),"title":title})
  if not location and source=="Nieruchomosci-online":
   # Explicit locality in compact card, never just the search page address.
   for name in sorted(geo.get("places",{}),key=len,reverse=True):
    if re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',text,re.I):
     location=resolve({"title":text[:500]});break
  if not location and source=="BIP Konopiska":location="Konopiska"
  if not location:continue
  g=geo.get("places",{}).get(location)
  if g and g.get("distance_km",999)>50:continue
  seen.add(link)
  kind="mieszkania" if re.search(r'mieszkan|apartament|kawalerka',title,re.I) else "domy" if re.search(r'\bdom\b|domy|domu',title,re.I) else "dzialki" if re.search(r'działk|grunt',title,re.I) else ""
  yield {"title":title[:220],"url":link,"description":text[:500],"source":source,"query":"Publiczna lista — "+source,"category":kind,"location_raw":location,"verified_at":None,"discovered_at":now.isoformat()}

def scan_sources(geo,resolve,slot,now,budget=65):
 end=time.monotonic()+budget;hits=[];report=[]
 selected=[]
 for name in ("Nieruchomosci-online","Morizon","Adresowo"):
  family=[x for x in LISTS if x[0]==name]
  selected+=[family[0],family[1+slot%(len(family)-1)]]
 selected += LISTS[-4:]
 for name,url in selected:
  if time.monotonic()>end:
   report.append({"name":name,"url":url,"status":"deferred","count":0});continue
  try:
   data,actual,_=docs.download(url,end)
   if len(data)>docs.MAX_HTML:raise ValueError("HTML too large")
   found=list(cards(BeautifulSoup(data,"html.parser"),name,actual,resolve,geo,now))
   hits+=found;report.append({"name":name,"url":url,"status":"hits" if found else "empty","count":len(found)})
  except (requests.RequestException,ValueError,OSError) as exc:report.append({"name":name,"url":url,"status":"error","count":0,"note":type(exc).__name__})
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
 old=o.get("verification") or {};status="unknown";http=None;price=None
 try:
  data,actual,_=fetch(o["url"],deadline)
  if urllib.parse.urlsplit(actual).path.rstrip("/")!=urllib.parse.urlsplit(o["url"]).path.rstrip("/"):status="redirected"
  elif data.startswith(b"%PDF"):status="reachable"
  else:
   if len(data)>docs.MAX_HTML:raise ValueError("HTML too large")
   soup=BeautifulSoup(data,"html.parser");status=classify(soup)
   if status=="reachable":
    values={r["value"] for r in docs.structured_market(soup,actual).get("asking_price",[])}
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
 o["verification"]=v
 if status=="closed":o["archived"]=True;o["archive_reason"]="source_closed"
 elif status=="reachable" and o.get("archive_reason")=="source_closed":o["archived"]=False;o.pop("archive_reason",None)
 return status

def verify_batch(offers,now,budget=110,limit=36):
 end=time.monotonic()+budget;queue=[]
 for o in offers:
  if not docs.safe_url(o.get("url","")) or o.get("outside_radius"):continue
  if o.get("archived") and o.get("archive_reason")!="source_closed":
   if not market_offer(o):continue
  v=o.get("verification") or {}
  try:
   elapsed=now-datetime.fromisoformat(v["checked_at"])
   retry=timedelta(hours=6) if v.get("status") in ("missing_signal","closed_signal","sold_signal") else timedelta(days=7 if v.get("status")=="closed" else 1)
   if v.get("status")=="closed" and o.get("last_seen_at","")>v.get("checked_at",""):retry=timedelta(hours=6)
   if elapsed<retry:continue
  except (KeyError,ValueError,TypeError):pass
  queue.append(o)
 queue.sort(key=lambda o:((o.get("verification") or {}).get("status") not in ("missing_signal","closed_signal","sold_signal"),(o.get("verification") or {}).get("checked_at",""),not bool(o.get("deadline")),o.get("discovered_at","")))
 counts=Counter()
 for o in queue[:limit]:
  if time.monotonic()>end:break
  counts[verify_one(o,now,end)]+=1
  time.sleep(.15)
 return {"checked":sum(counts.values()),"results":dict(counts),"pending":max(0,len(queue)-sum(counts.values()))}
