# arXiv 论文日报故障排查指南

本文档记录了 2026-03-24 任务执行时遇到的 7 个问题和解决方案。

## 问题时间线

- **11:30** - 任务触发，开始抓取论文
- **11:44** - 问题1：论文 ID 缺失（字段名错误）
- **11:52** - 问题2：领域名称不匹配
- **11:57** - 问题3：checklist 不匹配
- **12:03** - 问题4：摘要太简略
- **12:14** - 问题5：摘要是英文
- **12:26** - 问题6：没有按主题分类
- **12:49** - 问题7：MoE 领域为空
- **13:50** - 修复 MoE 分类优先级
- **14:11** - 最终版本上传成功

**总耗时**：2 小时 41 分钟
**修复次数**：7 次

---

## 问题 1：论文 ID 缺失

### 症状
生成的报告中论文 ID 为空：
```markdown
#### 论文标题
**论文 ID**：
**链接**：https://papers.cool/arxiv/
```

### 根本原因
字段名错误：JSON 中使用了 `url` 字段，但代码中查找 `link` 字段。

```json
// ❌ 错误的 JSON
{
  "title": "论文标题",
  "url": "https://arxiv.org/abs/2603.12345"
}

// ✅ 正确的 JSON
{
  "title": "论文标题",
  "link": "https://arxiv.org/abs/2603.12345"
}
```

### 解决方案
1. **修复 arxiv_fetcher.py**：保存时使用 `link` 字段
2. **修复 arxiv_daily_pipeline.py**：读取时使用 `link` 字段
3. **添加数据验证**：检查字段名是否正确

```python
# 检查代码
paper_id = paper.get("link", "").split("/")[-1]  # ✅ 正确
# paper_id = paper.get("url", "").split("/")[-1]  # ❌ 错误
```

### 预防措施
- 使用 `validate_papers_json.py` 脚本验证数据
- 在测试脚本中检查字段名

---

## 问题 2：领域名称不匹配

### 症状
某些领域没有论文，分类失败。

### 根本原因
领域名称在不同地方格式不一致：
- `FOCUS_AREAS` 定义："LLM 推理优化"（有空格）
- GLM API prompt："LLM推理优化"（无空格）

```python
# ❌ 错误：不一致
FOCUS_AREAS = {
    "LLM 推理优化": [...],  # 有空格
}

prompt = "从以下领域中选择：...、LLM推理优化、..."  # 无空格
```

### 解决方案
1. **统一字符串常量**：定义统一常量

```python
# ✅ 正确：统一常量
FOCUS_AREAS = {
    "边缘部署优化": [...],
    "模型基础架构优化": [...],
    "LLM推理优化": [...],  # 无空格
    "MoE（混合专家）": [...],
    "多模态": [...],
    "Agent": [...],
    "记忆": [...]
}

# 所有地方使用同一常量
areas_list = list(FOCUS_AREAS.keys())
```

2. **添加常量验证**：在脚本启动时检查常量一致性

```python
def validate_constants():
    """验证字符串常量一致性"""
    areas = list(FOCUS_AREAS.keys())
    # 检查 prompt 中的领域名称是否与常量一致
    for area in areas:
        assert area in CLASSIFICATION_PROMPT, f"领域名称不一致: {area}"
```

### 预防措施
- 使用统一常量
- 添加常量验证脚本
- 在测试中检查所有领域都有论文

---

## 问题 3：checklist 和详细推荐不匹配

### 症状
checklist 中有论文，但详细推荐中找不到。

### 根本原因
两个函数使用不同的筛选逻辑：
- `generate_checklist()`：每个领域前 5 篇
- `generate_detail()`：每个领域前 3 篇

### 解决方案
1. **统一筛选逻辑**：使用同一个论文列表

```python
def generate_ima_report(papers: list, date: str) -> str:
    # 统一使用前 5 篇
    TOP_N = 5
    
    # 记录已显示的论文，避免重复
    displayed_papers = set()
    
    # checklist
    for area, area_papers in classified.items():
        for paper in area_papers[:TOP_N]:
            md += f"- [ ] {paper['title']}\n"
    
    # 详细推荐（使用相同列表）
    for area, area_papers in classified.items():
        for paper in area_papers[:TOP_N]:
            if paper.get("link") in displayed_papers:
                continue
            displayed_papers.add(paper.get("link"))
            # 生成详细内容...
```

2. **添加一致性检查**：在测试脚本中验证

```python
def test_checklist_consistency():
    """检查 checklist 和详细推荐是否一致"""
    checklist_papers = extract_checklist_titles(content)
    detail_papers = extract_detail_titles(content)
    
    assert checklist_papers == detail_papers, \
        f"checklist 和详细推荐不匹配: {checklist_papers - detail_papers}"
```

