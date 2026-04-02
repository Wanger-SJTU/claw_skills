# arXiv 论文日报 Skill

每天自动抓取 arXiv cs.AI 论文，智能分类到 7 个重点领域，生成标准化报告并上传到 ima。

## 依赖关系

**✅ 自包含设计**：所有脚本已移至 skill 目录，无需外部依赖。

### 脚本文件（自包含）
- `~/.agents/skills/arxiv-daily/scripts/fetch_papers.py` - 抓取论文（字段名、翻译逻辑）
- `~/.agents/skills/arxiv-daily/scripts/classify_papers.py` - 分类和生成报告（领域名称、格式要求）
- `~/.agents/skills/arxiv-daily/scripts/run_daily.sh` - 定时任务脚本（测试验证）
- `~/.agents/skills/arxiv-daily/scripts/test_arxiv_report.sh` - 测试脚本
- `~/.agents/skills/arxiv-daily/scripts/validate_papers_json.py` - 数据验证

### 定时任务
- **任务ID**: `ea0ae62d-a898-4c43-b5aa-5836407338e9`
- **名称**: arxiv-daily-summary
- **时间**: 每天 11:30（周二到周六）
- **命令**: `bash ~/.agents/skills/arxiv-daily/scripts/run_daily.sh`
- **查看**: `openclaw cron list | grep arxiv`
- **更新**: `openclaw cron edit ea0ae62d-a898-4c43-b5aa-5836407338e9 --message "bash ~/.agents/skills/arxiv-daily/scripts/run_daily.sh"`

### 同步检查清单
修改 skill 后，检查以下内容是否需要更新：

- [ ] 字段名是否一致（`link` 不是 `url`）
- [ ] 领域名称是否一致（`LLM推理优化` 不是 `LLM 推理优化`）
- [ ] 多领域分类逻辑（`areas` 数组）
- [ ] MoE 优先级逻辑（关键词检查）
- [ ] 翻译重试机制（3 次）
- [ ] 格式要求（checklist + 详细推荐）
- [ ] 内容详细程度（完整摘要）
- [ ] 测试脚本检查项
- [ ] **定时任务路径**（如果脚本移动，需要更新 cron job）

## 任务描述

- **触发时间**：每天 11:30（通过 cron 或 heartbeat）
- **执行流程**：
  1. 11:30 - 抓取昨天 cs.AI 领域所有论文
  2. 11:31 - 使用 GLM-4 API 分类论文到 7 个领域
  3. 11:32 - 生成两种格式报告（本地完整版 + ima 上传版）
  4. 11:33 - 上传到 ima，发送飞书消息给二哥

## 7 个重点领域

1. **边缘部署优化**
   - 关键词：edge deployment, mobile ai, on-device, iot, embedded
   - 应用：移动设备、IoT、嵌入式系统

2. **模型基础架构优化**
   - 关键词：model architecture, efficient training, compression, pruning, quantization, distillation
   - 应用：模型压缩、训练加速、架构搜索

3. **LLM推理优化**
   - 关键词：inference acceleration, kv cache, speculative decoding, latency, throughput
   - 应用：大模型生产部署、推理加速

4. **MoE（混合专家）**
   - 关键词：moe, mixture of experts, sparse activation, expert routing
   - 应用：大规模稀疏模型

5. **多模态**
   - 关键词：multimodal, vision-language, audio-visual, cross-modal
   - 应用：视觉问答、图像描述、多模态对话

6. **Agent**
   - 关键词：ai agents, tool use, planning, reasoning, autonomous
   - 应用：自动化任务、决策支持、智能助手

7. **记忆**
   - 关键词：memory systems, long-context, rag, retrieval, context
   - 应用：长期记忆、知识管理、上下文理解

## 标准输出格式

### 本地完整版（~350KB）
- 路径：`~/workspace/arxiv_full_YYYYMMDD.md`
- 内容：
  - 统计信息（总论文数、各领域数量）
  - 重点推荐概览（每个领域前 5 篇）
  - 完整论文列表（全部论文，包含详细摘要）

### ima 上传版（~10KB）
- 路径：`~/workspace/arxiv_ima_YYYYMMDD.md`
- 内容：
  - 论文阅读清单（checklist 格式）
  - 重点论文推荐（每个领域前 5 篇）
  - 每篇论文包含：
    - 标题、作者、ID、链接
    - 完整中文摘要
    - 技术亮点（3-5 点）
    - 性能表现（如有）
    - 应用价值（详细展开）

## 执行流程

### 1. 抓取论文（11:30）
```bash
python3 ~/.agents/skills/arxiv-daily/scripts/fetch_papers.py \
  --date YYYY-MM-DD \
  --output ~/workspace/arxiv_papers_YYYYMMDD.json
```

**核心要求**：
- 使用 arXiv RSS feed：`http://export.arxiv.org/rss/cs.AI`
- 翻译所有摘要为中文（使用 GLM-4，失败重试 3 次）
- 保存字段：
  - `title` - 标题
  - `authors` - 作者
  - `summary` - 英文摘要
  - `summary_cn` - 中文摘要（必需）
  - `link` - arXiv 链接（**注意：使用 `link` 不是 `url`**）
  - `published` - 发布时间

