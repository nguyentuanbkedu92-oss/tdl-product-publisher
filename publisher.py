"""Đăng sản phẩm WooCommerce tự động — hệ riêng của Thành Đạt LED.

Chạy độc lập trên GitHub Actions: đồng hồ Apps Script gắn Sheet gọi
workflow_dispatch mỗi 30 phút (5h-21h VN), GitHub schedule 22,52 mỗi giờ
giữ làm dự phòng, menu "Đăng sản phẩm > Đẩy ngay" chạy tay ngoài khung.
Nội dung sản phẩm
do Gemini/Groq viết, xoay vòng toàn bộ key trong tab API_Keys của Sheet
đăng sản phẩm: key lỗi/hết quota thì chuyển key/nhà cung cấp khác ngay
trong cùng lượt. Không phụ thuộc Muse.
"""
import html
import json
import os
import re
import time
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from google.oauth2 import service_account
from googleapiclient.discovery import build

PRODUCT_SHEET = os.environ['PRODUCT_SHEET_ID']
ARTICLE_SHEET = os.environ['ARTICLE_SHEET_ID']
HOTLINE = '0986474671'
MAX_PER_RUN = 6
EVENT = os.environ.get('GITHUB_EVENT_NAME','')
MANUAL = EVENT in ('workflow_dispatch','push')  # Đẩy ngay tay: chạy luôn, không chờ khung giờ
def run_opts():
    limit=int(os.environ.get('INPUT_LIMIT') or MAX_PER_RUN)
    only=int(os.environ.get('INPUT_ONLY_ROW') or 0)
    if os.path.exists('run-now.txt'):
        for line in open('run-now.txt'):
            if '=' in line:
                kk,vv=line.strip().split('=',1)
                if kk=='limit': limit=int(vv or limit)
                if kk=='row': only=int(vv or 0)
                if kk=='date' and vv.strip()!=datetime.now(TZ).strftime('%Y-%m-%d'):
                    return max(1,min(int(os.environ.get('INPUT_LIMIT') or MAX_PER_RUN),MAX_PER_RUN)), int(os.environ.get('INPUT_ONLY_ROW') or 0)
    return max(1,min(limit,MAX_PER_RUN)), only
TZ = ZoneInfo('Asia/Ho_Chi_Minh')

