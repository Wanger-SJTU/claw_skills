#!/usr/bin/env python3
"""
知乎内容抓取 - CDP浏览器版
支持单篇文章抓取和收藏夹批量同步

用法:
  单篇: python3 zhihu_fetch.py <url>
  收藏: python3 zhihu_fetch.py --collection "收藏夹名称"
  列出收藏夹: python3 zhihu_fetch.py --list
"""
import websocket, json, time, re, os, sys, urllib.request
from datetime import datetime

# ========== 配置 ==========
CDP_BROWSER = 'ws://127.0.0.1:9222/devtools/browser/5fb986d5-8c24-459e-bb0b-52d6c729793d'
COOKIES_PATH = os.path.expanduser('~/cookies-zhihu.json')
OUTPUT_BASE = os.path.expanduser('~/codes/collections/zhihu')

# 收藏夹名称→ID 映射（通过 API 发现）
COLLECTION_MAP = {
    '我的收藏':       '735316727',
    '体系结构':       '748264240',
    'AgentCLI':      '997407004',
    'LLM&SD':       '918018050',
    '面试':           '998620770',
    '有趣的东西':     '98813242',
    '再入门系列':     '99879178',
    '学习':           '120372715',
    '有用的方向思考': '290303825',
    '相机算法相关':   '441784987',
    '摄影':          '983132250',
    'AI infra':      '977649551',
    'tvm':           '819468788',
    '编程向':         '104952719',
    'ISP&计算摄影':   '935996897',
    'dl论文':        '369167380',
    '走向cs':        '117821719',
    '神话源起':       '236298516',
    '投资学习':       '774806875',
    '模型部署那些事': '633642529',
    '优化':           '664273183',
    '抽象思考':      '824683279',
    '故事':          '922698241',
    '饮食':          '915518165',
    '硬件':           '824683933',
    '机器学习！':     '127105308',
    '安全':          '831480954',
    'cc':            '116719403',
    '笔试面试':       '241495232',
    '哪天有房子呢':   '111398547',
    '注销':          '297416288',
}
# ========== 配置 ==========

def sanitize(title, max_len=50):
    title = re.sub(r'[<>:"/\\|?*\n\r]', '_', title)
    return title[:max_len].strip()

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

def get_collection_items(collection_id):
    items = []
    offset = 0
    while True:
        url = f'https://api.zhihu.com/collections/{collection_id}/items?offset={offset}&limit=20'
        data = api_get(url)
        for item in data.get('data', []):
            c = item.get('content', {})
            ct = c.get('type', '')
            if ct == 'article':
                items.append({'type': 'article', 'id': c['id'],
                              'title': c.get('title', c.get('excerpt_title', '?'))})
            elif ct == 'answer':
                qid = c.get('question', {}).get('id', '')
                aid = c.get('id', '')
                if qid and aid:
                    items.append({'type': 'answer', 'qid': qid, 'aid': aid,
                                  'title': f'Answer-{aid}'})
        if data.get('paging', {}).get('is_end'):
            break
        offset += 20
        time.sleep(0.5)
    return items

def list_collections():
    """列出所有收藏夹"""
    collections = []
    for offset in [0, 20]:
        url = f'https://api.zhihu.com/people/wang-er-90-86/collections?limit=20&offset={offset}'
        try:
            data = api_get(url)
            for c in data.get('data', []):
                collections.append({
                    'id': str(c['id']),
                    'title': c['title'],
                    'count': c.get('item_count', 0)
                })
        except Exception as e:
            print(f"获取失败: {e}")
    collections.sort(key=lambda x: x['title'])
    print(f"共 {len(collections)} 个收藏夹:\n")
    print(f"  {'ID':>12} | {'篇数':>4} | 名称")
    print('  ' + '-' * 40)
    for c in collections:
        print(f"  {c['id']:>12} | {c['count']:>4} | {c['title']}")
    print("\n使用方法:")
    print(f"  python3 zhihu_fetch.py --collection \"体系结构\"")
    print(f"  python3 zhihu_fetch.py --collection \"LLM&SD\"")

def fetch_via_cdp(browser_ws, url):
    """用CDP打开URL并提取正文"""
    def bsend(msg):
        browser_ws.send(json.dumps(msg))
        try:
            return json.loads(browser_ws.recv())
        except:
            return {}

    r = bsend({'id': 1, 'method': 'Target.createTarget', 'params': {'url': url}})
    tab_id = r.get('result', {}).get('targetId', '')
    if not tab_id:
        return None

    tab_ws = None
    try:
        tab_ws = websocket.create_connection(
            f'ws://127.0.0.1:9222/devtools/page/{tab_id}',
            suppress_raise=True, sock_opt=(None, None, 8192)
        )
        def tsend(msg):
            tab_ws.send(json.dumps(msg))
            try:
                return json.loads(tab_ws.recv())
            except:
                return {}

        for _ in range(15):
            time.sleep(2)
            r = tsend({'id': 1, 'method': 'Runtime.evaluate',
                       'params': {'expression': 'document.readyState', 'returnByValue': True}})
            if r.get('result', {}).get('result', {}).get('value') == 'complete':
                break

        r = tsend({'id': 2, 'method': 'Runtime.evaluate',
                   'params': {'expression': 'document.title', 'returnByValue': True}})
        title = (r.get('result', {}).get('result', {}).get('value', '') or '').replace(' - 知乎', '').strip()

        r = tsend({'id': 3, 'method': 'Runtime.evaluate',
                   'params': {'expression': 'document.body.innerText', 'returnByValue': True}})
        content = (r.get('result', {}).get('result', {}).get('value', '') or '')

        return {'title': title, 'content': content}

    finally:
        if tab_ws:
            tab_ws.close()
        bsend({'id': 998, 'method': 'Target.closeTarget', 'params': {'targetId': tab_id}})