### 2. 分类论文（11:31）
```bash
python3 ~/.agents/skills/arxiv-daily/scripts/classify_papers.py \
  --input ~/workspace/arxiv_papers_YYYYMMDD.json \
  --date YYYY-MM-DD \
  --output-full ~/workspace/arxiv_full_YYYYMMDD.md \
  --output-ima ~/workspace/arxiv_ima_YYYYMMDD.md \
  --skip-classify  # 如果已有分类数据
```

**核心要求**：
- **多领域分类**：一篇论文可以属于多个领域（`areas` 数组）
- **MoE 优先级**：关键词检查优先于 GLM API
- **翻译重试**：如果 `summary_cn` 缺失，自动翻译（3 次重试）
- **统一字段名**：所有地方使用 `link` 不是 `url`
- **领域名称统一**：使用 "LLM推理优化"（无空格）

### 3. 上传 ima（11:32）
```bash
# 使用 ima-note skill 上传
# 文件：~/workspace/arxiv_ima_YYYYMMDD.md
# 标题：arXiv cs.AI 论文日报 - YYYY-MM-DD
```

### 4. 发送消息（11:33）
```bash
# 发送给二哥（ou_90a1b667df3d9b196a2c890c6c448f5e）
# 内容包含：
# - 统计信息（总论文数、各领域数量）
# - 重点推荐（每个领域 1-2 篇）
# - ima 文档链接
```

## 测试和验证

### 自动化测试
```bash
# 测试脚本
~/.agents/skills/arxiv-daily/scripts/test_arxiv_report.sh YYYYMMDD

# 数据验证
python3 ~/.agents/skills/arxiv-daily/scripts/validate_papers_json.py \
  --input ~/workspace/arxiv_papers_YYYYMMDD.json
```

### 测试项
- ✅ 论文 ID 和链接正确提取
- ✅ 所有领域都有论文（7 个领域）
- ✅ checklist 和详细推荐使用相同论文列表
- ✅ 摘要是中文（不是英文）
- ✅ 内容按主题分类
- ✅ 内容详细程度符合要求（完整摘要 + 详细技术亮点）
- ✅ 上传到 ima 成功

## 常见问题

### 1. 论文 ID 缺失
**症状**：生成的报告中论文 ID 为空
**原因**：字段名错误（使用了 `url` 而不是 `link`）
**解决**：确保 JSON 中使用 `link` 字段

### 2. 某个领域为空
**症状**：某个领域（如 MoE）没有论文
**原因**：
- 分类逻辑错误（单领域分类）
- 领域名称不匹配（有空格 vs 无空格）
**解决**：
- 使用多领域分类（`areas` 数组）
- MoE 关键词优先级检查

### 3. 摘要是英文
**症状**：生成的报告中包含英文摘要
**原因**：翻译 API 失败，没有重试
**解决**：
- 添加翻译重试机制（3 次）
- 生成前检查所有摘要是否为中文

### 4. 内容太简略
**症状**：技术亮点只有一句话
**原因**：使用了简短要点，没有详细展开
**解决**：
- 使用完整中文摘要
- 技术亮点详细展开（3-5 点）
- 添加应用场景说明

### 5. checklist 和详细推荐不匹配
**症状**：checklist 中的论文在详细推荐中找不到
**原因**：两个函数使用不同的逻辑
**解决**：使用同一个论文列表，统一筛选逻辑

## 文件清单

### 脚本文件（skill 目录，自包含）
- `~/.agents/skills/arxiv-daily/scripts/fetch_papers.py` - 抓取论文
- `~/.agents/skills/arxiv-daily/scripts/classify_papers.py` - 分类和生成报告
- `~/.agents/skills/arxiv-daily/scripts/run_daily.sh` - 主流程脚本
- `~/.agents/skills/arxiv-daily/scripts/test_arxiv_report.sh` - 测试脚本
- `~/.agents/skills/arxiv-daily/scripts/validate_papers_json.py` - 数据验证

### 文档文件
- `~/.agents/skills/arxiv-daily/docs/template.md` - 标准模板
- `~/.agents/skills/arxiv-daily/docs/troubleshooting.md` - 故障排查指南

### 输出文件（workspace 目录）
- `~/workspace/arxiv_papers_YYYYMMDD.json` - 论文数据
- `~/workspace/arxiv_full_YYYYMMDD.md` - 完整版报告
- `~/workspace/arxiv_ima_YYYYMMDD.md` - ima 上传版
- `~/workspace/arxiv_doc_url_YYYYMMDD.txt` - 飞书文档链接

## 核心修复总结

1. ✅ **字段名**：使用 `link` 不是 `url`
2. ✅ **领域名称**：统一为 "LLM推理优化"（无空格）
3. ✅ **多领域分类**：`areas` 数组，不是单个 `area`
4. ✅ **MoE 优先级**：关键词检查优先于 GLM API
5. ✅ **翻译重试**：3 次重试，失败时记录日志
6. ✅ **格式一致**：checklist 和详细推荐使用相同论文列表
7. ✅ **内容详细**：使用完整中文摘要，不是简短要点

## 联系人

- **接收人**：二哥（ou_90a1b667df3d9b196a2c890c6c448f5e）
- **ima 知识库**：ima-note skill
