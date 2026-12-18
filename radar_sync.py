"""Encrypted, versioned relay. Decryption keys stay on paired devices."""
import hashlib
import os
import re
import secrets
from flask import request, jsonify
from redis import Redis
from redis.exceptions import RedisError, WatchError

def install(app, db=None):
    if db is None and os.getenv("RADAR_SYNC_URL"):
        db = Redis.from_url(os.environ["RADAR_SYNC_URL"], socket_connect_timeout=2,
                            socket_timeout=2, decode_responses=True, retry_on_timeout=False)

    if db is not None:
        try:
            if db.ping():
                print("Radar sync: storage connected", flush=True)
        except RedisError:
            app.logger.warning("Sync storage unavailable at startup")

    @app.post("/api/sync")
    def sync():
        def respond(status, **fields):
            return jsonify(fields), status, {"Cache-Control": "no-store"}
        if db is None:
            return respond(503)
        if not request.is_json or request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return respond(403)
        if not request.content_length or request.content_length > 2_000_000:
            return respond(413)
        obj = request.get_json(silent=True)
        if not isinstance(obj, dict) or not re.fullmatch('[a-f0-9]{64}', str(obj.get('token',''))):
            return respond(400)
        key = 'radar:v1:' + hashlib.sha256(obj['token'].encode()).hexdigest()
        try:
            if "box" not in obj:
                val = db.get(key)
                if not val:
                    return respond(200, version="", box="")
                version, box = val.split(":", 1)
                return respond(200, version=version, box=box)
            box = obj["box"]
            if not isinstance(box, str) or not re.fullmatch(r'[A-Za-z0-9+/=]{40,}', box):
                return respond(400)
            with db.pipeline() as pipe:
                pipe.watch(key)
                val = pipe.get(key) or ""
                if val.partition(":")[0] != obj.get("version"):
                    return respond(409)
                if not val:
                    # Bound new namespaces on this single-purpose, small free instance.
                    if db.dbsize() >= 64:
                        return respond(429)
                version = secrets.token_hex(16)
                pipe.multi()
                pipe.set(key, version + ":" + box, ex=90*86400)
                pipe.execute()
            return respond(200, version=version)
        except WatchError:
            return respond(409)
        except RedisError:
            return respond(503)
