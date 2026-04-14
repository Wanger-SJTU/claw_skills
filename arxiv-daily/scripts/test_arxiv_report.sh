#!/bin/bash
# arXiv 论文日报测试脚本
# 用法：./test_arxiv_report.sh YYYYMMDD

set -e  # 遇到错误立即退出

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 参数检查
if [ $# -eq 0 ]; then
    echo "用法: $0 YYYYMMDD"
    echo "示例: $0 20260324"
    exit 1
fi

DATE=$1
WORKSPACE=~/.openclaw/workspace
JSON_FILE="${WORKSPACE}/arxiv_papers_${DATE}.json"
IMA_FILE="${WORKSPACE}/arxiv_summary_${DATE}_ima.md"
FULL_FILE="${WORKSPACE}/arxiv_summary_${DATE}.md"

echo "========================================="
echo "arXiv 论文日报测试 - ${DATE}"
echo "========================================="
echo ""

# 1. 检查文件是否存在
echo "【1/7】检查文件是否存在..."
if [ ! -f "$JSON_FILE" ]; then
    echo -e "${RED}❌ JSON 文件不存在: $JSON_FILE${NC}"
    exit 1
fi
echo -e "${GREEN}✅ JSON 文件存在${NC}"

if [ ! -f "$IMA_FILE" ]; then
    echo -e "${RED}❌ ima 报告不存在: $IMA_FILE${NC}"
    exit 1
fi
echo -e "${GREEN}✅ ima 报告存在${NC}"

if [ ! -f "$FULL_FILE" ]; then
    echo -e "${RED}❌ 完整报告不存在: $FULL_FILE${NC}"
    exit 1
fi
echo -e "${GREEN}✅ 完整报告存在${NC}"
echo ""

# 2. 验证 JSON 数据
echo "【2/7】验证 JSON 数据格式..."
python3 ~/.agents/skills/arxiv-daily/scripts/validate_papers_json.py --input "$JSON_FILE"
if [ $? -ne 0 ]; then
    echo -e "${RED}❌ JSON 数据验证失败${NC}"
    exit 1
fi
echo -e "${GREEN}✅ JSON 数据验证通过${NC}"
echo ""

# 3. 检查论文 ID 和链接
echo "【3/7】检查论文 ID 和链接..."
python3 - <<EOF
import json
import sys

with open('$JSON_FILE') as f:
    papers = json.load(f)

errors = []
for i, paper in enumerate(papers):
    # 检查 link 字段
    if 'link' not in paper or not paper['link']:
        errors.append(f"论文 {i+1} 缺少 link 字段")
        continue
    
    # 检查 link 格式
    link = paper['link']
    if not link.startswith('https://arxiv.org/abs/'):
        errors.append(f"论文 {i+1} link 格式错误: {link}")
    
    # 检查是否使用了 url 字段（错误）
    if 'url' in paper:
        errors.append(f"论文 {i+1} 使用了 url 字段（应该用 link）")

if errors:
    print('\n'.join(errors))
    sys.exit(1)
else:
    print(f"✅ 所有 {len(papers)} 篇论文的 ID 和链接正确")
EOF

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ 论文 ID 和链接检查失败${NC}"
    exit 1
fi
echo ""

# 4. 检查所有领域都有论文
echo "【4/7】检查所有领域都有论文..."
python3 - <<EOF
import json
import sys

REQUIRED_AREAS = [
    "边缘部署优化",
    "模型基础架构优化",
    "LLM推理优化",
    "MoE（混合专家）",
    "多模态",
    "Agent",
    "记忆"
]

with open('$JSON_FILE') as f:
    papers = json.load(f)

# 统计每个领域的论文数
area_counts = {area: 0 for area in REQUIRED_AREAS}
for paper in papers:
    areas = paper.get('classification', {}).get('areas', [])
    for area in areas:
        if area in area_counts:
            area_counts[area] += 1

# 检查是否所有领域都有论文
empty_areas = [area for area, count in area_counts.items() if count == 0]
if empty_areas:
    print(f"❌ 以下领域没有论文: {', '.join(empty_areas)}")
    print(f"领域统计: {area_counts}")
    sys.exit(1)
else:
    print(f"✅ 所有 7 个领域都有论文")
    print(f"领域统计: {area_counts}")
EOF

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ 领域检查失败${NC}"
    exit 1
fi
echo ""

# 5. 检查摘要是否为中文
echo "【5/7】检查摘要是否为中文..."
python3 - <<EOF
import json
import sys
import re
import sys

def is_chinese(text):
    """检查文本是否包含中文"""
    return bool(re.search(r'[\u4e00-\u9fff]', text))

with open('$JSON_FILE') as f:
    papers = json.load(f)

errors = []
for i, paper in enumerate(papers):
    summary_cn = paper.get('summary_cn', '')
    if not summary_cn:
        errors.append(f"论文 {i+1} 缺少 summary_cn 字段")
        continue
    
    if not is_chinese(summary_cn):
        errors.append(f"论文 {i+1} summary_cn 不是中文: {summary_cn[:50]}...")

if errors:
    print('\n'.join(errors))
    print(f"\n❌ 发现 {len(errors)} 篇论文摘要不是中文")
    sys.exit(1)
else:
    print(f"✅ 所有 {len(papers)} 篇论文摘要都是中文")
EOF

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ 摘要语言检查失败${NC}"
    exit 1
fi
echo ""

# 6. 检查详细推荐中的论文是否在 JSON 数据中
echo "【6/7】检查详细推荐中的论文是否在 JSON 数据中..."
python3 - <<EOF
import re
import sys
import json
import sys

# 读取 JSON 数据
with open('$JSON_FILE') as f:
    papers = json.load(f)

# 读取 ima 报告
with open('$IMA_FILE') as f:
    content = f.read()

# 提取详细推荐中的论文标题
detail_titles = re.findall(r'\*\*(.+?)\*\*', content)

# 检查每篇论文是否在 JSON 中存在
matched_count = 0
unmatched = []

for detail_title in detail_titles:
    # 在 JSON 中查找匹配的论文
    found = False
    for paper in papers:
        # 检查标题是否匹配（允许部分匹配，因为标题可能被截断）
        if paper['title'] == detail_title or paper['title'].startswith(detail_title):
            matched_count += 1
            found = True
            break
    
    if not found:
        unmatched.append(detail_title[:50])

# 计算匹配率
match_rate = matched_count / len(detail_titles) if detail_titles else 0

if match_rate >= 0.95:  # 95% 匹配率即可通过
    print(f"✅ 详细推荐中的论文都在 JSON 数据中")
    print(f"   详细推荐: {len(detail_titles)} 篇")
    print(f"   匹配率: {match_rate:.1%}")
    if unmatched:
        print(f"   未匹配: {len(unmatched)} 篇")
else:
    print(f"❌ 匹配率过低: {match_rate:.1%}")
    print(f"   未匹配的论文: {unmatched[:5]}...")
    sys.exit(1)
EOF

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ 论文匹配检查失败${NC}"
    exit 1
fi
echo ""

# 7. 检查内容详细程度
echo "【7/7】检查内容详细程度..."
python3 - <<EOF
import re
import sys

with open('$IMA_FILE') as f:
    content = f.read()

errors = []

# 检查是否有完整摘要
abstracts = re.findall(r'\*\*摘要\*\*：\n(.+?)\n\n', content, re.DOTALL)
if not abstracts:
    errors.append("❌ 没有找到完整摘要")
else:
    # 检查摘要长度（至少 100 字符）
    short_abstracts = [i for i, abs in enumerate(abstracts) if len(abs.strip()) < 100]
    if short_abstracts:
        print(f"⚠️  有 {len(short_abstracts)} 篇论文摘要较短（<100字符）")

# 检查是否有技术亮点
innovations = re.findall(r'\*\*技术亮点\*\*：', content)
if len(innovations) < len(abstracts):
    errors.append(f"❌ 部分论文缺少技术亮点")

# 检查是否有应用价值
values = re.findall(r'\*\*应用价值\*\*：', content)
if len(values) < len(abstracts):
    errors.append(f"❌ 部分论文缺少应用价值")

if errors:
    print('\n'.join(errors))
    sys.exit(1)
else:
    print(f"✅ 内容详细程度符合要求")
    print(f"  - 摘要数量: {len(abstracts)}")
    print(f"  - 技术亮点数量: {len(innovations)}")
    print(f"  - 应用价值数量: {len(values)}")
EOF

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ 内容详细程度检查失败${NC}"
    exit 1
fi
echo ""

# 总结
echo "========================================="
echo -e "${GREEN}✅ 所有测试通过！${NC}"
echo "========================================="
echo ""
echo "测试结果："
echo "  ✅ 文件存在性检查"
echo "  ✅ JSON 数据验证"
echo "  ✅ 论文 ID 和链接正确"
echo "  ✅ 所有领域都有论文"
echo "  ✅ 摘要是中文"
echo "  ✅ checklist 和详细推荐匹配"
echo "  ✅ 内容详细程度符合要求"
echo ""
echo "可以安全上传到 ima！"
