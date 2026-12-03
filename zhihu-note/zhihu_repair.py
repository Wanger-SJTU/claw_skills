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


_HTML_TAG_RE = re.compile(r'<[^>]+>')


def visible_len(md):
    """Markdown 正文的可见文本长度（用于判断内容是否缩水）。

    剥离原始 HTML 标签残留、Markdown 语法符号、图片/链接的 URL 部分，
    只留读者真正能看到的文字。
    """
    t = _HTML_TAG_RE.sub('', md)
    t = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', t)          # 图片
    # 链接 → 文字；但链接文字本身就是 URL 时不算可见内容
    # （旧稿常把裸 URL 当链接文字，如 "[https://zhuanlan.zhihu.com/p/37058340](...)"）
    def _link(m):
        label = m.group(1)
        if re.match(r'^https?://', label.strip()):
            return ''
        return label
    t = re.sub(r'\[([^\]]*)\]\([^)]*\)', _link, t)
    t = re.sub(r'https?://\S+', '', t)                        # 裸 URL
    t = re.sub(r'[`*#>|]', '', t)
    t = re.sub(r'\s+', '', t)
    return len(t)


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

    # 取整个 body，交给 zhihu_md.pick_content 在 Python 侧挑正文容器。
    # ⚠️ 不要在浏览器端用窄选择器取 innerHTML —— 想法(pins)页和部分问答页
    #    的容器 class 与专栏/回答不同，窄选择器会取不到（empty content）。
    #    Python 侧的 pick_content 已覆盖所有类型且取「最长」匹配。
    html = page.evaluate('() => document.body ? document.body.innerHTML : ""')
    if not html or len(html) < 200:
        return False, 'empty content'

    # 原文已被作者删除 / 已不存在 → 本地副本是唯一来源，绝不覆盖
    if zhihu_md.is_deleted_content(html):
        return False, 'upstream deleted, kept local'

    md = zhihu_md.html_to_md(html)
    # 门槛 50 太严 —— 想法（pins）正文常常只有一句话（20~40 字）。
    # 真正的质量闸门是下面的「可见文本不得缩水」，这里只拦空壳。
    if len(md.strip()) < 8:
        return False, 'too short'
    # 幂等：只有新版结构分更高（或正文更长且不更差）才写回。
    # 否则已修好的文件会被反复重抓、反复改写。
    old_body = text.split('---', 2)[-1]
    old_score = structure_score(old_body)
    new_score = structure_score(md)

    # ⚠️ 图片落地必须在「改进判定」之前做。
    #    踩过的坑：2026-12-03 图像下载在判定之后 → 排版没改进的稿子
    #    直接被跳过，远程图永远没机会落地（线上必 404）。
    col_dir = os.path.dirname(path)
    slug = os.path.splitext(os.path.basename(path))[0]
    asset_dir = os.path.join(col_dir, slug, 'asset')
    md, img_ok, img_fail = zhihu_md.download_images(md, None, asset_dir)
    old_remote = bool(re.search(r'!\[[^\]]*\]\(https?://', old_body))
    new_remote = bool(re.search(r'!\[[^\]]*\]\(https?://', md))
    # ⚠️ 护栏：正文可见文本不得显著缩水。
    #    踩过的坑：2026-12-03 用整页 body 交给 pick_content，结果在回答页
    #    选中了「作者栏/赞同栏」这类短容器，把 6919 字符正文覆盖成 239 字符。
    #    正文缩水一律拒绝写回。
    #    比较必须用「可见文本」而非原始字符数 —— 旧稿常残留原始 HTML 标签
    #    （如 <a data-hash="48c06a8e...">），原始长度虚增好几倍，
    #    直接比会把「HTML 残留清理」这种正确修复误判成缩水。
    old_vis = visible_len(old_body)
    new_vis = visible_len(md)
    # 缩水判定要「相对 + 绝对」双阈值：
    #   只用相对阈值会把小文件误杀（"@廖振宇:" 5 字 → "廖振宇:" 4 字也算缩水 20%），
    #   但小文件的这种差异恰恰是「HTML 残留被清理」的正确修复。
    #   绝对阈值 > 10 字才算真丢失（6919 → 239 这种）。
    if new_vis < old_vis * 0.9 and (old_vis - new_vis) > 10:
        return False, 'content shrank (%d→%d visible), rejected' % (old_vis, new_vis)
    # 「清掉原始 HTML 残留」本身就算改进 —— 旧稿常把 <a data-hash="..."> 直接
    # 留在正文里，页面渲染出来是一坨标签。这类稿件结构分和长度都可能不变。
    old_raw_html = bool(_HTML_TAG_RE.search(old_body))
    new_raw_html = bool(_HTML_TAG_RE.search(md))
    html_cleaned = old_raw_html and not new_raw_html
    # 链接卡标题修复：旧稿把裸 URL 当链接文字（渲染出来是一长串地址），
    # 新稿换成正常标题 —— 结构分/长度都可能不变，但可读性明显变好。
    def _url_labeled_links(t):
        return set(re.findall(r'\[(https?://[^\]]*)\]\([^)]*\)', t))
    link_title_fixed = (bool(_url_labeled_links(old_body))
                        and not _url_labeled_links(md)
                        and len(re.findall(r'\[[^\]]+\]\([^)]*\)', md))
                        >= len(re.findall(r'\[[^\]]+\]\([^)]*\)', old_body)))
    improved = (new_score > old_score) or (old_remote and not new_remote) \
        or html_cleaned or link_title_fixed \
        or (len(md) > len(old_body) * 1.05 and new_score >= old_score)
    if not improved:
        return False, 'no improvement (score %d→%d)' % (old_score, new_score)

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
            elif 'no improvement' not in note and 'empty content' not in note \
                    and 'upstream deleted' not in note:
                fail += 1
                errors[note] = errors.get(note, 0) + 1
                print('  ✗', note)
            else:
                # 「无改进」「取不到正文」「上游已删除」也算处理过，避免反复重抓。
                # - 无改进：已经是最好的版本
                # - 取不到正文：可能是临时风控，失败原因单独统计
                # - 上游已删除：本地副本是唯一来源，终态，保留原样
                done.add(rel)
                if 'empty content' in note:
                    fail += 1
                    errors[note] = errors.get(note, 0) + 1
                    print('  ✗', note)
                elif 'upstream deleted' in note:
                    print('  · 原文已被作者删除，保留本地副本')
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
