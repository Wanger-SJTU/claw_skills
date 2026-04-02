#!/bin/bash
# arXiv cs.AI 每日论文总结（标准版）
# 执行时间：每天 11:30
# 确保格式一致性

set -e

WORKSPACE="/home/wanger/.openclaw/workspace"
SCRIPTS="$HOME/.agents/skills/arxiv-daily/scripts"
DATE=$(date +%Y-%m-%d)
DATE_COMPACT=$(date +%Y%m%d)
YESTERDAY=$(date -d "yesterday" +%Y-%m-%d)

# 输出文件
JSON_FILE="$WORKSPACE/arxiv_papers_$DATE_COMPACT.json"
FULL_REPORT="$WORKSPACE/arxiv_summary_$DATE_COMPACT.md"
IMA_REPORT="$WORKSPACE/arxiv_summary_${DATE_COMPACT}_ima.md"

# 加载环境变量（从 ~/.zshrc 提取）
# 使用更可靠的方式提取引号内的值
export ZHIPUAI_API_KEY=$(grep '^export ZHIPUAI_API_KEY=' ~/.zshrc | sed 's/.*="\([^"]*\)".*/\1/')
export IMA_OPENAPI_CLIENTID=$(grep '^export IMA_OPENAPI_CLIENTID=' ~/.zshrc | sed 's/.*="\([^"]*\)".*/\1/')
export IMA_OPENAPI_APIKEY=$(grep '^export IMA_OPENAPI_APIKEY=' ~/.zshrc | sed 's/.*="\([^"]*\)".*/\1/')

echo "[$(date)] 开始 arXiv 论文日报生成流程"

# 发送开始通知
openclaw message send --target "user:ou_90a1b667df3d9b196a2c890c6c448f5e" --message "📊 arXiv 论文日报任务开始执行（$DATE，抓取 $YESTERDAY 论文）" 2>/dev/null || true
echo "日期：$DATE（抓取 $YESTERDAY 的论文）"
echo "环境检查: ZHIPUAI_API_KEY=${ZHIPUAI_API_KEY:0:5}...(${#ZHIPUAI_API_KEY}chars) IMA_CLIENTID=${IMA_OPENAPI_CLIENTID:0:5}..."

# 步骤1：抓取论文
echo "[$(date)] 步骤1：抓取论文..."
python3 "$SCRIPTS/fetch_papers.py" \
  --date "$YESTERDAY" \
  --category "cs.AI" \
  --output "$JSON_FILE"

if [ ! -f "$JSON_FILE" ]; then
  echo "错误：论文抓取失败"
  exit 1
fi

PAPER_COUNT=$(jq 'length' "$JSON_FILE")
echo "成功抓取 $PAPER_COUNT 篇论文"

# 步骤1.5：翻译后置校验
echo "[$(date)] 步骤1.5：翻译后置校验..."
TRANSLATE_STATS=$(JSON_FILE="$JSON_FILE" python3 << 'PYEOF'
import json, sys, re, os

json_file = os.environ['JSON_FILE']
with open(json_file) as f:
    papers = json.load(f)

untranslated = 0
retranslated = 0
retranslate_fail = 0

def is_english(text):
    if not text:
        return True
    if "Abstract:" in text:
        return True
    alpha_chars = [c for c in text if c.isalpha()]
    if not alpha_chars:
        return False
    return sum(1 for c in alpha_chars if c.isascii()) / len(alpha_chars) > 0.7

for paper in papers:
    if is_english(paper.get('summary_cn', '')):
        untranslated += 1
        try:
            sys.path.insert(0, '/home/wanger/.agents/skills/arxiv-daily/scripts')
            from fetch_papers import translate_to_chinese
            new_cn = translate_to_chinese(paper['summary'])
            if not is_english(new_cn):
                paper['summary_cn'] = new_cn
                retranslated += 1
            else:
                retranslate_fail += 1
        except Exception as e:
            retranslate_fail += 1
            print(f"重新翻译失败: {e}")

with open(json_file, 'w', encoding='utf-8') as f:
    json.dump(papers, f, ensure_ascii=False, indent=2)

total = len(papers)
success = total - untranslated + retranslated
print(f"总计={total} 未翻译={untranslated} 补翻成功={retranslated} 补翻失败={retranslate_fail} 成功率={success}/{total}")
PYEOF
)
echo "翻译校验结果: $TRANSLATE_STATS"

# 步骤2：分类论文并生成报告
echo "[$(date)] 步骤2：分类论文并生成报告..."
python3 "$SCRIPTS/classify_papers.py" \
  --input "$JSON_FILE" \
  --date "$DATE" \
  --output-full "$FULL_REPORT" \
  --output-ima "$IMA_REPORT"

