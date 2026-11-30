import json, os, re, urllib.request, datetime, html
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).parent
PLATFORMS={'酷澎':'coupang.com','momo':'momoshop.com.tw','PChome':'pchome.com.tw','Costco':'costco.com.tw','iHerb':'iherb.com'}
def request(url, data=None, headers=None):
    req=urllib.request.Request(url,data=data,headers={'User-Agent':'SmartPriceMonitor/1.5',**(headers or {})})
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

def price(url, platform):
    host=urlparse(url).hostname or ''; domain=PLATFORMS[platform]
    if urlparse(url).scheme!='https' or not (host==domain or host.endswith('.'+domain)): raise ValueError('網址與平台不符')
    if platform == "Costco": return costco_price(url)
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
def run():
    config=json.loads((ROOT/'watchlist.json').read_text()); path=ROOT/'state.json'; state=json.loads(path.read_text()) if path.exists() else {}; now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    for item in config:
        key=item['id']; s=state.setdefault(key,{'history':[],'events':[]}); s['checked']=now
        try:
            p=price(item['url'],item['platform']); h=s['history']; old=h[-1]['price'] if h else None; h.append({'time':now,'price':p}); s['history']=h[-1500:]; s['error']=None; print(f"{item['name']}: NT${p:g}, previous={old}", flush=True)
            if old is not None and p < old:
                msg=f"{item['name']}｜{item['platform']}\n現價 NT${p:g}，前次 NT${old:g}\n降價 NT${old-p:g}（{(old-p)/old*100:.2f}%）\n{item['url']}"
                s['events'].append({'time':now,'message':msg}); s['pending']=msg
        except Exception as e: s['error']=str(e); print(f"{item['name']}: {e}", flush=True)
        if s.get('pending'):
            try:
                if notify(s['pending']): s.pop('pending'); s['line_error']=None
                else: s['line_error']='尚未設定 LINE 憑證'
            except Exception as e: s['line_error']=str(e)
    path.write_text(json.dumps(state,ensure_ascii=False,indent=2))
if __name__=='__main__': run()
