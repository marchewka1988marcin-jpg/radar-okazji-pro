"""Persistent listing observations, NOT a register of real-estate transactions."""
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
import math,re

MARKET={"olx.pl","otodom.pl","posrednik.pl","gratka.pl","morizon.pl","adresowo.pl","nieruchomosci-online.pl","sprzedajemy.pl"}
def market_offer(o):
 host=(urlsplit(o.get("url","")).hostname or "").lower()
 if not any(host==x or host.endswith("."+x) for x in MARKET):return False
 return not re.search(r'licytac|przetarg|syndyk|komornik|upadłoś|na wynajem|zamiana',str(o.get("title","")),re.I)

def stamp(s):
 try:
  d=datetime.fromisoformat(str(s).replace("Z","+00:00"))
  return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
 except (ValueError,TypeError):return None
def num(x):
 return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and x>0
def segment(o):
 t=str(o.get("title","")).lower()
 if re.search(r'\budzia[łl]|współwłasnoś',t):return "udzialy"
 if re.search(r'\brod\b|ogródek działkowy',t):return "rod"
 k=o.get("category") or "inne"
 if k=="dzialki":
  if re.search(r'\broln\w*|\bleśn\w*',t):return "grunty_rolne"
  if re.search(r'\brekreacyjn\w*',t):return "dzialki_rekreacyjne"
  if re.search(r'\b(?:inwestycyjn|usługow|przemysłow)\w*',t):return "dzialki_inwestycyjne"
  if re.search(r'\bbudowlan\w*',t) and not re.search(r'roln\w*|leśn\w*|rekreacyjn\w*|inwestycyjn\w*|usługow\w*|przemysłow\w*',t):return "dzialki_budowlane"
  return "dzialki_inne"
 if re.search(r'\blokal\w*\s+(?:użytkow\w*|usługow\w*|handlow\w*|biurow\w*)',t):return "lokale_uzytkowe"
 return k if k in ("mieszkania","domy") else "inne"

def comparison_features(o,kind):
 """Keep only explicitly labelled features; generic area is unsafe for houses."""
 t=str(o.get("title") or "")+" "+str(o.get("description") or "")
 result={}
 def unique(pattern):
  values={float(x.replace(",",".")) for x in re.findall(pattern,t,re.I)}
  return next(iter(values)) if len(values)==1 else None
 n=r'(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:m²|m2|m\^2)(?!\w)'
 for key,pattern in (
  ("land_area_m2",r'(?:pow(?:ierzchnia)?\.?\s+(?:działki|gruntu)|działka\s+o\s+powierzchni)\s*[:=-]?\s*'+n),
  ("building_area_m2",r'(?:pow(?:ierzchnia)?\.?\s+użytkowa\s+(?:domu|budynku)|powierzchnia\s+(?:domu|budynku))\s*[:=-]?\s*'+n),
  ("unit_area_m2",r'(?:pow(?:ierzchnia)?\.?\s+(?:użytkowa\s+)?(?:mieszkania|lokalu))\s*[:=-]?\s*'+n)):
  v=unique(pattern)
  if num(v):result[key]=v
 a=o.get("document_analysis") or {}
 if a.get("status") not in ("unavailable","unreadable") and not a.get("limited"):
  for key in ("land_area_m2","unit_area_m2"):
   if key in a.get("conflicts",[]):continue
   if key=="unit_area_m2" and kind not in ("mieszkania","lokale_uzytkowe"):continue
   if key=="land_area_m2" and not (kind.startswith("dzialki_") or kind in ("grunty_rolne","domy")):continue
   vals={x["value"] for x in a.get("fields",{}).get(key,[]) if x.get("method")!="ocr" and num(x.get("value"))}
   if len(vals)==1:result[key]=next(iter(vals))
 rooms=unique(r'\b(\d{1,2})\s*(?:pokoje|pokoi|pokój|pokojowe)\b')
 if num(rooms) and rooms<=30:result["rooms"]=int(rooms)
 year=unique(r'\b(?:rok budowy|wybudowan[oy])\s*[:=-]?\s*((?:18|19|20)\d{2})\b')
 if num(year):result["year_built"]=int(year)
 return result

