---
name: zhihu-note
description: 抓取知乎内容（专栏文章、问答回答、收藏夹），提取文字，保存为 Markdown。当用户分享知乎链接或要求抓取知乎内容、同步收藏夹时使用。
metadata:
  author: wanger
  version: "2.0.0"
---

# zhihu-note Skill

抓取知乎内容，使用 Chrome CDP 浏览器自动化获取（解决 httpOnly cookie 限制）。

## 前置条件

1. **Chrome CDP 已启动**：
   ```bash
   # 检查是否运行
   curl -s http://127.0.0.1:9222/json/version | head -1
   ```

2. **Cookies 配置**（收藏夹同步需要）：
   - 保存在 `~/cookies-zhihu.json`
   - 导出方法：Chrome 打开 zhihu.com → F12 → Console → 运行：
   ```javascript
   copy(JSON.stringify(document.cookie.split('; ').map(c => {
     const [name, ...rest] = c.split('=');
     return { name, value: rest.join('='), domain: '.zhihu.com', path: '/',
       expires: Date.now()/1000 + 86400*30, size: name.length + rest.join('=').length,
       httpOnly: false, secure: false, session: false, priority: 'Medium',
       sameParty: false, sourceScheme: 'Secure', sourcePort: 443 };
   })))
   ```
   - 把输出发给机器人保存

## 使用方法

### 列出所有收藏夹
```bash
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --list
```

### 同步指定收藏夹
```bash
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection "收藏夹名称"
```

示例：
```bash
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection "体系结构"
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection "LLM&SD"
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" --collection "再入门系列"
```

### 抓取单篇文章
```bash
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" "https://zhuanlan.zhihu.com/p/xxx"
python3 "$AGENTS_SKILL_DIR/zhihu_fetch.py" "https://www.zhihu.com/question/xxx/answer/xxx"
```

## 收藏夹 ID 映射（共31个）

所有收藏夹已映射为人类可读名称，支持按名称同步：

| 名称 | ID | 篇数 |
|------|-----|------|
| 我的收藏 | 735316727 | 692 |
| 体系结构 | 748264240 | 220 |
| AgentCLI | 997407004 | 34 |
| LLM&SD | 918018050 | 173 |
| 面试 | 998620770 | 0 |
| 有趣的东西 | 98813242 | 58 |
| 再入门系列 | 99879178 | 19 |
| 学习 | 120372715 | 43 |
| ISP&计算摄影 | 935996897 | 9 |
| dl论文 | 369167380 | 160 |
| 走向cs | 117821719 | 91 |
| 优化 | 664273183 | 54 |
| 编程向 | 104952719 | 67 |
| 机器学习！ | 127105308 | 59 |
| cc | 116719403 | 24 |
| 硬件 | 824683933 | 7 |
| AI infra | 977649551 | 10 |
| tvm | 819468788 | 7 |
| 模型部署那些事 | 633642529 | 18 |
| 相机算法相关 | 441784987 | 8 |
| 有用的方向思考 | 290303825 | 12 |
| 笔试面试 | 241495232 | 6 |
| 哪天有房子呢 | 111398547 | 23 |
| 抽象思考 | 824683279 | 4 |
| 安全 | 831480954 | 1 |
| 投资学习 | 774806875 | 1 |
| 故事 | 922698241 | 1 |
| 注销 | 297416288 | 1 |
| 饮食 | 915518165 | 1 |
| 神话源起 | 236298516 | 2 |
| 摄影 | 983132250 | 4 |

## 输出格式

保存到 `~/codes/collections/zhihu/{收藏夹名称}/`

文件名：`{标题}.md`（去除特殊字符，截断50字符）

内容：
```markdown
# 标题

来源: https://zhuanlan.zhihu.com/p/xxx

正文内容...
```

## 同步策略

- **增量同步**：已存在的文章自动跳过，不重复下载
- **CDP 提取**：每篇文章通过 Chrome 渲染获取完整正文
- **请求间隔**：每篇文章之间等待2秒，避免频率限制
- **失败重试**：失败的跳过，不阻塞后续文章

## 已知问题

- **知乎回答（Answer类型）**：部分回答可能因内容过短（<100字符）被跳过
- **答案折叠**：已折叠的回答无法获取完整内容
- **已删文章**：知乎上已删除的文章无法抓取
