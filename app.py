"""Radar Okazji PRO: public catalog is refreshed by GitHub Actions.
Render reads the latest published JSON independently of code deployments.
"""
import json
import time
import threading
import html
from datetime import datetime, timezone
from pathlib import Path
import requests
from flask import Flask, jsonify, Response
from radius_policy import filter_catalog
from offer_values import recover
from property_groups import mark_duplicates
from market_intelligence import comparables, quality_summary
from local_rank import local_rank
from catalog_guard import clean_catalog, safe_url, stamp
from freshness import catalog_age_minutes, discovery_freshness

RELEASE = "2026-12-25-newest-first"

BASE = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=str(BASE / "static"))
from radar_sync import install
install(app)
DATA_URL = "https://raw.githubusercontent.com/marchewka1988marcin-jpg/radar-okazji-pro/main/data/verified.json"
cache = {"value": None, "checked": 0, "last_error": None, "source": "unknown", "etag": None}
lock = threading.Lock()

def recover_catalog(data):
    data = filter_catalog(clean_catalog(data))
    for o in data.get('offers', []): recover(o)
    mark_duplicates(data.get('offers', []))
    comparables(data.get('offers', []))
    local_rank(data["offers"])
    for o in data.get('offers', []):
        if o.get('market_comparison') and (o.get('opportunity') or {}).get('basis') not in ('auction',):
            c=o['market_comparison'];old=o.get('opportunity') or {};o['opportunity']={**old,'score':round(min(100,max(0,50-c['relative_pct']*1.25))),'basis':'comparable','confidence':c['confidence'],'reasons':['Porównanie z medianą ofertową: '+o['comparable_basis']],'checks':old.get('checks',[])}
        elif (o.get('opportunity') or {}).get('basis')=='comparable':o['opportunity']={'score':None,'basis':'insufficient','confidence':'brak danych','reasons':['Brak odpowiedniej próby lub dane wymagają sprawdzenia.'],'checks':[]}
    data['source_health']={**(data.get('source_health') or {}),'data_quality':quality_summary(data.get('offers', []))}
    return data

def read_offers():
    with lock:
        if cache["value"] is not None and time.monotonic() - cache["checked"] < 60:
            if cache["last_error"]:
                return dict(cache["value"], warning="Wyświetlana jest kopia awaryjna; ponowienie pobrania po upływie czasu cache.")
            return cache["value"]
        try:
            headers={"User-Agent":"RadarOkazji/2.0"}
            if cache.get("etag"):headers["If-None-Match"]=cache["etag"]
            r=requests.get(DATA_URL,timeout=(3,8),headers=headers)
            if r.status_code==304 and cache["value"] is not None:
                cache.update(checked=time.monotonic(),last_error=None,source="github_raw")
                return cache["value"]
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, dict) or not isinstance(data.get("offers"), list):
                raise ValueError("Invalid JSON catalog")
            previous=stamp((cache.get("value") or {}).get("updated_at"))
            incoming=stamp(data.get("updated_at"))
            if not incoming or (previous and incoming < previous):
                raise ValueError("Brak aktualnej daty lub starszy katalog")
            data = recover_catalog(data)
            cache.update({"value": data, "checked": time.monotonic(),
                          "last_error": None, "source": "github_raw", "etag":r.headers.get("ETag")})
            return data
        except Exception as exc:
            cache["last_error"] = str(exc)[:240]
            cache["checked"] = time.monotonic()
            app.logger.warning("Fresh catalog temporarily unavailable: %s", exc)
            if cache["value"] is not None:
                cache["source"] = "stale_memory"
                return dict(cache["value"], warning="Nie można pobrać najnowszego katalogu; ostatnia zapisana kopia.")
            try:
                data = recover_catalog(json.loads((BASE / "data/verified.json").read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError, AttributeError, KeyError) as fallback_error:
                app.logger.warning("Invalid local backup: %s", fallback_error)
                data = {"offers": [], "updated_at": None, "status": "Dane chwilowo niedostępne"}
            cache.update({"value": data, "source": "local_backup"})
            return dict(data, warning="Wyświetlana jest kopia awaryjna, nie najnowszy katalog.")

# Keep the synchronous web worker responsive even on cold starts.
refreshing = threading.Lock()

def available_catalog():
    if (cache["value"] is None or time.monotonic() - cache["checked"] >= 60) and refreshing.acquire(False):
        def refresh():
            try:
                read_offers()
            except Exception:
                app.logger.exception("Catalog refresh failed")
            finally:
                refreshing.release()
        threading.Thread(target=refresh, daemon=True).start()
    data = cache["value"]
    if data and cache["last_error"]:
        return dict(data, warning="Wyświetlana jest kopia awaryjna.")
    return data

@app.get("/")
def index():
    """Server-side fallback cards remain readable without JavaScript."""
    data = available_catalog() or {'offers': []}
    template = (BASE / "static/index.html").read_text(encoding="utf-8")
    cards = []
    for o in data.get("offers", [])[:250]:
        url = str(o.get("url") or "")
        if not safe_url(url):
            continue
        title = html.escape(str(o.get("title") or "Ogłoszenie"))
        description = html.escape(str(o.get("description") or ""))
        source = html.escape(str(o.get("query") or ""))
        link = html.escape(url, quote=True)
        cards.append('<article class="card offer"><h3>' + title +
                     '</h3><p class="muted">' + description +
                     '</p><div class="small muted">' + source +
                     '</div><a href="' + link +
                     '" target="_blank" rel="noopener noreferrer">Otwórz ofertę ↗</a></article>')
    template = template.replace('<section id="results" aria-live="polite"></section>',
                                '<section id="results" aria-live="polite">' + "".join(cards) + '</section>')
    template = template.replace('id="count">0 wyników',
                                'id="count">' + str(len(cards)) + ' wyników')
    template = template.replace('Odczytuję aktualizację…',
                                'Dane: ' + html.escape(str(data.get("updated_at") or "brak daty")))
    return Response(template, mimetype="text/html",
                    headers={"Cache-Control": "no-store, max-age=0"})

@app.get("/health")
def health():
    data = available_catalog() or {'offers': []}
    ts = data.get("updated_at")
    now = datetime.now(timezone.utc)
    age_minutes = catalog_age_minutes(ts, now)
    freshness = discovery_freshness(data, cache["source"], cache["last_error"], now)
    response = jsonify({
        "release": RELEASE,
        "ok": freshness["fresh"],
        "fresh": freshness["fresh"],
        "state": freshness["state"],
        "discovery": freshness["phases"],
        "incomplete_sources": freshness["incomplete_sources"],
        # Compatibility: this is publication age, not discovery freshness.
        "age_hours": round(age_minutes / 60, 1) if age_minutes is not None else None,
        "updated_at": ts,
        "count": len(data.get("offers", [])),
        "source": cache["source"],
        "error": cache["last_error"],
        "source_health": data.get("source_health", {})
    })
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response

@app.get("/api/offers")
def offers():
    data = available_catalog() or {'offers': []}
    if not data.get("updated_at"):
        return jsonify({"preparing": True}), 202, {"Cache-Control": "no-store"}
    response = jsonify(dict(data, release=RELEASE))
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response
