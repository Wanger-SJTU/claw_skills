#!/usr/bin/env python3
"""批量修复 0.raw/zhihu 下排版损坏的历史文章。

背景（2026-12-03）：旧版 html_to_md 用正则剥标签，把标题/加粗/代码块/
引用/表格全丢了，还把相邻块粘成一行，并混入作者 bio、"N 人赞同了该文章"
这类页面噪声。存量 1245 篇里 533 篇已退化成纯文本。

本脚本按 source URL 重抓原文，用 DOM 转换器（zhihu_md.py）重新生成，
保留原 front matter（title/date/source），图片落本地 asset/。

用法:
  python3 zhihu_repair.py --dry-run --limit 5          # 只看会改什么
  python3 zhihu_repair.py --limit 50                   # 真修 50 篇
  python3 zhihu_repair.py --only-flat --limit 20       # 只修纯文本的
  python3 zhihu_repair.py --file "0.raw/zhihu/xxx.md"   # 修单篇
"""
import os, re, sys, time, json, argparse

SKILL_DIR = os.path.expanduser('~/.agents/skills/zhihu-note')
sys.path.insert(0, SKILL_DIR)
import zhihu_md

ROOT = '/home/wanger/codes/collections'
RAW = os.path.join(ROOT, '0.raw/zhihu')
CDP_URL = 'http://127.0.0.1:9223'


def parse_fm(text):
    """解析 front matter，返回 dict（找不到返回空 dict）。"""
    if not text.startswith('---'):
        return {}
    end = text.find('\n---', 3)
    if end == -1:
        return {}
    fm = {}
    for line in text[3:end].split('\n'):
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        v = v.strip()
        if v.startswith('"') and v.endswith('"'):
            v = v[1:-1]
        fm[k.strip()] = v
    return fm


def is_flat(body):
    """判断是否已被压平成纯文本（没有任何结构标记）。"""
    has_h = bool(re.search(r'^#{1,6} ', body, re.M))
    has_b = '**' in body
    has_code = '```' in body
    has_quote = bool(re.search(r'^> ', body, re.M))
    has_tbl = bool(re.search(r'^\|', body, re.M))
    return not (has_h or has_b or has_code or has_quote or has_tbl)


def structure_score(body):
    """结构完整度打分：标题/加粗/代码/引用/表格/列表各计权重。

    用来判断「新版是否比旧版排版更好」——幂等修复的关键。
    """
    score = 0
    score += 3 * len(re.findall(r'^#{1,6} ', body, re.M))
    score += 2 * len(re.findall(r'^> ', body, re.M))
    score += 2 * len(re.findall(r'^\|', body, re.M))
    score += 2 * body.count('```')
    score += 1 * body.count('**')
    score += 1 * len(re.findall(r'^- ', body, re.M))
    # 段落被粘连（一段里挤了多个句子）是旧版典型特征。
    # ⚠️ 不能跨行匹配：'\s*' 会吃掉换行，把正常分段全判成粘连
    #    （中文本来就「。紧跟中文」，句号后接下一段更是常事）。
    # 只在「同一行内」句号后紧跟中文才算粘连。
    glued = 0
    for line in body.split('\n'):
        glued += len(re.findall(r'[。！？][一-鿿（(]', line))
    score -= min(glued, 10)
    return score


def needs_repair(path):
    """判断该文件是否需要重抓。

    ⚠️ 不能用「有没有 Markdown 结构标记」当判据 —— 知乎有大量
    「1、2、3、…」编号段落（源是 <p> 不是 <li>），转换后依然没有
    标题/加粗/代码块，但排版是好的；只看标记会反复重抓，无限循环。

    也不能用「段落间有没有空行」当判据 —— 旧版正则版同样会输出
    `</p>` → `\n\n`，两者都成立。

    真正的判据是**是否还有可改进的余地**：
      - 正文还引着远程图片（线上必 404）→ 要修
      - 存在粘连的句子（旧版典型特征）→ 要修
      - 结构标记数明显偏少 → 要修
    真正的「是否已修好」由重抓后比较 structure_score 决定（见 repair_one）。
    """
    try:
        text = open(path, encoding='utf-8', errors='ignore').read()
    except OSError:
        return False
    if not text.startswith('---'):
        return False
    fm = parse_fm(text)
    src = fm.get('source', '')
    if not src.startswith('http'):
        return False
    body = text.split('---', 2)[-1].strip()
    if not body:
        return False
    # 远程图 → 必须修（图床防盗链，线上 404）
    if re.search(r'!\[[^\]]*\]\(https?://', body):
        return True
    # 旧版扁平稿的特征（新版转换器产出的都不会命中这三条）：
    #   旧版正则版不处理 strong/em/pre/table/blockquote → 不产出
    #   **、*、```、>、| 这些标记；也不产出 # 标题（<h3> 被替换成裸文字）。
    #   所以「一个结构标记都没有」= 旧版稿。
    #   ⚠️ 不能用「句号后紧跟中文」当粘连判据 —— 中文本来就那样写。
    if structure_score(body) <= 0:
        return True
    return False


STATE_FILE = os.path.expanduser('~/.zhihu-repair-state.json')


