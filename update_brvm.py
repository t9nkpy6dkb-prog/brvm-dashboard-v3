#!/usr/bin/env python3
"""BRVM V3 updater. Fail closed: never invent a quote, a date or a fundamental."""
import csv
import json
import logging
import os
import re
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data.json'
HISTORY = ROOT / 'history.json'
FUND = ROOT / 'fundamentals.json'
FUND_CSV = ROOT / 'fundamentals_verified.csv'
URLS = [
    'https://www.brvm.org/fr/cours-actions/0',
    'https://www.brvm.org/fr/cours-actions/0?page=1',
]
HEADERS = {'User-Agent': 'BRVM-Analytics-V3/1.0 (public market data; GitHub Actions)', 'Accept-Language': 'fr-FR,fr;q=0.9'}
LOG = logging.getLogger('brvm')


def read_json(path, default):
    if not path.exists():
        return default
    with path.open(encoding='utf-8') as f:
        return json.load(f)


def write_json(path, value):
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=ROOT, delete=False, suffix='.tmp') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write('\n')
        name = f.name
    os.replace(name, path)


def parse_number(value):
    """French/English market number, None for missing, never zero as a default."""
    if value is None:
        return None
    s = str(value).strip().replace('\u202f', '').replace('\xa0', '').replace(' ', '').replace('%', '')
    if not s or s in ('-', '--', 'N/D', 'ND', '—'):
        return None
    s = re.sub(r'[^0-9,.-]', '', s)
    if ',' in s and '.' in s:
        s = s.replace('.', '').replace(',', '.') if s.rfind(',') > s.rfind('.') else s.replace(',', '')
    elif ',' in s:
        s = s.replace(',', '.') if s.count(',') == 1 and len(s.split(',')[-1]) <= 2 else s.replace(',', '')
    elif s.count('.') > 1:
        s = s.replace('.', '')
    try:
        result = float(s)
        return result if abs(result) < 1e15 else None
    except ValueError:
        return None


def normalize_header(text):
    import unicodedata
    text = unicodedata.normalize('NFKD', text.lower())
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in text if not unicodedata.combining(c))).strip()


def header_kind(text):
    h = normalize_header(text)
    if any(t in h for t in ('symbole', 'code valeur', 'code titre', 'ticker')) or h == 'code':
        return 'code'
    if any(t in h for t in ('designation', 'societe', 'valeur', 'titre')) and not any(t in h for t in ('code', 'variation')):
        return 'name'
    if 'volume' in h or 'quantite' in h or 'titres echanges' in h:
        return 'volume'
    if any(t in h for t in ('cours cloture', 'cours de cloture', 'dernier cours', 'cours actuel', 'cours du jour')) or h in ('cloture', 'cours'):
        return 'price'
    if 'variation' in h or 'var ' in h or h == 'var':
        return 'change'
    return None


def extract_table(table):
    rows = table.find_all('tr')
    if not rows:
        return {}
    mapping = None
    result = {}
    for row in rows:
        cells = row.find_all(['th', 'td'])
        if not cells:
            continue
        texts = [c.get_text(' ', strip=True) for c in cells]
        candidate = {header_kind(t): i for i, t in enumerate(texts) if header_kind(t)}
        if 'code' in candidate and 'price' in candidate and len(candidate) >= 3:
            mapping = candidate
            continue
        if mapping is None:
            continue
        if max(mapping.values()) >= len(texts):
            continue
        code = texts[mapping['code']].strip().upper()
        if not re.fullmatch(r'[A-Z0-9]{3,7}', code):
            continue
        price = parse_number(texts[mapping['price']])
        if price is None or price <= 0:
            continue
        item = {'price': price}
        for field in ('name', 'volume', 'change'):
            if field in mapping:
                value = texts[mapping[field]] if field == 'name' else parse_number(texts[mapping[field]])
                if value is not None:
                    item[field] = value
        if 'change' in item and not -100 <= item['change'] <= 100:
            item.pop('change')
        if 'volume' in item and item['volume'] < 0:
            item.pop('volume')
        result[code] = item
    return result


def scrape(session):
    merged = {}
    for url in URLS:
        try:
            response = session.get(url, headers=HEADERS, timeout=25)
            response.raise_for_status()
            if urlparse(response.url).hostname not in ('brvm.org', 'www.brvm.org'):
                raise ValueError('Redirection hors BRVM')
            soup = BeautifulSoup(response.text, 'html.parser')
            found = {}
            for table in soup.find_all('table'):
                found.update(extract_table(table))
            LOG.info('%s: %d cours interpretes', url, len(found))
            merged.update(found)
        except (requests.RequestException, ValueError) as exc:
            LOG.warning('Source indisponible: %s: %s', url, exc)
    return merged