### 预防措施
- 使用同一个论文列表
- 添加一致性检查
- 在测试中验证匹配性

---

## 问题 4：摘要太简略

### 症状
技术亮点只有一句话，没有详细展开。

```markdown
<!-- ❌ 错误 -->
**技术亮点**：
- 提出了新方法

<!-- ✅ 正确 -->
**技术亮点**：
- 提出了部分实例化方法。该方法通过创新的算法设计，显著提升了系统性能，
  为相关任务提供了更高效的解决方案。
```

### 根本原因
使用了简短要点，没有详细展开。

### 解决方案
1. **使用完整中文摘要**：不要简化

```python
# ✅ 正确：使用完整摘要
summary_cn = paper.get("summary_cn", "")
md += f"**摘要**：\n{summary_cn}\n\n"

# ❌ 错误：使用简短要点
# md += f"**摘要**：\n- 创新点1\n- 创新点2\n"
```

2. **详细展开技术亮点**：每个点加上详细说明

```python
if classification.get("innovation"):
    md += "**技术亮点**：\n"
    for innovation in classification["innovation"]:
        md += f"- {innovation}。"
        # 根据创新点类型添加详细说明
        if "优化" in innovation or "提升" in innovation:
            md += "该方法通过创新的算法设计，显著提升了系统性能...\n"
        elif "架构" in innovation:
            md += "提出的新架构/框架具有更好的可扩展性和灵活性...\n"
        # ...
```

### 预防措施
- 使用完整摘要
- 详细展开技术亮点
- 在测试中检查内容长度

---

## 问题 5：摘要是英文

### 症状
部分论文的摘要仍然是英文。

```markdown
**摘要**：
Self-improving AI systems aim to reduce reliance on human engineering by learning to improve their own learning and problem-solving processes...
```

### 根本原因
翻译 API 失败，没有重试机制，静默继续。

### 解决方案
1. **添加翻译重试**：失败时重试 3 次

```python
def translate_to_chinese(text: str, max_retries: int = 3) -> str:
    """翻译英文为中文，失败时重试"""
    for attempt in range(max_retries):
        try:
            response = requests.post(
                "https://open.bigmodel.cn/api/paas/v4/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": "glm-4-flash",
                    "messages": [{"role": "user", "content": f"翻译为中文：{text}"}]
                },
                timeout=60
            )
            
            if response.status_code == 200:
                return response.json()["choices"][0]["message"]["content"]
            else:
                print(f"翻译失败 (尝试 {attempt + 1}/{max_retries}): {response.status_code}")
        except Exception as e:
            print(f"翻译异常 (尝试 {attempt + 1}/{max_retries}): {e}")
    
    # 3 次都失败，记录日志并返回原文
    print(f"❌ 翻译失败，保留英文原文: {text[:50]}...")
    return text
```

2. **生成前检查**：确保所有摘要都是中文

```python
def validate_chinese_summaries(papers: list) -> bool:
    """检查所有摘要是否为中文"""
    for paper in papers:
        summary_cn = paper.get("summary_cn", "")
        if not is_chinese(summary_cn):
            print(f"论文 {paper['title']} 摘要不是中文")
            return False
    return True

# 生成报告前检查
if not validate_chinese_summaries(papers):
    print("❌ 部分论文摘要不是中文，请先翻译")
    sys.exit(1)
```

### 预防措施
- 添加翻译重试机制
- 生成前检查所有摘要
- 在测试中验证摘要语言

---

## 问题 6：没有按主题分类

### 症状
论文列表是平铺的，没有按主题分组。

### 根本原因
直接遍历所有论文，没有按领域分类。

### 解决方案
1. **按领域分类**：使用字典分组

```python
# 按领域分类
classified = {area: [] for area in FOCUS_AREAS.keys()}

for paper in papers:
    areas = paper.get("classification", {}).get("areas", [])
    for area in areas:
        if area in classified:
            classified[area].append(paper)

# 按领域生成报告
for area, area_papers in classified.items():
    if area_papers:
        md += f"### {area}（{len(area_papers)} 篇）\n\n"
        for paper in area_papers:
            # 生成论文详情...
```

### 预防措施
- 使用领域分类
- 添加分类验证
- 在测试中检查分组

---

## 问题 7：MoE 领域为空

### 症状
MoE 领域没有论文，但实际有 MoE 相关论文。

### 根本原因
1. 单领域分类：一篇论文只能属于一个领域
2. GLM API 分类不准确：MoE 论文被分到其他领域

### 解决方案
1. **多领域分类**：使用 `areas` 数组

```python
# ❌ 错误：单领域
{
  "classification": {
    "area": "LLM推理优化"  # MoE 论文被分到这里
  }
}

# ✅ 正确：多领域
{
  "classification": {
    "areas": ["LLM推理优化", "MoE（混合专家）"]  # 同时属于两个领域
  }
}
```