if [ ! -f "$FULL_REPORT" ] || [ ! -f "$IMA_REPORT" ]; then
  echo "错误：报告生成失败"
  exit 1
fi

echo "报告生成完成"
echo "完整版：$FULL_REPORT（$(wc -c < "$FULL_REPORT") bytes）"
echo "ima 版：$IMA_REPORT（$(wc -c < "$IMA_REPORT") bytes）"

# 步骤2.5：最终报告校验（检查是否包含英文摘要）
echo "[$(date)] 步骤2.5：最终报告校验..."
ENGLISH_ABSTRACT_COUNT=$(grep -cE '(v1\s+new|Abstract:)' "$IMA_REPORT" 2>/dev/null || echo 0)
if [ "$ENGLISH_ABSTRACT_COUNT" -gt 0 ]; then
  echo "⚠️ 警告：ima 报告中发现 $ENGLISH_ABSTRACT_COUNT 处疑似英文摘要"
else
  echo "✅ 报告校验通过，未发现英文摘要"
fi

# 步骤3：上传到 ima
echo "[$(date)] 步骤3：上传到 ima..."

# 检查环境变量
if [ -z "$IMA_OPENAPI_CLIENTID" ] || [ -z "$IMA_OPENAPI_APIKEY" ]; then
  echo "警告：缺少 IMA 凭证，跳过上传"
  IMA_DOC_ID=""
else
  # 使用 ima-note 技能上传
  export IMA_REPORT="$IMA_REPORT"
  IMA_DOC_ID=$(python3 << 'PYEOF'
import os
import requests

client_id = os.environ.get("IMA_OPENAPI_CLIENTID")
api_key = os.environ.get("IMA_OPENAPI_APIKEY")

# 读取报告
with open(os.environ["IMA_REPORT"]) as f:
    content = f.read()

# 上传
resp = requests.post(
    "https://ima.qq.com/openapi/note/v1/import_doc",
    headers={
        "ima-openapi-clientid": client_id,
        "ima-openapi-apikey": api_key,
        "Content-Type": "application/json"
    },
    json={"content_format": 1, "content": content}
)

result = resp.json()
# API 返回格式：{"code": 0, "data": {"note_id": "..."}}
if result.get("code") == 0 and "data" in result:
    nid = result["data"].get("note_id") or result["data"].get("doc_id")
    if nid:
        print(nid)
else:
    print(f"错误：{result}")
PYEOF
)
  
  if [ -n "$IMA_DOC_ID" ] && [[ ! "$IMA_DOC_ID" =~ "错误" ]]; then
    echo "ima 上传成功：doc_id=$IMA_DOC_ID"
    echo "$IMA_DOC_ID" > "$WORKSPACE/arxiv_ima_doc_$DATE_COMPACT.txt"
  else
    echo "警告：ima 上传失败 - $IMA_DOC_ID"
    IMA_DOC_ID=""
  fi
fi

# 步骤4：发送飞书消息
echo "[$(date)] 步骤4：发送飞书消息..."

# 统计各领域论文数量
STATS=$(python3 << PYEOF
import json
with open("$JSON_FILE") as f:
    papers = json.load(f)

areas = {}
for paper in papers:
    area = paper.get("classification", {}).get("area", "其他")
    areas[area] = areas.get(area, 0) + 1

for area, count in sorted(areas.items()):
    print(f"• {area}: {count}篇")
PYEOF
)

# 步骤4：测试验证（确保符合 skill 标准）
echo "[$(date)] 步骤4：测试验证..."
TEST_SCRIPT="$HOME/.agents/skills/arxiv-daily/scripts/test_arxiv_report.sh"

if [ -f "$TEST_SCRIPT" ]; then
  echo "运行测试脚本..."
  if bash "$TEST_SCRIPT" "$DATE_COMPACT" > /tmp/arxiv_test_$DATE_COMPACT.log 2>&1; then
    echo "✅ 测试通过"
  else
    echo "❌ 测试失败，查看日志："
    cat /tmp/arxiv_test_$DATE_COMPACT.log
    
    # 发送错误消息
    MESSAGE="⚠️ arXiv 论文日报测试失败（$DATE）