def update_history(previous,offers,now,eligible):
 """Maintain a compact independent ledger, including confirmed removals.
 Mere absence from a search result, timeout, radius exclusion or age is not removal.
 """
 prev=previous if isinstance(previous,dict) else {}
 rows={x["url"]:dict(x) for x in prev.get("records",[]) if isinstance(x,dict) and x.get("url")}
 for o in offers:
  if not market_offer(o) or not o.get("geo",{}).get("radius_checked"):continue
  url=o["url"];old=rows.get(url,{})
  r=dict(old)
  for k in ("url","title","source","category","location","location_raw","location_aliases","geo","duplicate_group"):
   if o.get(k) is not None:r[k]=o[k]
  # Retain short address evidence needed by the geographic gate, no full ad text.
  desc=str(o.get("description") or "")[:1200]
  if desc:r["description"]=desc
  r["segment"]=segment(o)
  r["comparison_features"]={**(r.get("comparison_features") or {}),**comparison_features(o,r["segment"])}
  r.setdefault("first_observed_at",o.get("discovered_at") or now.isoformat())
  r["last_observed_at"]=max(filter(None,[r.get("last_observed_at"),o.get("last_seen_at"),o.get("discovered_at")]),default=now.isoformat())
  r["last_tracked_at"]=now.isoformat()
  v=o.get("verification") or {}; checked=v.get("checked_at")
  prior=r.get("verification_checked_at")
  fresh=bool(stamp(checked) and (not stamp(prior) or stamp(checked)>stamp(prior)))
  if num(o.get("area_m2")):r["area_m2"]=o["area_m2"]
  # Only last actual advertised asking price, never appraisal or starting bid.
  observations=[]
  if o.get("price_kind")=="asking" and num(o.get("price_pln")):
   observations += [{"at":x.get("at"),"price_pln":x.get("price_pln")} for x in o.get("price_history",[]) if stamp(x.get("at")) and num(x.get("price_pln"))]
   if not observations:observations.append({"at":o.get("last_seen_at") or r["first_observed_at"],"price_pln":o["price_pln"]})
  if v.get("status")=="reachable" and num(v.get("observed_asking_price")) and stamp(checked):
   observations.append({"at":checked,"price_pln":v["observed_asking_price"]})
  history={x["at"]:x["price_pln"] for x in r.get("price_history",[]) if stamp(x.get("at")) and num(x.get("price_pln"))}
  for x in observations:
   if stamp(x.get("at")):history[x["at"]]=x["price_pln"]
  ordered=sorted(history.items(),key=lambda x:stamp(x[0]))
  compact=[]
  for at,p in ordered:
   if not compact or p!=compact[-1]["price_pln"]:compact.append({"at":at,"price_pln":p})
  if compact:
   # Preserve original first price and the latest changes.
   r["price_history"]=compact if len(compact)<=100 else compact[:1]+compact[-99:]
   r["first_price_pln"]=compact[0]["price_pln"]
   r["last_price_pln"]=compact[-1]["price_pln"]
   r["last_price_at"]=max(ordered,key=lambda x:stamp(x[0]))[0]
  r.setdefault("status","watching")
  if fresh:
   r["verification_checked_at"]=checked
   r["verification"]=dict(v)
   status=v.get("status")
   r["last_check_status"]=status
   if status=="reachable":
    r["last_reachable_at"]=checked
    if r["status"] in ("missing","sold_marked","suspect","pending_return"):
     r["last_returned_at"]=checked
     r["status"]="returned"
     for k in ("first_missing_at","disappeared_at","closure_evidence"):r.pop(k,None)
   elif status in ("missing_signal","closed_signal","sold_signal"):
    if r["status"] not in ("missing","sold_marked"):
     r["status"]="suspect";r.setdefault("first_missing_at",v.get("first_closure_at") or checked)
   elif status=="closed" and v.get("closure_checks",0)>=2:
    r.setdefault("first_missing_at",v.get("first_closure_at") or checked)
    if r["status"]=="pending_return":r["disappeared_at"]=checked
    r.setdefault("disappeared_at",checked)
    r["status"]="sold_marked" if v.get("sold_label") else "missing"
    r["closure_evidence"]="source_sold_label" if v.get("sold_label") else ("http_"+str(v["http_status"]) if v.get("http_status") in (404,410) else "source_inactive")
   # Temporary failures do not transform a listing into a sale.
  if r["status"] in ("missing","sold_marked") and stamp(r.get("last_observed_at")) and stamp(r.get("disappeared_at")) and stamp(r["last_observed_at"])>stamp(r["disappeared_at"]):
   r["status"]="pending_return"
  rows[url]=r
 # Keep closed observations for 24 months, open history for 180 days since
 # last tracking. Do not lose older removals merely because the active cap is hit.
 cutoff=now-timedelta(days=730);open_cutoff=now-timedelta(days=180)
 kept=[]
 for r in rows.values():
  event=stamp(r.get("disappeared_at"));tracked=stamp(r.get("last_tracked_at"))
  if event and event>=cutoff or tracked and tracked>=open_cutoff:kept.append(r)
 kept.sort(key=lambda r:r.get("disappeared_at") or r.get("last_tracked_at") or "",reverse=True)
 return {"version":1,"updated_at":now.isoformat(),"retention_days":730,"records":kept[:15000]}

def detached_checks(previous,offers,geo,eligible,now):
 """Continue checking ledger entries even after eviction from the active cap."""
 known={o["url"] for o in offers if o.get("url")}
 queue=[]
 for r in (previous or {}).get("records",[]):
  if r.get("url") in known or r.get("status") in ("missing","sold_marked"):continue
  observed=stamp(r.get("last_observed_at"))
  if not observed or now-observed>timedelta(days=180):continue
  try:g,_=eligible(r,geo)
  except (TypeError,KeyError,ValueError):continue
  if not g:continue
  o=dict(r,geo=g,archived=False,discovered_at=r.get("first_observed_at"),last_seen_at=r.get("last_observed_at"),outside_radius=False)
  if num(r.get("last_price_pln")):o["price_kind"]="asking";o["price_pln"]=r["last_price_pln"]
  queue.append(o)
 return queue

def public_history(data,eligible):
 """Reapply 50 km rule even to history. Publish only lifecycle observations."""
 geo=data.get("geography") or {};history=data.get("market_history") or {}
 result=[];tracked=0
 for r in history.get("records",[]):
  try:g,_=eligible(r,geo)
  except (TypeError,KeyError,ValueError):continue
  if not g:continue
  tracked+=1
  if r.get("status") in ("missing","sold_marked","suspect","pending_return","returned"):
   result.append(dict(r,geo=g))
 return {"version":1,"updated_at":history.get("updated_at"),"retention_days":history.get("retention_days",730),"tracked":tracked,"records":result}
