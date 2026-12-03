---
name: zhihu-note
description: 抓取知乎内容（专栏文章、问答回答、收藏夹），提取文字，保存为 Markdown。当用户分享知乎链接或要求抓取知乎内容、同步收藏夹时使用。
metadata:
  author: wanger
  version: "3.0.0"
---

# zhihu-note Skill

抓取知乎内容，使用 Playwright CDP 连接用户 Chrome（无需手动管理 cookies 文件或原始 WebSocket）。

## 前置条件

1. **Chrome 运行中并开启 CDP**：
   ```bash
   curl -s http://127.0.0.1:9222/json/version | head -1
   ```

2. **Chrome 中已登录知乎**：脚本通过 CDP 连接后使用 Chrome 自身的 cookies 访问 API，不需要单独的 cookies 文件。

## 使用方法

### 列出所有收藏夹
```bash
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --list
```

### 同步指定收藏夹
```bash
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection "收藏夹名称"
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection "体系结构"
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection "LLM&SD"
```

### 同步全部收藏夹
```bash
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection 全部 --all
```

## 技术方案

- **收藏夹列表**：通过 Playwright CDP 连接 Chrome，使用 in-page `fetch()` 调用知乎 API（继承 Chrome 的登录态）
- **文章内容**：同一 Chrome 页面内导航到文章 URL，用 CSS 选择器提取 `.RichContent` / `.Post-RichText` 等内容区域
- **HTML → Markdown**：`zhihu_md.py`，基于 **DOM 树**（BeautifulSoup）转换，保留全部排版语义
- **增量同步**：已存在的 `.md` 文件自动跳过
- **Pin（想法）类型**：自动跳过
- **错误处理**：遇到验证码/IP 限制（40362）立即停止并报告
- **请求间隔**：每篇文章间隔 2-3 秒

## ⚠️ 排版完整性（2026-12-03 重写，务必遵守）

旧版用正则剥标签（`re.sub(r'<[^>]+>', '', html)`），把结构信息全扔了 ——
标题、加粗、代码块、引用、表格全丢，相邻块被粘成一行
（"GPU DirectGPU Direct 是 NVIDIA…"），还混入作者 bio、"314 人赞同了该文章"
这类页面噪声。**现在一律走 `zhihu_md.py` 的 DOM 转换**，不要改回正则。

转换器要点：

| 元素 | 处理 |
|------|------|
| h1–h6 | `#` … `######`（去掉 `<b>` 造成的冗余 `## **x**`） |
| strong / b | `**文字**` |
| em / i | `*文字*` |
| code | `` `文字` `` |
| pre | ``` 围栏代码块 |
| blockquote | `> 引用` |
| ul / ol / li | `- ` / `1. `（保留嵌套） |
| table | GFM 表格 |
| a | `[文字](url)` |
| img / figure | `![alt](url)`，**独立成段**；figcaption 转 `> 图注` |
| `span.ztext-math[data-tex]` | `$...$` / `$$...$$`（**只取 data-tex**，内部 MathJax 副本会重复输出） |

三个必须记住的坑：

1. **正文容器要取「最长」匹配，不能 `select_one`**。
   回答页（/question/…/answer/…）有多条回答，第一条常是「赞同了 xx 的回答」
   这种 55 字符的短壳 → 选它会转换出空正文。
2. **正文外层 class 是 `CopyrightRichText-richText`**，噪声规则里**不能**写
   `^Copyright` —— 会把整篇正文杀掉（2026-12-03 实测，转换结果 0 字符）。
3. **图片必须落本地 `asset/`**。知乎图床防盗链：curl 直接打返回 567（UA 校验），
   但 urllib 带正常 UA 能下。远程 URL 留在线上必 404。
   目录结构 `<收藏夹>/<slug>/asset/<md5(url)[:10]>.jpg`，md 里引用 `asset/<name>`。

## 历史存量修复

2026-12-03 之前的文章多数已被压平成纯文本（1245 篇里 533 篇）。
用 `zhihu_repair.py` 按 `source` URL 重抓重生成：

```bash
python3 "$AGENTS_SKILL_DIR/zhihu_repair.py" --dry-run --limit 20   # 先看清单
python3 "$AGENTS_SKILL_DIR/zhihu_repair.py" --limit 50            # 修 50 篇
python3 "$AGENTS_SKILL_DIR/zhihu_repair.py" --file "0.raw/zhihu/xxx.md"
```

保留原 front matter，只换正文。图片同时落本地。

## front matter 必须与存量一致

```yaml
---
title: "..."
date: 2026-07-31
tags: [知乎]
source: https://zhuanlan.zhihu.com/p/...
wiki: false
nav_hidden: true
disableNunjucks: true
permalink: "/collections/0.raw/zhihu/<收藏夹>/<slug>/"
---
```

缺 permalink → hexo 猜路由，中文 + 特殊字符会生成不可访问的 URL。

## 输出

- 目录：`/home/wanger/codes/collections/0.raw/zhihu/{收藏夹名}/`
- 文件名：`{标题}.md`
- Front matter：title, date, tags, source

## 常见错误

| 错误 | 原因 | 解决 |
|------|------|------|
| 401_AUTH | Chrome 中未登录知乎 | 在 Chrome 中登录 zhihu.com |
| IP 限制 (40362) | 请求过于频繁 | 等待一段时间后重试 |
| 验证码 | 知乎反爬触发 | 等待或换 IP |
| CDP 连接失败 | Chrome 未运行或未开启调试端口 | 启动 Chrome 时加 `--remote-debugging-port=9222` |

## 收藏夹列表

共 31 个收藏夹，名称见 `zhihu_fetch.py` 中的 `COLLECTION_MAP`。

## 坑位速查（2026-12-03 实测）

| 现象 | 根因 | 解法 |
|---|---|---|
| 图片全下不下来 | WebP 魔数用 `data[:3]` 比 4 字节 `b'RIFF'`，永远不等 | `_is_image()` 按各格式真实字节数比 |
| 想法(pins)正文为空 | 容器 class 与专栏/回答不同 | `div.ContentItem.PinItem > div.RichContent-inner > span#content`；链接卡在兄弟节点，标题取 `a[data-text]` |
| 链接卡标题带「赞同数·评论数」 | `a.get_text()` 把整个卡片的文字拼进来 | 用 `a[data-text]` 或 `.LinkCard-title` |
| 排版没改进的稿子远程图永远在 | 图片下载排在改进判定之后 | 下载提到判定之前 |
| 「清理 HTML 残留」被误判成内容缩水 | 护栏比原始字符数，旧稿残留标签虚增长度 | 比可见文本 `visible_len()`，相对+绝对双阈值 |
| 抓回来是「该内容已被作者删除」 | 上游原文已被删 | `is_deleted_content()` 识别后**保留本地副本**，不覆盖，标记终态 |
| 图片 URL 下载失败 | Typora 导出尾巴 `?source=xxx needBackground=1` 含空格 | 剥掉尾部空格再下 |
| 护栏拒绝写回后原文已丢 | 覆盖了才判断 | 先 `git checkout --` 回滚再改 |
| 存量修复跑到一半进程消失 | nohup/setsid 起的进程在工具调用结束时被连带回收 | systemd --user unit 托管 |
| 修好了但明天同步又变扁平 | `sync_zhihu_fast.py` 是每小时跑的入口，还在用正则版 | 定时脚本必须一起改调 `zhihu_md` |

**关键口径**：`0.raw/**` 不上线（NAS 与 Pages 都 404），知乎内容只通过 `1.docs` 上线。改完 0.raw 别急着上线，先确认目标是不是 1.docs。