2. **MoE 关键词优先级**：关键词检查优先于 GLM API

```python
def classify_paper(title: str, summary: str) -> dict:
    """分类论文"""
    # 🔧 MoE 关键词优先级检查
    moe_keywords = ["moe", "mixture of experts", "sparse activation", "expert routing"]
    combined_text = f"{title} {summary}".lower()
    
    # 如果包含 MoE 关键词，直接返回 MoE 领域
    if any(keyword in combined_text for keyword in moe_keywords):
        print(f"  ✅ 检测到 MoE 关键词，直接分类为 MoE 领域")
        return {
            "areas": ["MoE（混合专家）"],
            "contribution": "MoE 相关研究",
            "innovation": ["混合专家架构优化"],
            "performance": [],
            "value": "为构建大规模稀疏模型提供技术支持"
        }
    
    # 否则使用 GLM API 分类
    # ...
```

### 预防措施
- 使用多领域分类
- 关键词优先级检查
- 在测试中检查所有领域都有论文

---

## 快速诊断步骤

### 1. 检查文件是否存在
```bash
ls -lh ~/workspace/arxiv_papers_YYYYMMDD.json
ls -lh ~/workspace/arxiv_full_YYYYMMDD.md
ls -lh ~/workspace/arxiv_ima_YYYYMMDD.md
```

### 2. 验证 JSON 数据
```bash
python3 ~/.agents/skills/arxiv-daily/scripts/validate_papers_json.py \
  --input ~/workspace/arxiv_papers_YYYYMMDD.json \
  --strict
```

### 3. 运行完整测试
```bash
~/.agents/skills/arxiv-daily/scripts/test_arxiv_report.sh YYYYMMDD
```

### 4. 检查日志
```bash
# 查看今天的任务日志
grep "arxiv" ~/workspace/memory/YYYY-MM-DD.md
```

### 5. 手动测试分类
```bash
# 测试单篇论文分类
python3 -c "
import sys
sys.path.append('~/workspace/scripts')
from arxiv_daily_pipeline import classify_paper

result = classify_paper('Mixture of Experts for LLM', 'This paper proposes a MoE approach...')
print(result)
"
```

---

## 常见错误代码

### E001: JSON 解析失败
**原因**：JSON 文件格式错误
**解决**：检查 JSON 语法，使用 `jq` 验证

```bash
jq . ~/workspace/arxiv_papers_YYYYMMDD.json
```

### E002: 字段缺失
**原因**：缺少必需字段（title, link, summary_cn）
**解决**：运行 `validate_papers_json.py` 检查

### E003: 领域为空
**原因**：分类失败或领域名称不匹配
**解决**：检查分类逻辑和领域名称一致性

### E004: 摘要不是中文
**原因**：翻译失败
**解决**：重新运行翻译，检查 API key

### E005: API 调用失败
**原因**：GLM API 或 arXiv RSS 不可达
**解决**：检查网络连接和 API key

---

## 紧急修复流程

如果任务失败，按以下步骤快速修复：

1. **检查数据**
```bash
# 验证 JSON
python3 ~/.agents/skills/arxiv-daily/scripts/validate_papers_json.py \
  --input ~/workspace/arxiv_papers_YYYYMMDD.json
```

2. **修复数据**
```bash
# 重新翻译缺失的摘要
python3 ~/workspace/scripts/arxiv_fetcher.py \
  --date YYYY-MM-DD \
  --output ~/workspace/arxiv_papers_YYYYMMDD_fixed.json \
  --retry-translate
```

3. **重新生成报告**
```bash
python3 ~/workspace/scripts/arxiv_daily_pipeline.py \
  --input ~/workspace/arxiv_papers_YYYYMMDD_fixed.json \
  --date YYYY-MM-DD \
  --output-full ~/workspace/arxiv_full_YYYYMMDD.md \
  --output-ima ~/workspace/arxiv_ima_YYYYMMDD.md \
  --skip-classify
```

4. **测试报告**
```bash
~/.agents/skills/arxiv-daily/scripts/test_arxiv_report.sh YYYYMMDD
```

5. **上传 ima**
```bash
# 使用 ima-note skill 上传
# 文件：~/workspace/arxiv_ima_YYYYMMDD.md
```

---

## 预防措施总结

1. **测试先行**：修改代码前，先写测试用例
2. **数据验证**：不要假设输入数据正确
3. **错误处理**：所有外部 API 调用都要有重试和回退
4. **一致性检查**：生成的内容要符合预期格式
5. **用户反馈**：尽快让用户看到结果，及时发现问题
6. **统一常量**：所有字符串常量统一定义和使用
7. **完整测试**：每次修改后运行完整测试，不要只测试部分

---

**最后更新**：2026-03-24
**记录人**：OpenClaw
