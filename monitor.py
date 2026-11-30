import json, os, re, urllib.request, datetime, html 
from pathlib import Path
from urllib.parse import urlparse
from urllib.error import HTTPError
ROOT=Path(__file__).parent
PLATFORMS={'酷澎':'tw.coupang.com','momo':'momoshop.com.tw','PChome':'pchome.com.tw','Costco':'costco.com.tw','iHerb':'iherb.com'}
def request(url, data=None, headers=None):
    req=urllib.request.Request(url,data=data,headers={'User-Agent':'SmartPriceMonitor/1.11',**(headers or {})})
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
            if response and response.status >= 400:
                raise ValueError(f'{platform} HTTP {response.status}')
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

def price(url, platform):
    host=urlparse(url).hostname or ''; domain=PLATFORMS[platform]
    if urlparse(url).scheme!='https' or not (host==domain or host.endswith('.'+domain)): raise ValueError('網址與平台不符')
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