def update_fundamentals():
    """Only explicit, sourced manual CSV. No fabricated annual statements."""
    if not FUND_CSV.exists():
        return False
    original = read_json(FUND, {'schema_version': 1, 'stocks': {}})
    records = original.setdefault('stocks', {})
    allowed = ('revenue', 'net_income', 'equity', 'eps', 'dividend', 'roe', 'pb', 'net_margin', 'payout')
    changed = 0
    with FUND_CSV.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            code = (row.get('code') or '').strip().upper()
            source = (row.get('source') or '').strip()
            year_text = (row.get('year') or '').strip()
            if not re.fullmatch(r'[A-Z0-9]{3,7}', code) or not re.fullmatch(r'20\d\d', year_text) or not source:
                LOG.warning('Exercice ignore: code, annee ou source manquante')
                continue
            record = {'year': int(year_text), 'source': source}
            for key in allowed:
                record[key] = parse_number(row.get(key))
            entries = records.setdefault(code, [])
            entries[:] = [x for x in entries if int(x.get('year', 0)) != record['year']]
            entries.append(record)
            entries.sort(key=lambda x: int(x['year']), reverse=True)
            changed += 1
    if changed:
        write_json(FUND, original)
    LOG.info('%d exercices importes depuis CSV source', changed)
    return bool(changed)


def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    old = read_json(DATA, {'stocks': []})
    stock_map = {s['code']: dict(s) for s in old.get('stocks', []) if s.get('code')}
    hist = read_json(HISTORY, {'schema_version': 1, 'stocks': {}})
    series = hist.setdefault('stocks', {})
    live = scrape(requests.Session())
    # A single malformed page must not overwrite an entire market snapshot.
    min_count = int(os.environ.get('BRVM_MIN_QUOTES', '20'))
    if len(live) < min_count:
        LOG.error('Seulement %d cours valides (minimum %d). Aucun cours modifie.', len(live), min_count)
        update_fundamentals()
        return 1  # Alert via failed GitHub Action; previous data remain intact.
    today = datetime.now(timezone.utc).date().isoformat()  # Observation date, not asserted exchange-session date.
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    for code, quote in live.items():
        if code not in stock_map:
            stock_map[code] = {'code': code, 'name': quote.get('name', code), 'sector': 'Autre', 'country': 'UEMOA', 'per': None, 'yield': None, 'rsi': None}
        s = stock_map[code]
        for field in ('price', 'change', 'volume'):
            if field in quote:
                s[field] = quote[field]
        if quote.get('name'):
            s['name'] = quote['name']
        s['observed_at_date'] = today
        s['quote_source'] = 'https://www.brvm.org/fr/cours-actions/0'
        # One observed snapshot per UTC day. Not proof of an exchange-session date.
        history = series.setdefault(code, [])
        history = [x for x in history if x.get('date') != today]
        point = {'date': today, 'close': quote['price']}
        if 'volume' in quote:
            point['volume'] = quote['volume']
        history.append(point)
        history.sort(key=lambda x: x['date'])
        series[code] = history[-1500:]
    # RSI from real dated observations only, with >= 15 closes.
    for code, s in stock_map.items():
        values = [p.get('close') for p in series.get(code, []) if isinstance(p.get('close'), (int, float))]
        if len(values) < 15:
            s['rsi'] = None
            continue
        diffs = [values[i] - values[i-1] for i in range(1, len(values))]
        gain = sum(max(x, 0) for x in diffs[:14])/14
        loss = sum(max(-x, 0) for x in diffs[:14])/14
        for d in diffs[14:]:
            gain = (gain*13 + max(d, 0))/14
            loss = (loss*13 + max(-d, 0))/14
        s['rsi'] = round(100-100/(1+gain/loss), 2) if loss else (100.0 if gain else 50.0)
    payload = {'updated_at': now, 'quote_count': len(live), 'source': 'BRVM official website, parsed HTML', 'stocks': sorted(stock_map.values(), key=lambda x: x['code'])}
    write_json(DATA, payload)
    write_json(HISTORY, hist)
    update_fundamentals()
    LOG.info('Mis a jour: %d cours; %d societes au total', len(live), len(stock_map))
    return 0


if __name__ == '__main__':
    sys.exit(main())
