"""Atomic fixed-window limits; identifiers are keyed hashes, not raw emails."""
import hashlib
import hmac
import time
from flask import current_app, request, flash, render_template
from sqlalchemy import delete, case
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.extensions import db
from app.models import AuthRateLimit


def limit_auth(action, email, template, title):
    window = 900
    now = int(time.time())
    bucket = now // window
    ip = request.remote_addr or 'unknown'
    secret = current_app.secret_key
    if isinstance(secret, str):
        secret = secret.encode()
    limits = current_app.config['AUTH_RATE_LIMITS'][action]
    keys = [(ip, limits[0]), (ip + '\0' + email, limits[1])]
    table = AuthRateLimit.__table__
    with db.engine.begin() as conn:
        insert = {'postgresql': pg_insert, 'sqlite': sqlite_insert}[conn.dialect.name]
        conn.execute(delete(table).where(table.c.bucket < bucket - 1))
        blocked = False
        for scope, (identity, maximum) in enumerate(keys):
            key = hmac.new(secret, f'{action}:{scope}:{identity}'.encode(), hashlib.sha256).hexdigest()
            stmt = insert(table).values(key=key, bucket=bucket, attempts=1)
            stmt = stmt.on_conflict_do_update(index_elements=['key'], set_={
                'bucket': bucket,
                'attempts': case((table.c.bucket != bucket, 1),
                                 (table.c.attempts < maximum + 1, table.c.attempts + 1),
                                 else_=table.c.attempts)
            }).returning(table.c.attempts)
            blocked |= conn.execute(stmt).scalar_one() > maximum
            if blocked:
                break
    if blocked:
        flash('Слишком много запросов. Попробуй позже.', 'error')
        return render_template(template, page_title=title), 429, {'Retry-After': str(window - now % window), 'Cache-Control': 'no-store'}
    return None
