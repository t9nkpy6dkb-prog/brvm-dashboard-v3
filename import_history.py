"""Import historical BRVM closes from published per-symbol CSV files."""
import csv
import io
import json
import logging
import os
import re
import tempfile
from datetime import date
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent
BASE = 'https://brvmdata.com/telechargements/actions/{}.csv'
DATE_KEYS = ('session_date', 'trading_date', 'date', 'Date')
PRICE_KEYS = ('close_adjusted', 'adjusted_close', 'close_adj', 'close_price_adjusted', 'close', 'close_price', 'Close')
VOLUME_KEYS = ('volume', 'Volume', 'traded_volume')

def parse_csv(text):
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    fields = reader.fieldnames or []
    dk = next((k for k in DATE_KEYS if k in fields), None)
    pk = next((k for k in PRICE_KEYS if k in fields), None)
    vk = next((k for k in VOLUME_KEYS if k in fields), None)
    if not dk or not pk:
        raise ValueError('Unknown CSV columns: '+str(fields))
    rows = {}
    for r in reader:
        d = str(r.get(dk) or '')[:10]
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',d) or date.fromisoformat(d)>date.today():
                continue
            p = float(str(r.get(pk) or '').strip())
            if not 0<p<1e12:continue
            item={'date':d,'close':p}
            if vk and r.get(vk):
                v=float(r[vk]);
                if v>=0:item['volume']=int(v)
            rows[d]=item
        except (ValueError,TypeError):
            continue
    return [rows[k] for k in sorted(rows)],pk

def main():
    logging.basicConfig(level=logging.INFO,format='%(levelname)s %(message)s')
    stocks=json.loads((ROOT/'data.json').read_text(encoding='utf-8'))['stocks']
    codes=sorted({x['code'] for x in stocks if re.fullmatch('[A-Z0-9]{3,7}',x['code'])})
    path=ROOT/'history.json'
    payload=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'schema_version':1,'stocks':{}}
    history=payload.setdefault('stocks',{})
    successes=0
    for code in codes:
        try:
            resp=requests.get(BASE.format(code.lower()),timeout=25,headers={'User-Agent':'Mozilla/5.0'})
            resp.raise_for_status()
            rows,field=parse_csv(resp.content.decode('utf-8-sig'))
            if len(rows)<20:raise ValueError('Insufficient observations: '+str(len(rows)))
            previous={r['date']:r for r in history.get(code,[]) if 'date' in r}
            previous.update({r['date']:r for r in rows})
            history[code]=[previous[d] for d in sorted(previous)][-1500:]
            successes+=1
            logging.info('%s: %d observations; column=%s',code,len(rows),field)
        except (requests.RequestException,UnicodeError,ValueError) as exc:
            logging.warning('%s: %s',code,exc)
    if successes<int(os.getenv('BRVM_MIN_HISTORIES','20')):
        logging.error('Import aborted, only %d valid symbols',successes)
        return 1
    payload['source']='brvmdata.com, historical per-symbol CSV (derived from BRVM bulletins and session data)'
    payload['source_url']='https://brvmdata.com/donnees/actions-historique/'
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=ROOT,delete=False) as f:
        json.dump(payload,f,ensure_ascii=False,indent=2);f.write('\n');temp=f.name
    os.replace(temp,path)
    logging.info('Imported %d/%d symbols',successes,len(codes))
    return 0
if __name__=='__main__':raise SystemExit(main())
