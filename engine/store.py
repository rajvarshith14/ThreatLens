import json
import sqlite3
from contextlib import closing
from datetime import datetime
from . import DATA


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


class Store:
    def __init__(self, root=DATA):
        self.root = root
        (root / 'recordings').mkdir(parents=True, exist_ok=True)
        self.path = root / 'threatlens.sqlite'
        with closing(sqlite3.connect(self.path)) as db:
            if db.execute('pragma user_version').fetchone()[0] > 1:
                raise RuntimeError('Newer database version. Upgrade ThreatLens.')
            db.executescript("""
                pragma journal_mode=WAL;
                begin immediate;
                create table if not exists users(name text primary key, password text, role text, enabled int);
                create table if not exists audit(time text, actor text, action text, incident text, before text, after text);
                create table if not exists settings(id integer primary key, data text);
                create table if not exists incidents(
                    id text primary key, time text, source text, position real, category text,
                    severity text, detail text, status text, notes text, collection text);
                create table if not exists files(incident text, name text, path text, hash text,
                    size integer, time text, private integer, primary key(incident,name));
                create table if not exists samples(time text, source text, position real,
                    people int, objects int, fps real, latency real, density real, paths text);
                create index if not exists sampled on samples(time);
                create index if not exists detected on incidents(time);
                pragma user_version=1;
                commit;
            """)

    def sql(self, query, *args):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(query, args)]

    def log(self, actor, action, incident='', before='', after=''):
        self.sql('insert into audit values(?,?,?,?,?,?)', now(), actor, action, incident,
                 str(before), str(after))

    def system(self, message):
        self.log('system', 'Information', after=message)

    def incident(self, key):
        rows = self.sql('select * from incidents where id=?', key)
        if not rows:
            raise ValueError('Unknown incident')
        row = rows[0]
        row['detail'] = json.loads(row['detail'])
        row['files'] = self.sql('select * from files where incident=?', key)
        return row
