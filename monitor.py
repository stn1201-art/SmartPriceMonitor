import json, os, re, urllib.request, datetime, html
from pathlib import Path
from urllib.parse import urlparse
from urllib.error import HTTPError
ROOT=Path(__file__).parent
PLATFORMS={'酷澎':'tw.coupang.com','momo':'momoshop.com.tw','PChome':'pchome.com.tw','Costco':'costco.com.tw','iHerb':'iherb.com'}
def request(url, data=None, headers=None):
    req=urllib.request.Request(url,data=data,headers={'User-Agent':'SmartPriceMonitor/1.15',**(headers or {})})
    with urllib.request.urlopen(req,timeout=25) as r: return r.read().decode('utf-8')
def costco_price(url):
    from playwright.sync_api import sync_playwright
    scope = 'sip-product-price-panel .price.product-detail'
    promo = scope + ' .price-after-discount span.you-pay-value'
    regular = scope + ' .price-original .product-price-amount sip-format-price .notranslate'
    promo_block = scope + ' .price-with-discount'
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(locale='zh-TW', viewport={'width': 1440, 'height': 1000})
            response = page.goto(url, wait_until='domcontentloaded', timeout=45000)
            if response and response.status >= 400:
                raise ValueError(f'Costco HTTP {response.status}')
            host = urlparse(page.url).hostname or ''
            if not (host == 'costco.com.tw' or host.endswith('.costco.com.tw')):
                raise ValueError('Costco 網址重新導向至其他網站')
            product_id = re.search(r'/p/(\d+)', urlparse(url).path)
            if product_id and not re.search(r'/p/' + product_id.group(1) + r'(?:/|$)', urlparse(page.url).path):
                raise ValueError('Costco 商品頁重新導向')
            import time
            deadline = time.monotonic() + 30
            last = None
            stable = 0
            raw_values = []
            while time.monotonic() < deadline:
                discounted = page.locator(promo).filter(visible=True)
                has_promo = discounted.count() > 0 or page.locator(promo_block).filter(visible=True).count() > 0
                locator = discounted if has_promo else page.locator(regular).filter(visible=True)
                raw_values = locator.all_inner_texts()
                values = set()
                for raw in raw_values:
                    match = re.fullmatch(r'\s*(?:(?:NT\s*)?[$＄])?\s*([0-9,]+(?:\.[0-9]{1,2})?)\s*', raw)
                    if match:
                        value = float(match.group(1).replace(',', ''))
                        if value > 0: values.add(value)
                current = next(iter(values)) if len(values) == 1 else None
                stable = stable + 1 if current is not None and current == last else 0
                last = current
                if stable >= 2:
                    print(f'Costco confirmed price: {current:g}', flush=True)
                    return current
                page.wait_for_timeout(1000)
            broad = page.locator('sip-product-price-panel .product-price-amount sip-format-price .notranslate').filter(visible=True).all_inner_texts()
            print(f'Costco diagnostics: HTTP={response.status if response else None}; title={page.title()!r}; detail={raw_values!r}; promo={page.locator(promo).all_inner_texts()!r}; all={broad!r}', flush=True)
            raise ValueError(f'Costco 無法確認唯一商品售價；主商品候選={str(raw_values)[:300]}；全部候選={str(broad)[:300]}')
        finally:
            browser.close()

def browser_product_html(url, platform):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(locale='zh-TW')
            response = page.goto(url, wait_until='domcontentloaded', timeout=45000)
            print(f'{platform} Playwright: HTTP={response.status if response else None}; host={urlparse(page.url).hostname}; title={page.title()[:120]!r}', flush=True)
            if response and response.status >= 400:
                raise ValueError(f'{platform} Playwright HTTP {response.status}')
            domain = PLATFORMS[platform]
            host = urlparse(page.url).hostname or ''
            if not (host == domain or host.endswith('.'+domain)):
                raise ValueError('商品頁重新導向至其他網站')
            if urlparse(page.url).path.rstrip('/') != urlparse(url).path.rstrip('/'):
                raise ValueError('商品頁路徑改變，無法確認商品')
            page.wait_for_timeout(3500)
            print(f'{platform}: HTTP={response.status if response else None}; title={page.title()!r}', flush=True)
            return page.content()
        finally:
            browser.close()