def load_state():
    try:
        with open(STATE_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {'done': [], 'failed': {}}


def save_state(state):
    try:
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def collect(only_flat=True, limit=0, skip_done=True):
    """找出待修复文件列表。

    skip_done：用状态文件跳过已处理过的篇目 —— 保证幂等，
    不会把已经修好的文章反复重抓、反复改写。
    """
    state = load_state()
    done = set(state.get('done', []))
    out = []
    for dp, dn, fn in os.walk(RAW):
        dn[:] = [d for d in dn if d != '.git']
        for f in fn:
            if not f.endswith('.md'):
                continue
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, ROOT)
            if skip_done and rel in done:
                continue
            if only_flat and not needs_repair(p):
                continue
            out.append(p)
    out.sort()
    if limit:
        out = out[:limit]
    return out


def repair_one(page, path, verbose=True):
    """重抓并重写单篇。返回 (ok, note)。"""
    text = open(path, encoding='utf-8', errors='ignore').read()
    fm = parse_fm(text)
    src = fm.get('source', '')
    if not src:
        return False, 'no source url'

    try:
        page.goto(src, wait_until='domcontentloaded', timeout=40000)
    except Exception as e:
        return False, 'goto fail: %s' % type(e).__name__
    time.sleep(2)

    html = page.evaluate('''() => {
        const sels = ['div.RichText.Post-RichText','div.Post-RichText','div.RichContent-inner',
                      'div.RichText','.ContentItem-content.RichContent-inner','div[data-zop-article]'];
        for (const s of sels) {
            const e = document.querySelector(s);
            if (e && e.textContent.trim().length > 50) return e.innerHTML;
        }
        return '';
    }''')
    if not html or len(html) < 200:
        return False, 'empty content'

    md = zhihu_md.html_to_md(html)
    if len(md) < 50:
        return False, 'too short'
    # 幂等：只有新版结构分更高（或正文更长且不更差）才写回。
    # 否则已修好的文件会被反复重抓、反复改写。
    old_body = text.split('---', 2)[-1]
    old_score = structure_score(old_body)
    new_score = structure_score(md)
    old_remote = bool(re.search(r'!\[[^\]]*\]\(https?://', old_body))
    new_remote = bool(re.search(r'!\[[^\]]*\]\(https?://', md))
    improved = (new_score > old_score) or (old_remote and not new_remote) \
        or (len(md) > len(old_body) * 1.05 and new_score >= old_score)
    if not improved:
        return False, 'no improvement (score %d→%d)' % (old_score, new_score)

    # 图片落本地
    col_dir = os.path.dirname(path)
    slug = os.path.splitext(os.path.basename(path))[0]
    asset_dir = os.path.join(col_dir, slug, 'asset')
    md, img_ok, img_fail = zhihu_md.download_images(md, None, asset_dir)

    # 保留原 front matter，只换正文
    end = text.find('\n---', 3)
    fm_text = text[:end + 4] if end > 0 else ''
    new_text = fm_text + '\n\n' + md + '\n'
    with open(path, 'w', encoding='utf-8') as f:
        f.write(new_text)
    note = 'ok'
    if img_fail:
        note += ' (图 %d 成功 %d 失败)' % (img_ok, img_fail)
    if verbose:
        print('  ✓ %s  [%s→%d字符]' % (os.path.basename(path)[:40], len(old_body), len(md)))
    return True, note


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--only-flat', action='store_true', default=True)
    ap.add_argument('--all', action='store_true', help='连有结构的也重抓（默认只修纯文本的）')
    ap.add_argument('--file', help='修单篇（相对 ROOT 的路径）')
    ap.add_argument('--delay', type=float, default=2.0)
    args = ap.parse_args()

    if args.file:
        targets = [os.path.join(ROOT, args.file)]
    else:
        targets = collect(only_flat=not args.all, limit=args.limit)
        if not args.all:
            pass
        else:
            targets = collect(only_flat=False, limit=args.limit)

    print('待处理 %d 篇' % len(targets))
    if args.dry_run:
        for p in targets[:30]:
            fm = parse_fm(open(p, encoding='utf-8', errors='ignore').read())
            print('  ', os.path.relpath(p, ROOT), '|', fm.get('source', '?'))
        if len(targets) > 30:
            print('  ... 还有 %d 篇' % (len(targets) - 30))
        return

    from playwright.sync_api import sync_playwright
    ok = fail = 0
    errors = {}
    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(CDP_URL, timeout=20000)
        except Exception as e:
            print('CDP 连接失败: %s' % e)
            return
        ctx = browser.contexts[0]
        page = ctx.new_page()
        state = load_state()
        done = set(state.get('done', []))
        for i, path in enumerate(targets):
            print('[%d/%d] %s' % (i + 1, len(targets), os.path.basename(path)[:44]))
            rel = os.path.relpath(path, ROOT)
            try:
                good, note = repair_one(page, path)
            except Exception as e:
                good, note = False, '%s: %s' % (type(e).__name__, e)
            if good:
                ok += 1
                done.add(rel)
            elif 'no improvement' not in note and 'empty content' not in note:
                fail += 1
                errors[note] = errors.get(note, 0) + 1
                print('  ✗', note)
            else:
                # 「无改进」「取不到正文」也算处理过，避免反复重抓。
                # （取不到正文可能是临时风控，失败原因会单独统计）
                done.add(rel)
                if 'empty content' in note:
                    fail += 1
                    errors[note] = errors.get(note, 0) + 1
                    print('  ✗', note)
            state['done'] = sorted(done)
            save_state(state)
            time.sleep(args.delay)
        page.close()

    print('\n修复成功 %d / 失败 %d' % (ok, fail))
    if errors:
        print('失败原因分布:')
        for k, v in sorted(errors.items(), key=lambda x: -x[1]):
            print('  %4d  %s' % (v, k))


if __name__ == '__main__':
    main()