def fetch_single(url, output_dir=None):
    """抓取单篇文章"""
    # 解析URL
    article_id = re.search(r'zhihu\.com/p/(\d+)', url)
    answer = re.search(r'zhihu\.com/question/(\d+)/answer/(\d+)', url)
    if article_id:
        fetch_url = f'https://zhuanlan.zhihu.com/p/{article_id.group(1)}'
        fname_id = article_id.group(1)
    elif answer:
        fetch_url = f'https://www.zhihu.com/question/{answer.group(1)}/answer/{answer.group(2)}'
        fname_id = answer.group(2)
    else:
        print("ERROR:PARSE_FAILED - 无法解析URL")
        return

    output_dir = output_dir or os.path.join(OUTPUT_BASE, '我的收藏')
    os.makedirs(output_dir, exist_ok=True)

    print(f"抓取: {fetch_url}")
    browser = websocket.create_connection(CDP_BROWSER, suppress_raise=True)
    result = fetch_via_cdp(browser, fetch_url)
    browser.close()

    if not result or not result['content'] or len(result['content']) < 100:
        print("ERROR:FETCH_FAILED - 内容获取失败")
        return

    title = result['title'] or fname_id
    safe = sanitize(title)
    out_path = os.path.join(output_dir, f'{safe}.md')
    with open(out_path, 'w') as f:
        f.write(f"# {title}\n\n来源: {url}\n\n{result['content'][:8000]}")
    print(f"✓ 保存: {out_path} ({len(result['content'])} 字符)")

def sync_collection(collection_name):
    """同步指定收藏夹"""
    collection_id = COLLECTION_MAP.get(collection_name)
    if not collection_id:
        print(f"错误: 未知收藏夹 '{collection_name}'")
        print(f"可用收藏夹: {', '.join(sorted(COLLECTION_MAP.keys()))}")
        sys.exit(1)

    col_dir = os.path.join(OUTPUT_BASE, collection_name)
    os.makedirs(col_dir, exist_ok=True)

    print(f"同步收藏夹 '{collection_name}' (ID: {collection_id})")
    items = get_collection_items(collection_id)
    print(f"共 {len(items)} 篇文章\n")

    existing = set(os.listdir(col_dir))

    browser = websocket.create_connection(CDP_BROWSER, suppress_raise=True)

    ok, fail, skip = 0, 0, 0
    for i, item in enumerate(items):
        fname = sanitize(item['title']) + '.md'
        if fname in existing:
            print(f"  [{i+1}/{len(items)}] 跳过(已存在): {item['title'][:35]}")
            skip += 1
            continue

        url = (f"https://zhuanlan.zhihu.com/p/{item['id']}"
               if item['type'] == 'article'
               else f"https://www.zhihu.com/question/{item['qid']}/answer/{item['aid']}")

        print(f"  [{i+1}/{len(items)}] {item['title'][:35]}... ", end='', flush=True)
        result = fetch_via_cdp(browser, url)

        if result and result['content'] and len(result['content']) > 100:
            title = result['title'] or item['title']
            content = f"# {title}\n\n来源: {url}\n\n{result['content'][:8000]}"
            fname_out = sanitize(title) + '.md'
            with open(os.path.join(col_dir, fname_out), 'w') as f:
                f.write(content)
            print(f"✓ 保存: {fname_out[:40]}")
            ok += 1
        else:
            print(f"✗ 失败")
            fail += 1

        time.sleep(2)

    browser.close()
    print(f"\n完成: 成功 {ok}, 失败 {fail}, 跳过 {skip}")

def main():
    args = sys.argv[1:]

    if '--list' in args or '-l' in args:
        list_collections()
        return

    if '--collection' in args:
        idx = args.index('--collection')
        collection_name = args[idx + 1] if idx + 1 < len(args) else None
        if not collection_name:
            print("错误: 需要指定收藏夹名称")
            print("使用 --list 查看所有收藏夹")
            sys.exit(1)
        sync_collection(collection_name)
        return

    if len(args) >= 1 and not args[0].startswith('-'):
        url = args[0]
        output_dir = args[1] if len(args) > 1 else None
        fetch_single(url, output_dir)
        return

    print(__doc__)
    print("\n示例:")
    print("  python3 zhihu_fetch.py --list")
    print("  python3 zhihu_fetch.py --collection \"体系结构\"")
    print("  python3 zhihu_fetch.py \"https://zhuanlan.zhihu.com/p/xxx\"")

if __name__ == '__main__':
    main()
