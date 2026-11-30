import json, os, re, urllib.request, datetime, html
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).parent
PLATFORMS={'酷澎':'coupang.com','momo':'momoshop.com.tw','PChome':'pchome.com.tw','Costco':'costco.com.tw','iHerb':'iherb.com'}
def request(url, data=None, headers=None):
    req=urllib.request.Request(url,data=data,headers={'User-Agent':'SmartPriceMonitor/1.0',**(headers or {})})
    with urllib.request.urlopen(req,timeout=25) as r: return r.read().decode('utf-8')
def price(url, platform):
    host=urlparse(url).hostname or ''; domain=PLATFORMS[platform]
    if urlparse(url).scheme!='https' or not (host==domain or host.endswith('.'+domain)): raise ValueError('網址與平台不符')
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
            p=price(item['url'],item['platform']); h=s['history']; old=h[-1]['price'] if h else None; h.append({'time':now,'price':p}); s['history']=h[-1500:]; s['error']=None
            target=item.get('target'); drop=item.get('discount',10); qualifies=(target is not None and p<=target) or (old is not None and p<old and (old-p)/old*100>=drop)
            if not qualifies and s.get('last_alert_price') is not None and p>s['last_alert_price']: s['last_alert_price']=None
            if qualifies and s.get('last_alert_price')!=p:
                msg=f"{item['name']}｜{item['platform']}\n現價 NT${p:g}，前次 {old if old is not None else '無'}\n{item['url']}"; s['events'].append({'time':now,'message':msg}); s['last_alert_price']=p; s['pending']=msg
        except Exception as e: s['error']=str(e)
        if s.get('pending'):
            try:
                if notify(s['pending']): s.pop('pending'); s['line_error']=None
                else: s['line_error']='尚未設定 LINE 憑證'
            except Exception as e: s['line_error']=str(e)
    path.write_text(json.dumps(state,ensure_ascii=False,indent=2))
if __name__=='__main__': run()