creds = service_account.Credentials.from_service_account_info(
    json.loads(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON']),
    scopes=['https://www.googleapis.com/auth/spreadsheets'])
sh = build('sheets', 'v4', credentials=creds).spreadsheets()


def vals(sid, r):
    return sh.values().get(spreadsheetId=sid, range=r).execute().get('values', [])


def set_cell(rng, value):
    sh.values().update(spreadsheetId=PRODUCT_SHEET, range=rng,
                       valueInputOption='RAW', body={'values': [[value]]}).execute()


def log_error(web, name, err):
    """Ghi 1 dòng LOI vào LOG_SAN_PHAM; lỗi ghi log không làm sập lượt."""
    try:
        sh.values().append(
            spreadsheetId=PRODUCT_SHEET, range='LOG_SAN_PHAM!A:H',
            valueInputOption='RAW',
            body={'values': [[datetime.now(TZ).strftime('%d/%m/%Y %H:%M'), web,
                              slug(name).upper()[:40] if name else '', name,
                              'LOI', str(err)[:300], '', '']]}).execute()
    except Exception as e:
        print('log_error loi', e, flush=True)


def slug(s):
    s = unicodedata.normalize('NFD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:80]


def config():
    cfg = {}
    for r in vals(PRODUCT_SHEET, 'CONFIG!A2:B50'):
        if len(r) > 1:
            cfg[r[0].strip()] = r[1].strip()
    return cfg


def load_keys():
    keys = []
    for i, r in enumerate(vals(PRODUCT_SHEET, 'API_Keys!A2:H500'), 2):
        if len(r) < 4 or not r[2].strip():
            continue
        status = r[6].strip() if len(r) > 6 else ''
        if status.lower() in ('hết quota', 'lỗi', 'tạm dừng', 'tat', 'off'):
            continue
        keys.append({'row': i, 'provider': r[1].strip().lower(),
                     'key': r[2].strip(), 'model': r[3].strip(),
                     'used': int(re.sub(r'\D', '', r[5]) or 0) if len(r) > 5 else 0})
    keys.sort(key=lambda k: k['used'])
    return keys


def mark_key(k, quota=False):
    try:
        set_cell(f"API_Keys!F{k['row']}", str(k['used'] + 1))
        if quota:
            set_cell(f"API_Keys!G{k['row']}", 'Hết quota')
    except Exception as e:
        print('mark_key loi', e, flush=True)


PROMPT = """Bạn là biên tập viên sản phẩm đèn LED của Thành Đạt LED. Viết nội dung trang sản phẩm WooCommerce bằng tiếng Việt có dấu cho sản phẩm sau:
- Tên: {name}
- Danh mục: {cat}
- Giá: {price}

Yêu cầu bắt buộc:
- Chỉ dùng thông tin có trong tên/danh mục; TUYỆT ĐỐI không bịa thông số (lumen, CRI, kích thước, bảo hành...) nếu tên không ghi. Thông số chưa rõ thì viết "xác nhận khi báo giá".
- Giá trống/Liên hệ thì ghi "Liên hệ báo giá", không tự đặt giá.
- Không nhắc nhà cung cấp, mã nhà cung cấp hay chiết khấu.
- Hotline/Zalo duy nhất: 0986474671.

Trả về đúng JSON (không markdown) với 2 trường:
{{"short": "mô tả ngắn 2-3 câu, có CTA Zalo 0986474671",
  "desc": "HTML gồm <h2>Tổng quan</h2>, <h2>Thông số kỹ thuật</h2> (bảng <table> chỉ gồm thông tin chắc chắn từ tên), <h2>Ứng dụng</h2>, <h2>Cách chọn đúng sản phẩm</h2>, <h2>Câu hỏi thường gặp</h2> (3-4 câu hỏi/đáp), <h2>Liên hệ báo giá</h2> kèm Zalo 0986474671"}}"""


def call_ai(keys, name, cat, price):
    prompt = PROMPT.format(name=name, cat=cat, price=price or 'Liên hệ báo giá')
    for k in keys:
        try:
            if k['provider'] == 'gemini':
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{k['model']}:generateContent",
                    headers={'x-goog-api-key': k['key']},
                    json={'contents': [{'parts': [{'text': prompt}]}],
                          'generationConfig': {'temperature': 0.4}},
                    timeout=90)
                if r.status_code == 429:
                    mark_key(k, quota=True); continue
                r.raise_for_status()
                text = r.json()['candidates'][0]['content']['parts'][0]['text']
            elif k['provider'] == 'groq':
                r = requests.post(
                    'https://api.groq.com/openai/v1/chat/completions',
                    headers={'Authorization': f"Bearer {k['key']}"},
                    json={'model': k['model'], 'temperature': 0.4,
                          'messages': [{'role': 'user', 'content': prompt}]},
                    timeout=90)
                if r.status_code == 429:
                    mark_key(k, quota=True); continue
                r.raise_for_status()
                text = r.json()['choices'][0]['message']['content']
            else:
                continue
            m = re.search(r'\{.*\}', text, re.S)
            data = json.loads(m.group(0))
            if data.get('desc') and data.get('short'):
                mark_key(k)
                print(f"AI ok {k['provider']} {k['model']}", flush=True)
                data['_provider']=k['provider']; data['_model']=k['model']
                return data
        except Exception as e:
            print(f"AI loi {k['provider']} row{k['row']}: {str(e)[:200]}", flush=True)
            continue
    return None


def woo(method, url, **kw):
    """Gọi WooCommerce có thử lại khi hosting chập kết nối (GitHub runner)."""
    kw.setdefault('timeout', 60)
    kw.setdefault('headers', {'User-Agent': 'Mozilla/5.0'})
    last = None
    for attempt, wait in enumerate((0, 5, 15, 30)):
        if wait:
            time.sleep(wait)
        try:
            r = requests.request(method, url, **kw)
            if r.status_code in (502, 503, 504) and attempt < 3:
                print(f'Woo {r.status_code}, thử lại {attempt + 1}/3', flush=True)
                continue
            return r
        except requests.RequestException as e:
            last = e
            print(f'Woo lỗi kết nối, thử lại {attempt + 1}/3: {str(e)[:160]}', flush=True)
    raise last


def main():
    cfg = config()
    now = datetime.now(TZ)
    start = int(cfg.get('GIO_BAT_DAU', '5') or 5)
    end = int(cfg.get('GIO_KET_THUC', '21') or 21)
    limit, only_row = run_opts()
    manual = MANUAL or bool(only_row)
    print(f'Lượt {"tay (Đẩy ngay)" if manual else "tự động"}: tối đa {limit} sản phẩm' + (f', chỉ dòng {only_row}' if only_row else ''), flush=True)
    if not manual and not (start <= now.hour < end):
        print(f'Ngoài khung giờ đăng {start}h-{end}h (hiện {now:%H:%M}), bỏ qua lượt tự động này.')
        return
    gap = min(int(cfg.get('GIAN_CACH_GIAY', '30') or 30), 60)
    sites = {}
    for r in vals(ARTICLE_SHEET, 'Cấu_hình!A2:Z'):
        if len(r) > 5:
            for key in r[:4]:
                k = key.strip().replace('https://', '').replace('http://', '').rstrip('/').replace('/wp-json/wp/v2', '')
                sites[k] = (r[2].strip(), r[4].strip(), r[5].strip())
    keys = load_keys()
    print(f'Key khả dụng: {len(keys)}', flush=True)
    rows = vals(PRODUCT_SHEET, 'Nhap_Nhanh!A2:F1000')
    # Dòng trống/CHO_NHAN_DIEN/CHO_AI xử lý trước; dòng LOI cũ thử lại sau
    # cùng lượt để lỗi kết nối của web cũ không chặn sản phẩm mới phía sau.
    def queue_priority(item):
        row = item[1]
        status = row[5].strip() if len(row) > 5 else ''
        return 1 if status.upper().startswith('LOI') else 0
    ordered = sorted(enumerate(rows, 2), key=lambda it: (queue_priority(it), it[0]))
    done_this_run = 0
    for i, row in ordered:
        if done_this_run >= limit:
            break
        if only_row and i != only_row:
            continue
        if len(row) < 4 or (len(row) > 5 and row[5].strip() in ('DONE', 'DA_DANG')):
            continue
        web, cat, name = row[0].strip(), row[1].strip(), row[2].strip()
        img = row[3].split()[0] if row[3].split() else ''
        price = row[4].strip() if len(row) > 4 else ''
        print('row', i, web, name, flush=True)
        try:
            if web not in sites:
                set_cell(f'Nhap_Nhanh!F{i}', f'LOI:WEB {web}')
                log_error(web, name, f'WEB khong khop cau hinh: {web}')
                continue
            base, user, pw = sites[web]
            base = base if base.startswith('http') else 'https://' + base
            base = base.rstrip('/').replace('/wp-json/wp/v2', '')
            auth = (user, pw)
            hdr = {'User-Agent': 'Mozilla/5.0'}
            ex = woo('GET', f'{base}/wp-json/wc/v3/products',
                     params={'search': name, 'per_page': 5}, auth=auth).json()
            link = None; provider = ''; model = ''
            if isinstance(ex, list):
                for p in ex:
                    if p.get('name', '').strip().lower() == name.lower():
                        link = p['permalink']; break
            if not link:
                content = call_ai(keys, name, cat, price)
                if not content:
                    set_cell(f'Nhap_Nhanh!F{i}', 'CHO_AI: hết key/quota, lượt sau tự thử lại')
                    print('CHO_AI row', i, flush=True)
                    continue
                provider = content.get('_provider','')
                model = content.get('_model','')
                cats = woo('GET', f'{base}/wp-json/wc/v3/products/categories',
                           params={'search': cat, 'per_page': 20}, auth=auth).json()
                cats = cats if isinstance(cats, list) else []
                cid = next((c['id'] for c in cats if c['name'].lower() == cat.lower()), None)
                if cid is None and cat:
                    cr = woo('POST', f'{base}/wp-json/wc/v3/products/categories',
                             json={'name': cat}, auth=auth)
                    if cr.status_code < 300:
                        cid = cr.json().get('id')
                desc = (f"<p><img src='{html.escape(img)}' alt='{html.escape(name)}' "
                        f"title='{html.escape(name)}' loading='lazy'></p>" + content['desc'])
                data = {'name': name, 'type': 'simple',
                        'status': cfg.get('TRANG_THAI_DANG', 'publish') or 'publish',
                        'sku': slug(name).upper()[:40],
                        'description': desc, 'short_description': content['short'],
                        'images': [{'src': img, 'alt': name, 'name': name}] if img else []}
                if cid:
                    data['categories'] = [{'id': cid}]
                digits = re.sub(r'[^0-9]', '', price)
                if digits:
                    data['regular_price'] = digits
                r = woo('POST', f'{base}/wp-json/wc/v3/products', json=data, auth=auth)
                if r.status_code >= 300:
                    print('ERR', i, r.text[:500], flush=True)
                    set_cell(f'Nhap_Nhanh!F{i}', f'LOI:{r.status_code} lượt sau tự thử lại')
                    log_error(web, name, f'WooCommerce HTTP {r.status_code}: {r.text[:200]}')
                    continue
                link = r.json()['permalink']
            sh.values().append(spreadsheetId=PRODUCT_SHEET, range='San_Pham!A:N',
                               valueInputOption='RAW',
                               body={'values': [[web, cat, name, slug(name).upper()[:40],
                                                 price, '', img, '', '', '', name,
                                                 'DONE', link, '']]}).execute()
            sh.values().append(spreadsheetId=PRODUCT_SHEET, range='LOG_SAN_PHAM!A:H',
                               valueInputOption='RAW',
                               body={'values': [[datetime.now(TZ).strftime('%d/%m/%Y %H:%M'), web,
                                                 slug(name).upper()[:40], name, 'DONE', link, provider, model]]}).execute()
            set_cell(f'Nhap_Nhanh!F{i}', 'DONE')
            done_this_run += 1
            print('DONE', name, link, flush=True)
            if gap and done_this_run < limit:
                time.sleep(gap)
        except Exception as e:
            print('LOI', i, str(e)[:300], flush=True)
            try:
                set_cell(f'Nhap_Nhanh!F{i}', f'LOI:{str(e)[:120]} lượt sau tự thử lại')
            except Exception:
                pass
            log_error(web, name, str(e)[:300])
            continue
    print(f'Xong lượt: DONE {done_this_run} sản phẩm.')


if __name__ == '__main__':
    main()