LOCAL = {'酷澎','momo','iHerb'}
LOCAL_RESULTS = {}
def local_price(url):
    row=LOCAL_RESULTS.get(url,{})
    try:
        age=(datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(row['time'].replace('Z','+00:00'))).total_seconds()
        p=float(row['price'])
        if not 0<=age<=5400 or not 0<p<float('inf'): raise ValueError()
        return p
    except (KeyError,ValueError,TypeError): raise ValueError('等待本機有效查價（90分鐘內）')
def price(url, platform):
    host=urlparse(url).hostname or ''; domain=PLATFORMS[platform]
    if urlparse(url).scheme!='https' or not (host==domain or host.endswith('.'+domain)): raise ValueError('網址與平台不符')
    if platform in LOCAL: return local_price(url)
    if platform == "Costco": return costco_price(url)
    if platform in {"酷澎", "momo", "iHerb"}:
        page=browser_product_html(url, platform)
    else:
        page=request(url)
    def walk(x):
        if isinstance(x,list):
            for y in x: yield from walk(y)
        elif isinstance(x,dict):
            t=x.get('@type',[])
            if 'Product' in ([t] if isinstance(t,str) else t):
                offers=x.get('offers',[])
                for o in offers if isinstance(offers,list) else [offers]:
                    if isinstance(o,dict) and o.get('priceCurrency')=='TWD' and o.get('price') is not None and 'OutOfStock' not in str(o.get('availability','')):
                        yield float(str(o['price']).replace(',',''))
            for y in x.values(): yield from walk(y)
    values=[]
    for s in re.findall(r'<script\b[^>]*type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script>',page,re.I|re.S):
        try: values.extend(walk(json.loads(s)))
        except (ValueError,TypeError): pass
    values=set(v for v in values if v>0)
    if len(values)!=1: raise ValueError('無法確認唯一的新台幣商品價格（可能受阻擋或有多規格）')
    return values.pop()
