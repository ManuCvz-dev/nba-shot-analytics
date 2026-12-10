"""Fetch release assets before database initialization; never overwrite local data."""
import os
import shutil
import sqlite3
import tempfile
import urllib.request
from pathlib import Path
from threading import Lock

BASE = 'https://github.com/ManuCvz-dev/nba-shot-analytics/releases/download/v7.0-data/'
ASSETS = ('shots.sqlite', 'history_summary_v6184.sqlite')
LOCK = Lock()

def fetch(root, name, progress=lambda *args: None):
    dest = Path(root) / name
    if dest.exists():
        return False
    tmp = None
    try:
        request = urllib.request.Request(BASE + name, headers={'User-Agent': 'NBA-Shot-Analytics'})
        with urllib.request.urlopen(request, timeout=120) as response:
            total = int(response.headers.get('Content-Length') or 0)
            if total and shutil.disk_usage(root).free < total + 64*1024**2:
                raise OSError('Insufficient disk space for ' + name)
            with tempfile.NamedTemporaryFile(dir=root, suffix='.part', delete=False) as f:
                tmp = Path(f.name)
                count = 0
                while True:
                    chunk = response.read(1024*1024)
                    if not chunk: break
                    f.write(chunk); count += len(chunk)
                    progress(name, count, total)
            if total and count != total:
                raise OSError('Incomplete download: ' + name)
        with tmp.open('rb') as f:
            if f.read(16) != b'SQLite format 3\x00':
                raise ValueError('Invalid SQLite file: ' + name)
        with sqlite3.connect(tmp.resolve().as_uri()+'?mode=ro', uri=True) as c:
            table = 'shots' if name == ASSETS[0] else 'metadata'
            c.execute('SELECT 1 FROM '+table+' LIMIT 1').fetchone()
        os.replace(tmp, dest)
        return True
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)

def ensure_assets(root, progress=lambda *args: None):
    with LOCK:
        for name in ASSETS:
            fetch(root, name, progress)
