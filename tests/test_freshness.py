import importlib.util
import pathlib
import shutil
import subprocess
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from freshness import discovery_freshness

NOW = datetime(2026, 12, 24, 2, 0, tzinfo=timezone.utc)


def catalog(public_at, market_at, warning=None):
    # The catalog has just been written by maintenance in all cases.
    return {"updated_at": "2026-12-24T01:59:00Z", "offers": [], "warning": warning,
            "source_health": {"pipeline": {"public_at": public_at, "market_at": market_at,
                                             "maintenance_at": "2026-12-24T01:59:00Z"}}}


class DiscoveryFreshness(unittest.TestCase):
    def test_public_only_does_not_refresh_market(self):
        d = catalog("2026-12-24T01:53:00Z", "2026-12-23T22:00:00Z")
        f = discovery_freshness(d, "github_raw", now=NOW)
        self.assertEqual(f["state"], "delayed")
        self.assertEqual(f["phases"]["public_at"]["status"], "current")
        self.assertEqual(f["phases"]["market_at"]["status"], "delayed")
        self.assertFalse(f["fresh"])

    def test_maintenance_does_not_refresh_discovery(self):
        f = discovery_freshness(catalog("2026-12-24T00:00:00Z", "2026-12-23T22:00:00Z"), "github_raw", now=NOW)
        self.assertFalse(f["fresh"])
        self.assertTrue(all(p["status"] == "delayed" for p in f["phases"].values()))

    def test_freshness_window_and_full_scan(self):
        f = discovery_freshness(catalog("2026-12-24T01:11:00Z", "2026-12-24T00:46:00Z"), "github_raw", now=NOW)
        self.assertTrue(f["fresh"])
        f = discovery_freshness(catalog("2026-12-24T00:45:00Z", "2026-12-24T00:00:00Z"), "github_raw", now=NOW)
        self.assertFalse(f["fresh"])

    def test_missing_bad_naive_or_future_date_is_not_fresh(self):
        for value in (None, "invalid", "2026-12-24T01:59:00", "2026-12-24T02:01:00Z"):
            with self.subTest(value=value):
                f = discovery_freshness(catalog(value, "2026-12-24T01:55:00Z"), "github_raw", now=NOW)
                self.assertEqual(f["state"], "unknown")
                self.assertFalse(f["fresh"])

    def test_partial_sources_are_not_success(self):
        d = catalog("2026-12-24T01:51:00Z", "2026-12-24T01:52:00Z")
        d["source_health"]["diagnostics"] = {"olx": {"status": "partial"}, "otodom": {"status": "hits"}, "bip": {"status": "error"}}
        f = discovery_freshness(d, "github_raw", now=NOW)
        self.assertEqual(f["state"], "partial")
        self.assertEqual(f["incomplete_sources"], ["bip", "olx"])
        self.assertFalse(f["fresh"])
        self.assertTrue(all(phase["status"] == "current" for phase in f["phases"].values()))

    def test_backup_warming_and_unavailable(self):
        d = catalog("2026-12-24T01:55:00Z", "2026-12-24T01:55:00Z")
        self.assertEqual(discovery_freshness(d, "stale_memory", "timeout", NOW)["state"], "backup")
        self.assertEqual(discovery_freshness({**d, "warning": "backup"}, "github_raw", now=NOW)["state"], "backup")
        self.assertEqual(discovery_freshness({}, "unknown", now=NOW)["state"], "warming_up")
        self.assertEqual(discovery_freshness({}, "local_backup", "timeout", NOW)["state"], "unavailable")

    @unittest.skipUnless(importlib.util.find_spec('flask') and importlib.util.find_spec('redis'), 'Web dependencies not installed')
    def test_health_and_offers_entry_points(self):
        import app
        with patch.object(app, 'available_catalog', return_value=None), patch.dict(app.cache, source='unknown', last_error=None):
            c = app.app.test_client()
            self.assertEqual(c.get('/health').json['state'], 'warming_up')
            self.assertEqual(c.get('/api/offers').status_code, 202)
        d = catalog('2026-12-24T01:53:00Z', '2026-12-23T22:00:00Z')
        with patch.object(app, 'available_catalog', return_value=d), patch.dict(app.cache, source='github_raw', last_error=None), patch.object(app, 'datetime') as clock:
            clock.now.return_value = NOW
            r = app.app.test_client().get('/health')
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.json['ok'])
            self.assertEqual(r.json['discovery']['market_at']['status'], 'delayed')
            self.assertEqual(r.json['updated_at'], d['updated_at'])
            self.assertEqual(app.app.test_client().get('/api/offers').json['source_health'], d['source_health'])

    @unittest.skipUnless(shutil.which('node'), 'Node required')
    def test_browser_phase_freshness(self):
        s = (pathlib.Path(__file__).resolve().parents[1] / 'static/index.html').read_text(encoding='utf-8')
        helper = s[s.index('function scanFreshness('):s.index('function scanStatus(')]
        script = """const assert=require('node:assert/strict');
        const now=Date.parse('2026-12-24T02:00:00Z');
        const d=(p,m)=>({updated_at:'2026-12-24T01:59:00Z',source_health:{pipeline:{public_at:p,market_at:m,maintenance_at:'2026-12-24T01:59:00Z'}}});
        const current=d('2026-12-24T01:11:00Z','2026-12-24T00:46:00Z');
        assert.equal(scanFreshness(current,now).good,true);
        assert.equal(scanFreshness(current,now,true).good,false);
        assert.equal(scanFreshness({...current,warning:'backup'},now).good,false);
        const publicOnly=scanFreshness(d('2026-12-24T01:53:00Z','2026-12-23T22:00:00Z'),now);
        assert.equal(publicOnly.good,false);assert.match(publicOnly.text,/przetargów: aktualny.*rynku: opóźniony/);
        assert.equal(scanFreshness(d('2026-12-24T00:45:00Z','2026-12-24T00:00:00Z'),now).good,false);
        assert.equal(scanFreshness(d(null,'2026-12-24T01:55:00Z'),now).good,false);
        assert.equal(scanFreshness(d('2026-12-24T01:59:00','2026-12-24T01:55:00Z'),now).good,false);
        assert.equal(scanFreshness(d('2026-12-24T02:01:00Z','2026-12-24T01:55:00Z'),now).good,false);
        current.source_health.diagnostics={olx:{status:'partial'}};
        assert.equal(scanFreshness(current,now).good,false);
        assert.match(scanFreshness(current,now).text,/Niepełny odczyt/);
        const badge={};const el=()=>badge;setFreshBadge('Trwa rozgrzewanie');assert.equal(badge.className,'chip warn');
        """
        subprocess.run(['node', '-e', helper + '\n' + script], check=True, capture_output=True, text=True)