def notify(message):
    token=os.getenv('LINE_TOKEN'); user=os.getenv('LINE_USER_ID')
    if not token or not user: return False
    request('https://api.line.me/v2/bot/message/push',json.dumps({'to':user,'messages':[{'type':'text','text':message}]}).encode(),{'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    return True
SEARCH={'酷澎':'https://www.tw.coupang.com/search?component=&q=','momo':'https://www.momoshop.com.tw/search/searchShop.jsp?keyword=','PChome':'https://24h.pchome.com.tw/search/?q=','Costco':'https://www.costco.com.tw/search?text=','iHerb':'https://tw.iherb.com/search?kw='}
PATTERNS={'酷澎':r'/(?:vp/)?products/(?:[^/?#]+-)?\d+','momo':r'(?:goodsCode=\d+|/goodsDetail/TP\d+)','PChome':r'/prod/[^/?#]+','Costco':r'/p/\d+','iHerb':r'/pr/[^/]+/\d+'}
def discover(query, platform):
    from urllib.parse import quote, urljoin
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        try:
            page=browser.new_page(locale='zh-TW')
            response=page.goto(SEARCH[platform]+quote(query),wait_until='domcontentloaded',timeout=30000)
            if response and response.status>=400: raise ValueError(f'HTTP {response.status}')
            page.wait_for_timeout(3500)
            for _ in range(3):
                if page.locator('a[href]').count() > 0: page.mouse.wheel(0, 800)
                page.wait_for_timeout(1000)
            links=page.locator('a[href]').evaluate_all("els=>els.map(a=>({url:a.href,title:(a.innerText||a.getAttribute('aria-label')||a.querySelector('img')?.alt||'').trim()}))")
            out=[]; seen=set(); domain=PLATFORMS[platform]
            for a in links:
                u=a['url']; host=urlparse(u).hostname or ''; m=re.search(PATTERNS[platform],u,re.I)
                if urlparse(u).scheme!='https' or not (host==domain or host.endswith('.'+domain)) or not m or not a['title'] or m.group() in seen: continue
                seen.add(m.group()); out.append({'url':u,'title':a['title']})
                if len(out)>=12: break
            return out
        finally: browser.close()
def fallback_discover(query, platform):
    # Optional official Brave Search API; no attempt to bypass retailer access controls.
    from urllib.parse import quote
    key=os.getenv('BRAVE_SEARCH_KEY')
    if not key: return []
    data=json.loads(request('https://api.search.brave.com/res/v1/web/search?q='+quote('site:'+PLATFORMS[platform]+' '+query),headers={'X-Subscription-Token':key,'Accept':'application/json'}))
    out=[]
    for row in data.get('web',{}).get('results',[]):
        u=row.get('url',''); host=urlparse(u).hostname or ''; domain=PLATFORMS[platform]
        if urlparse(u).scheme=='https' and (host==domain or host.endswith('.'+domain)) and re.search(PATTERNS[platform],u,re.I):
            out.append({'url':u,'title':row.get('title','')})
    return out[:12]

# V1.15: search discovery only; search snippets are never confirmed prices.
SERP_LIMIT = 200
SERP_PLATFORMS = {'酷澎', 'momo', 'iHerb'}

def serp_discover(query, platform, budget, checkpoint):
    from urllib.parse import urlencode
    key = os.getenv('SERPAPI_KEY')
    if not key: return []
    if budget['attempts'] >= SERP_LIMIT:
        raise ValueError('SerpApi 本月本程式額度已達 200 次')
    budget['attempts'] += 1
    checkpoint()
    params = {'engine':'google', 'q':'site:'+PLATFORMS[platform]+' '+query,
              'gl':'tw', 'hl':'zh-tw', 'api_key':key}
    try:
        data = json.loads(request('https://serpapi.com/search.json?'+urlencode(params)))
    except HTTPError as e:
        raise ValueError(f'SerpApi HTTP {e.code}（請檢查額度或金鑰）') from None
    except Exception as e:
        raise ValueError(f'SerpApi 請求失敗：{type(e).__name__}') from None
    if data.get('error'):
        err=str(data['error']).lower()
        reason=next((label for words,label in [(('api key','api_key','unauthorized'),'金鑰或授權'),(('limit','quota','credits','searches left'),'額度限制'),(('parameter','invalid engine'),'參數錯誤')] if any(w in err for w in words)), '未知錯誤')
        raise ValueError('SerpApi 回傳錯誤：'+reason+'（請查看控制台）')
    out=[]; seen=set(); domain=PLATFORMS[platform]
    for row in data.get('organic_results', []):
        u=row.get('link',''); host=urlparse(u).hostname or ''
        m=re.search(PATTERNS[platform],u,re.I)
        if urlparse(u).scheme=='https' and (host==domain or host.endswith('.'+domain)) and m and m.group() not in seen:
            seen.add(m.group()); out.append({'url':u,'title':row.get('title','')})
    return out[:12]

def search_queries(item):
    name = item['name'].strip()
    spec = item.get('spec', '').strip()
    full = (name + ' ' + spec).strip()
    short = re.sub(r'[，、,｜]+', ' ', name)
    return list(dict.fromkeys(q for q in (full, short) if q))

def exact_match(item, title):
    # Conservative automatic rule for the known Kirkland tissue family.
    # Other products require manually confirmed URLs until rules are defined.
    import unicodedata
    def norm(x):
        return re.sub(r'\s+', '', unicodedata.normalize('NFKC', x).lower()).replace('科克蘭','kirkland').replace('抽取式','抽取')
    name=norm(item['name']); spec=norm(item.get('spec','')); t=norm(title)
    if not all(x in name for x in ('kirkland','三層','抽取衛生紙')): return False
    if spec not in ('72包','72入','72包120抽','120抽72包'): return False
    if not all(x in t for x in ('kirkland','三層','抽取衛生紙')): return False
    if not re.search(r'120(?:抽|張)',t): return False
    if not re.search(r'(?<!\d)72(?:包|入)(?!\d)',t): return False
    if re.search(r'(?:24|48)(?:包|入)|任選|混搭|二手|空盒',t): return False
    return True

def retry_allowed(record, item, platform, now):
    if not blocked_until(record, now): return True
    marker = item.get('retry_requests', {}).get(platform)
    # Manual requests never override a retailer 403/429 cooldown.
    return bool(marker and marker != record.get('retry_request_seen') and not re.search(r'HTTP (403|429)\b', str(record.get('error',''))))

def blocked_until(record, now):
    try:
        return datetime.datetime.fromisoformat(record['retry_after']) > datetime.datetime.fromisoformat(now)
    except (KeyError, TypeError, ValueError):
        return False

def record_failure(record, exc, now):
    record['error'] = str(exc)[:400]
    if (isinstance(exc, HTTPError) and exc.code in (403, 429)) or re.search(r'HTTP (403|429)\b', str(exc)):
        record['retry_after'] = (datetime.datetime.fromisoformat(now) + datetime.timedelta(hours=24)).isoformat()

def cross(item,s,now,budget,checkpoint):
    offers=item.get('offers') or {}
    if not isinstance(offers,dict): raise ValueError('跨平台 offers 必須為物件')
    records=s.setdefault('platforms',{}); candidates=s.setdefault('candidates',{}); errors=s.setdefault('search_errors',{}); current={}; drops=[]; winners={}; effective={}
    for platform in PLATFORMS:
        r=records.setdefault(platform,{'history':[]}); raw=offers.get(platform,[])
        if platform in item.get('excluded_platforms', []):
            r.update(error='使用者確認未販售', success_count=0, offer_count=0)
            continue
        urls=list(dict.fromkeys(u for u in ([raw] if isinstance(raw,str) else raw if isinstance(raw,list) else []) if isinstance(u,str) and u))[:8]
        if not urls and platform in LOCAL:
            r.update(error='請填入已確認的商品網址供本機監控',success_count=0,offer_count=0)
            continue
        if not urls:
            queries=search_queries(item); query=queries[0]
            attempts=s.setdefault('search_attempts',{})
            previous=attempts.get(platform,{})
            due=True
            if previous.get('query')==query:
                try:
                    due=(datetime.datetime.fromisoformat(now)-datetime.datetime.fromisoformat(previous['time'])).total_seconds()>=86400
                except (ValueError, KeyError, TypeError): pass
            if previous.get('version') != '1.13' or previous.get('query')!=query:
                due=True
                candidates.pop(platform,None)
            if due:
                attempts[platform]={'query':query,'time':now,'version':'1.13'}
                try: candidates[platform]=discover(query,platform); errors[platform]=None if candidates[platform] else '未找到候選（不代表未販售）'
                except Exception as e: errors[platform]=str(e)[:300]
                if not candidates.get(platform) and platform in SERP_PLATFORMS:
                    try:
                        found=[]
                        for variant in queries:
                            found=serp_discover(variant,platform,budget,checkpoint)
                            if found: break
                        if found: candidates[platform]=found; errors[platform]=None
                    except Exception as e: errors[platform]=(str(errors.get(platform))+'；'+str(e))[:300]
                if not candidates.get(platform):
                    try:
                        found=fallback_discover(query,platform)
                        if found: candidates[platform]=found; errors[platform]=None
                    except Exception as e: errors[platform]=(str(errors.get(platform))+'；Brave 備援失敗')[:300]
            urls=[c['url'] for c in candidates.get(platform,[]) if exact_match(item,c.get('title',''))][:3]
            r['suggested']=urls
            if not urls:
                r['success_count']=0; r['offer_count']=0
                r['error']='沒有可安全自動比對的商品；請確認候選網址'
                continue
        if raw: r['suggested']=[]
        effective[platform]=urls
        by=r.setdefault('by_url',{}); values={}; failed=[]
        for url in urls:
            rec=by.setdefault(url,{'history':list(r.get('history',[])) if r.get('url')==url else []})
            if platform not in LOCAL and not retry_allowed(rec,item,platform,now):
                failed.append((rec.get('error') or '暫停查價') + '；下次重試 UTC ' + rec['retry_after']); continue
            rec['retry_request_seen']=item.get('retry_requests',{}).get(platform)
            try:
                p=price(url,platform); h=rec['history']; old=h[-1]['price'] if h else None
                h.append({'time':now,'price':p}); rec['history']=h[-1500:]; rec['error']=None; rec.pop('retry_after',None); values[url]=p
                if old is not None and p<old: drops.append((platform,url,old,p))
            except Exception as e: record_failure(rec,e,now); failed.append(rec['error'] + ('；下次重試 UTC '+rec['retry_after'] if rec.get('retry_after') else ''))
        r['error']='；'.join(failed)[:400] if failed else None
        if values:
            url=min(values,key=values.get); p=values[url]; current[platform]=p; winners[platform]=url
            r['url']=url; r['history']=by[url]['history']
        r['success_count']=len(values); r['offer_count']=len(urls)
    s.setdefault('last_known',{}).update({k:{'price':v,'url':winners[k],'time':now} for k,v in current.items()})
    s['current']=current; s['winners']=winners; s['checked']=now
    if len(current)>=2:
        for platform,url,old,p in drops:
            if p==min(current.values()):
                msg=f"{item['name']}｜{platform} 降價至本次成功查價最低價\nNT${old:g} → NT${p:g}（比較 {len(current)}/{sum(k not in item.get('excluded_platforms',[]) for k in PLATFORMS)} 平台，不含未知運費）\n{url}"
                s['events'].append({'time':now,'message':msg}); s['pending']=msg; break
def run():
    global LOCAL_RESULTS
    try: LOCAL_RESULTS=json.loads((ROOT/'local_prices.json').read_text())
    except (OSError,ValueError): LOCAL_RESULTS={}
    config=json.loads((ROOT/'watchlist.json').read_text()); path=ROOT/'state.json'; state=json.loads(path.read_text()) if path.exists() else {}; now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    # Shared across all watched products; persisted in the existing state.json.
    month=now[:7]
    budget=state.setdefault('__serpapi_budget__',{})
    if budget.get('month')!=month: budget.update(month=month,attempts=0)
    def checkpoint():
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2))
        tmp.replace(path)
    state['__version__']='1.15'
    for item in config:
        key=item['id']; s=state.setdefault(key,{'history':[],'events':[]}); s['checked']=now
        if item.get('mode')=='cross' or isinstance(item.get('offers'),dict) or item.get('platform')=='跨平台':
            try:
                cross(item,s,now,budget,checkpoint)
                s['error']=None
                print(f"{item['name']}: cross search={s.get('search_errors')}, prices={s.get('current')}",flush=True)
                for platform, record in s.get('platforms', {}).items():
                    print(f"{platform}: {record.get('success_count', 0)}/{record.get('offer_count', 0)}; {record.get('error') or 'OK'}", flush=True)
            except Exception as e:
                s['error']=str(e); s['current']={}
                print(f"{item['name']}: cross error: {e}",flush=True)
        else:
            try:
                if not item.get('url'): raise ValueError('單平台商品缺少網址；請確認清單 mode 與 offers 欄位')
                if item['platform'] not in LOCAL and not retry_allowed(s,item,item['platform'],now):
                    print(f"{item['name']}: 暫停查價，UTC {s['retry_after']} 後重試", flush=True)
                    continue
                s['retry_request_seen']=item.get('retry_requests',{}).get(item['platform'])
                p=price(item['url'],item['platform']); h=s['history']; old=h[-1]['price'] if h else None; h.append({'time':now,'price':p}); s['history']=h[-1500:]; s['error']=None; s.pop('retry_after',None); print(f"{item['name']}: NT${p:g}, previous={old}", flush=True)
                if old is not None and p < old:
                    msg=f"{item['name']}｜{item['platform']}\n現價 NT${p:g}，前次 NT${old:g}\n降價 NT${old-p:g}（{(old-p)/old*100:.2f}%）\n{item['url']}"
                    s['events'].append({'time':now,'message':msg}); s['pending']=msg
            except Exception as e: record_failure(s,e,now); print(f"{item['name']}: {e}", flush=True)
        if s.get('pending'):
            try:
                if notify(s['pending']): s.pop('pending'); s['line_error']=None
                else: s['line_error']='尚未設定 LINE 憑證'
            except Exception as e: s['line_error']=str(e)
    checkpoint()
if __name__=='__main__': run()