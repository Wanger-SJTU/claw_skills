#!/usr/bin/env python3
"""Sync Zhihu 想法 (pins) to local markdown files."""
import os, re, json, time, urllib.request, sys
from datetime import datetime

COOKIES_PATH = os.path.expanduser('~/cookies-zhihu.json')
OUTPUT_DIR = '/home/wanger/codes/collections/0.raw/zhihu/想法'
USER_TOKEN = 'wang-er-90-86'  # 王二的知乎 url_token
REQUEST_DELAY = 1

def get_cookies_str():
    if not os.path.exists(COOKIES_PATH):
        return ''
    with open(COOKIES_PATH) as f:
        cookies = json.load(f)
    if isinstance(cookies, str):
        return cookies
    return '; '.join(f"{c['name']}={c['value']}" for c in cookies)

def api_get(url):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36',
        'Cookie': get_cookies_str(),
        'X-Api-Version': '3.0.91',
    })
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode('utf-8'))

def get_all_pins():
    """Fetch all pins with pagination."""
    pins = []
    offset = 0
    while True:
        url = f'https://www.zhihu.com/api/v4/members/{USER_TOKEN}/pins?offset={offset}&limit=20'
        try:
            data = api_get(url)
            batch = data.get('data', [])
            if not batch:
                break
            pins.extend(batch)
            if data.get('paging', {}).get('is_end', True):
                break
            offset += len(batch)
            time.sleep(REQUEST_DELAY)
        except Exception as e:
            print(f"  获取 offset={offset} 失败: {e}")
            break
    return pins

def safe_filename(text):
    safe = re.sub(r'[<>:"/\\|?*\n\r]', '_', text)
    safe = re.sub(r'\s+', ' ', safe).strip()
    return safe[:80]

def download_image(url, save_dir):
    """Download image and return local path."""
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36',
            'Cookie': get_cookies_str(),
        })
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
        # Use original URL filename or hash
        fname = url.split('/')[-1].split('?')[0]
        if not fname or len(fname) < 5:
            fname = f"img_{hash(url) % 100000:06d}.jpg"
        path = os.path.join(save_dir, fname)
        with open(path, 'wb') as f:
            f.write(data)
        return fname
    except Exception as e:
        return None

def pin_to_markdown(pin, asset_dir):
    """Convert a pin to markdown string."""
    # Extract text content
    parts = []
    for block in pin.get('content', []):
        btype = block.get('type', '')
        if btype == 'text':
            text = block.get('content', '').strip()
            if text:
                parts.append(text)
        elif btype == 'image':
            img_url = block.get('original_url') or block.get('url', '')
            if img_url:
                local = download_image(img_url, asset_dir)
                if local:
                    parts.append(f'\n\n![](asset/{local})\n\n')
        elif btype == 'link':
            link_text = block.get('content', block.get('url', ''))
            link_url = block.get('url', '')
            parts.append(f'[{link_text}]({link_url})')
    
    return '\n\n'.join(parts)

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    print(f"获取知乎想法 (用户: {USER_TOKEN})...")
    pins = get_all_pins()
    print(f"共 {len(pins)} 条想法")

    # Check existing files
    existing = set(os.listdir(OUTPUT_DIR))
    
    ok, skip, fail = 0, 0, 0
    for i, pin in enumerate(pins):
        pin_id = pin.get('id', '')
        created = datetime.fromtimestamp(pin.get('created', 0))
        date_str = created.strftime('%Y-%m-%d')
        
        # Extract excerpt for filename
        excerpt = pin.get('excerpt_title', '')
        if not excerpt:
            texts = [c['content'] for c in pin.get('content', []) if c.get('type') == 'text']
            excerpt = texts[0] if texts else ''
        
        if not excerpt:
            fname = f"{date_str}_想法_{pin_id[:8]}.md"
        else:
            fname = f"{date_str}_{safe_filename(excerpt)}.md"
        
        if fname in existing:
            print(f"  [{i+1}/{len(pins)}] 跳过: {excerpt[:40] if excerpt else pin_id}")
            skip += 1
            continue
        
        # Create asset dir for images
        asset_dir = os.path.join(OUTPUT_DIR, 'asset')
        os.makedirs(asset_dir, exist_ok=True)
        
        md_content = pin_to_markdown(pin, asset_dir)
        pin_url = f"https://www.zhihu.com{pin.get('url', f'/pins/{pin_id}')}"
        
        front_matter = f"""---
title: "{excerpt[:80]}" 
date: {date_str}
tags: [知乎, 想法]
source: {pin_url}
---

"""
        
        filepath = os.path.join(OUTPUT_DIR, fname)
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(front_matter + md_content)
            print(f"  [{i+1}/{len(pins)}] ✓ {date_str}: {excerpt[:50] if excerpt else pin_id}")
            ok += 1
        except Exception as e:
            print(f"  [{i+1}/{len(pins)}] ✗ 写入失败: {e}")
            fail += 1
        
        time.sleep(REQUEST_DELAY)
    
    print(f"\n完成: 成功 {ok}, 跳过 {skip}, 失败 {fail}")

if __name__ == '__main__':
    main()
