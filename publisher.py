import os, re, unicodedata, requests
from google.oauth2 import service_account
from googleapiclient.discovery import build
import json
PRODUCT_SHEET=os.environ['PRODUCT_SHEET_ID']; ARTICLE_SHEET=os.environ['ARTICLE_SHEET_ID']
creds=service_account.Credentials.from_service_account_info(json.loads(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON']),scopes=['https://www.googleapis.com/auth/spreadsheets'])
sh=build('sheets','v4',credentials=creds).spreadsheets()
def vals(sid,r): return sh.values().get(spreadsheetId=sid,range=r).execute().get('values',[])
def slug(s):
 s=unicodedata.normalize('NFD',s).encode('ascii','ignore').decode().lower(); return re.sub(r'[^a-z0-9]+','-',s).strip('-')[:80]
sites={}
for r in vals(ARTICLE_SHEET,'Cấu_hình!A2:Z'):
 if len(r)>5:
  for k in r[:4]: sites[k.strip().replace('https://','').replace('http://','').rstrip('/').replace('/wp-json/wp/v2','')]=(r[2].strip(),r[4].strip(),r[5].strip())
rows=vals(PRODUCT_SHEET,'Nhap_Nhanh!A2:F')
for i,row in enumerate(rows,2):
 if len(row)<4 or (len(row)>5 and row[5].strip() in ('DONE','DA_DANG')): continue
 web,cat,name,img=row[0].strip(),row[1].strip(),row[2].strip(),row[3].split()[0]
 price=row[4].strip() if len(row)>4 else ''
 print('row',i,web,name,flush=True)
 try:
  pass
 except Exception as e:
  print('LOI',i,e,flush=True); continue
 if web not in sites:
  sh.values().append(spreadsheetId=PRODUCT_SHEET,range='San_Pham!A:N',valueInputOption='RAW',body={'values':[[web,cat,name,sku,price,'',img,'','','',name,'DONE',link,'']]}).execute()
 sh.values().update(spreadsheetId=PRODUCT_SHEET,range=f'Nhap_Nhanh!F{i}',valueInputOption='RAW',body={'values':[[f'LOI:WEB {web} sites={list(sites)[:5]}']]}).execute(); continue
 base,user,pw=sites[web]; base=base if base.startswith('http') else 'https://'+base; auth=(user,pw)
 sku=slug(name).upper()[:40]
 # dedup by slug
 ex=requests.get(f'{base}/wp-json/wc/v3/products',params={'slug':slug(name)},auth=auth,timeout=30,headers={'User-Agent':'Mozilla/5.0'}).json()
 if isinstance(ex,list) and ex:
  link=ex[0]['permalink']
 else:
  cats=requests.get(f'{base}/wp-json/wc/v3/products/categories',params={'search':cat,'per_page':20},auth=auth,timeout=30,headers={'User-Agent':'Mozilla/5.0'}).json(); cats=cats if isinstance(cats,list) else []
  cid=next((c['id'] for c in cats if c['name'].lower()==cat.lower()),cats[0]['id'] if cats else None)
  desc=f"<p><img src='{img}' alt='{name}' title='{name}' loading='lazy'></p><h2>Tổng quan</h2><p>{name} chính hãng, được Thành Đạt LED cung cấp cho dự án chiếu sáng.</p><h2>Thông số kỹ thuật</h2><p>{name}</p><h2>Ứng dụng</h2><p>Phù hợp hệ thống chiếu sáng LED công nghiệp và dân dụng.</p><h2>Liên hệ báo giá</h2><p>Hotline/Zalo: 0986.474.671. Địa chỉ: 938 đường Quang Trung, P. Yên Nghĩa, TP Hà Nội.</p>"
  data={'name':name,'type':'simple','status':'publish','sku':sku,'description':desc,'short_description':f'{name}. Liên hệ báo giá: 0986.474.671.','images':[{'src':img,'alt':name,'name':name}]}
  if cid: data['categories']=[{'id':cid}]
  if price: data['regular_price']=re.sub(r'[^0-9]','',price)
  r=requests.post(f'{base}/wp-json/wc/v3/products',json=data,auth=auth,timeout=90)
  if r.status_code>=300:
   sh.values().update(spreadsheetId=PRODUCT_SHEET,range=f'Nhap_Nhanh!F{i}',valueInputOption='RAW',body={'values':[[f'LOI:{r.status_code}']]}).execute(); continue
  link=r.json()['permalink']
 sh.values().append(spreadsheetId=PRODUCT_SHEET,range='San_Pham!A:N',valueInputOption='RAW',body={'values':[[web,cat,name,sku,price,'',img,'','','',name,'DONE',link,'']]}).execute()
 sh.values().update(spreadsheetId=PRODUCT_SHEET,range=f'Nhap_Nhanh!F{i}',valueInputOption='RAW',body={'values':[['DONE']]}).execute()
 print(name,link)
