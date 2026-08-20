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
- **增量同步**：已存在的 `.md` 文件自动跳过
- **Pin（想法）类型**：自动跳过
- **错误处理**：遇到验证码/IP 限制（40362）立即停止并报告
- **请求间隔**：每篇文章间隔 2-3 秒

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