📋 测试日志：
\`\`\`
$(tail -50 /tmp/arxiv_test_$DATE_COMPACT.log)
\`\`\`

📁 文件位置：
• JSON 数据：$JSON_FILE
• 完整报告：$FULL_REPORT

请检查数据格式和脚本逻辑。

---
🤖 由 OpenClaw 自动推送"
    
    echo "$MESSAGE" > "$WORKSPACE/arxiv_message_$DATE_COMPACT.txt"
    echo "ARXIV_MESSAGE_FILE=$WORKSPACE/arxiv_message_$DATE_COMPACT.txt"
    exit 1
  fi
else
  echo "⚠️ 测试脚本不存在，跳过测试"
fi

# 步骤5：发送成功消息（通过 OpenClaw）
MESSAGE="📊 arXiv 论文日报已完成（$DATE）

📈 统计信息：
• 总论文数：$PAPER_COUNT 篇
• 翻译情况：$TRANSLATE_STATS
$STATS

📁 文件位置：
• 完整报告：$FULL_REPORT
• ima 版本：$IMA_REPORT"

if [ -n "$IMA_DOC_ID" ]; then
  MESSAGE="$MESSAGE

🔗 ima 笔记：https://ima.qq.com/note/$IMA_DOC_ID"
fi

MESSAGE="$MESSAGE

---
🤖 由 OpenClaw 自动推送"

# 保存消息（等待 OpenClaw 发送）
echo "$MESSAGE" > "$WORKSPACE/arxiv_message_$DATE_COMPACT.txt"

echo "[$(date)] 流程完成！"
echo ""
echo "=== 消息预览 ==="
echo "$MESSAGE"
echo "================"

# 输出环境变量供 OpenClaw 读取
echo "ARXIV_FULL_REPORT=$FULL_REPORT"
echo "ARXIV_IMA_REPORT=$IMA_REPORT"
echo "ARXIV_MESSAGE_FILE=$WORKSPACE/arxiv_message_$DATE_COMPACT.txt"
[ -n "$IMA_DOC_ID" ] && echo "ARXIV_IMA_DOC_ID=$IMA_DOC_ID"

# === 步骤5：结果验证 ===
echo ""
echo "[$(date)] 步骤5：验证关键结果..."

ERRORS=0

# 检查1：完整报告文件存在且非空
if [ -f "$FULL_REPORT" ] && [ $(wc -c < "$FULL_REPORT") -gt 1000 ]; then
  echo "✅ 完整报告: $(wc -c < "$FULL_REPORT") bytes"
else
  echo "❌ 完整报告缺失或过小: $FULL_REPORT"
  ERRORS=$((ERRORS+1))
fi

# 检查2：论文数量与报告一致
REPORT_PAPERS=$(grep -c "^### " "$FULL_REPORT" 2>/dev/null || echo 0)
if [ "$REPORT_PAPERS" -ge "$((PAPER_COUNT * 90 / 100))" ] 2>/dev/null; then
  echo "✅ 论文覆盖: $REPORT_PAPERS/$PAPER_COUNT 篇"
else
  echo "⚠️ 论文覆盖不足: $REPORT_PAPERS/$PAPER_COUNT 篇（期望≥90%）"
  ERRORS=$((ERRORS+1))
fi

# 检查3：分类不是全"其他"
OTHER_COUNT=$(grep -c '"areas": \["其他"\]' "$JSON_FILE" 2>/dev/null || echo 0)
if [ "$OTHER_COUNT" -lt "$((PAPER_COUNT * 80 / 100))" ] 2>/dev/null; then
  echo "✅ 分类质量: 仅 $OTHER_COUNT/$PAPER_COUNT 篇为默认分类"
else
  echo "❌ 分类质量差: $OTHER_COUNT/$PAPER_COUNT 篇为默认分类（可能 ZHIPUAI_API_KEY 未加载）"
  ERRORS=$((ERRORS+1))
fi

# 检查4：ima 上传成功
if [ -n "$IMA_DOC_ID" ] && [[ ! "$IMA_DOC_ID" =~ "错误" ]]; then
  echo "✅ ima 归档: doc_id=$IMA_DOC_ID"
else
  echo "❌ ima 归档失败"
  ERRORS=$((ERRORS+1))
fi

# 检查5：消息文件生成
if [ -f "$WORKSPACE/arxiv_message_$DATE_COMPACT.txt" ]; then
  echo "✅ 推送消息: arxiv_message_$DATE_COMPACT.txt"
else
  echo "❌ 推送消息缺失"
  ERRORS=$((ERRORS+1))
fi

if [ $ERRORS -eq 0 ]; then
  echo ""
  echo "🎉 全部检查通过！"
  openclaw message send --target "user:ou_90a1b667df3d9b196a2c890c6c448f5e" --message "✅ arXiv 论文日报完成！共 ${PAPER_COUNT} 篇论文，${ERRORS} 个错误" 2>/dev/null || true
else
  echo ""
  echo "⚠️ 有 $ERRORS 项检查未通过，需要关注！"
  openclaw message send --target "user:ou_90a1b667df3d9b196a2c890c6c448f5e" --message "⚠️ arXiv 论文日报完成，但有 ${ERRORS} 项检查未通过，共 ${PAPER_COUNT} 篇论文" 2>/dev/null || true
fi
