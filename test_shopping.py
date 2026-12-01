import os, json, re, urllib.request, urllib.parse, urllib.error
from pathlib import Path
import unicodedata
KEY=os.environ.get('SERPAPI_KEY')
if not KEY: raise SystemExit('Missing SERPAPI_KEY')
PLATFORMS={'酷澎':('tw.coupang.com','酷澎 Coupang'),'momo':('momoshop.com.tw','momo')}
def identity(url, platform):
    u=urllib.parse.urlparse(url or '')
    domain=PLATFORMS[platform][0]
    if u.scheme!='https' or not (u.hostname==domain or (u.hostname or '').endswith('.'+domain)): return None
    if platform=='momo':
        q=urllib.parse.parse_qs(u.query).get('goodsCode',[])
        if q and q[0].isdigit(): return q[0]
        m=re.search(r'/goodsDetail/(TP\d+)',u.path)
    else: m=re.search(r'/products/(?:[^/]+-)?(\d+)(?:/|$)',u.path)
    return m.group(1) if m else None
items=json.loads(Path('watchlist.json').read_text())
for platform,(domain,label) in PLATFORMS.items():
    ids=set()
    for item in items:
        if '衛生紙' not in item.get('name',''): continue
        urls=item.get('offers',{}).get(platform,[]) if isinstance(item.get('offers'),dict) else []
        if isinstance(urls,str): urls=[urls]
        if item.get('platform')==platform: urls=urls+[item.get('url','')]
        ids.update(v for u in urls if (v:=identity(u,platform)))
    params={'engine':'google_shopping','q':'科克蘭 三層 抽取衛生紙 120抽 72包 '+label,'gl':'tw','hl':'zh-tw','api_key':KEY}
    print('\n===',platform,'known product IDs:',sorted(ids),'===',flush=True)
    try:
        with urllib.request.urlopen('https://serpapi.com/search.json?'+urllib.parse.urlencode(params),timeout=45) as r: data=json.load(r)
    except urllib.error.HTTPError as e:
        print('SerpApi HTTP',e.code); continue
    except Exception as e:
        print('Request failed:',type(e).__name__); continue
    if data.get('error'):
        print('API error; check SerpApi dashboard'); continue
    rows=[*data.get('shopping_results',[]),*data.get('inline_shopping_results',[])]
    print('Results:',len(rows))
    for row in rows[:30]:
        title=str(row.get('title','')); t=unicodedata.normalize('NFKC',title).lower(); price=str(row.get('price','')); source=str(row.get('source',''))
        spec=bool(re.search(r'(?<!\d)72\s*(包|入)',t) and re.search(r'120\s*(抽|張)',t) and ('科克蘭' in t or 'kirkland' in t) and ('三層' in t or '3層' in t) and not re.search(r'(24|48)\s*(包|入)|任選|混搭',t))
        links=[row.get('link',''),row.get('product_link','')]; match=any(identity(u,platform) in ids for u in links)
        currency=bool(re.search(r'NT\$|TWD|新台幣',price,re.I)); merchant=bool(re.search(r'酷澎|酷彭|coupang' if platform=='酷澎' else r'momo|富邦媒',source,re.I))
        print(json.dumps({'title':title,'source':source,'price':price,'extracted_price':row.get('extracted_price'),'links':links,'spec_hint':spec,'merchant_hint':merchant,'explicit_TWD':currency,'known_product_id_match':match,'installment':bool(row.get('installment'))},ensure_ascii=False).replace(KEY,'[REDACTED]'))
    print('Diagnostic only; no price is confirmed or written.')
