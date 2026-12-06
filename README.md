# 腾讯云试题批改 / 作文批改 Agent 技能包（社区合并版）

> **非腾讯云官方发布。** 本包以腾讯云官方 SkillHub 技能 `@tencent-adm/tencentcloud-ocr-questionmarkagent` v1.0.3 为基础，合并 2026-11 官方新参数、答题卡解析修复与作文批改能力。使用前请自行评估合规与授权。

版本：`1.1.0-enhanced`

## 这是什么

一个 WorkBuddy Skill，封装腾讯云 OCR 教育智能批改的三个能力：

| 脚本 | 接口 | 用途 |
|---|---|---|
| `scripts/grade.py` | 自动路由 | 统一入口：判断试卷/作文并调用对应脚本，支持 `--dry-run` |
| `scripts/main.py` | `SubmitQuestionMarkAgentJob` / `DescribeQuestionMarkAgentJob` | 试题批改（整卷/单题/多图跨页/答案卷辅助/答题卡） |
| `scripts/essay_main.py` | `SubmitMarkEssayAgentJob` / `DescribeMarkEssayAgentJob` | 作文批改（中英文，教育 SuperAgent） |

## 主要能力

- **异步双接口**：提交拿 `JobId`，轮询到 `DONE`/`FAIL`
- **多图跨页 / 答案卷辅助**：`--image-base64-list`、`--image-url-list`
- **深度模型与步骤级批改**：`--model-type youtu_correction_model`、`--question-config '{"StepCorrection":true}'`
- **题目级置信度**：`Confidence` 解析
- **矫正图 URL**：`ReturnImageUrl` 解析
- **答题卡回退解析**：`MarkInfos` 为空时从 `QuestionInfo.ResultList[].Answer[].AnswerElement` 提取
- **作文批改**：年级标准 `--grade`、题目 `--prompt`、要求 `--requirements`、提交限频 `--submit-interval`、坐标回写 `--annotate`

## 安装

把本目录复制到 WorkBuddy 技能目录，并重命名为 `tencentcloud-ocr-questionmarkagent`：

```bash
# Windows
xcopy /E /I tencentcloud-ocr-questionmarkagent "%USERPROFILE%\.workbuddy\skills\tencentcloud-ocr-questionmarkagent"

# macOS / Linux
cp -r tencentcloud-ocr-questionmarkagent ~/.workbuddy/skills/
```

依赖：

```bash
pip install tencentcloud-sdk-python
pip install pillow   # 仅在作文批改使用 --annotate 时需要
```

## 配置密钥

**不要把密钥提交到仓库**。二选一：

1. 在技能目录创建 `.env`（已被 `.gitignore` 忽略）：
   ```
   TENCENTCLOUD_SECRET_ID=你的ID
   TENCENTCLOUD_SECRET_KEY=你的Key
   ```
2. 配置用户级环境变量 `TENCENTCLOUD_SECRET_ID` / `TENCENTCLOUD_SECRET_KEY`

密钥获取：腾讯云控制台 → 访问管理 → API 密钥管理。

## 开通服务

腾讯云控制台开通「文字识别 OCR → 试题批改 Agent」；作文批改另需「教育 SuperAgent」。

## 快速开始

```bash
# 统一入口：自动判断并批改
python scripts/grade.py 试卷或作文.png

# 只判断不批改（零成本）
python scripts/grade.py 试卷或作文.png --dry-run

# 试题：多页逐页提交
python scripts/main.py --image-base64-list p1.png p2.png --assist-mark-type 0

# 试题：答案卷辅助（主图与答案卷都必须用图片，不支持 PDF 主图）
python scripts/main.py --image-base64 student.png \
  --assist-mark-type 2 --image-base64-list answer.png

# 作文：九年级标准 + 坐标回写
python scripts/essay_main.py --image essay.jpg --structure 1 --grade grade9 --annotate
```

完整参数见 [SKILL.md](SKILL.md)，安装与限制见 [安装说明.md](安装说明.md)。

## 重要限制

1. **无题干答题卡**的选择题/填空题判定不可直接采信：选择题可能全部判错，填空题的"正确答案"可能照抄学生答案。应使用 `--assist-mark-type 1` 传参考答案，或人工核对。
2. **多页 PDF 不要整份提交**：实测切题严重不全，应逐页提交后合并。
3. **`AssistMarkType=2` 主图不支持 PDF**：必须先转 PNG/JPG。
4. **作文评分字段不保证**：`SentenceSuggests` 稳定返回；总分/四维度评分是否返回需实测，脚本不臆造分数。
5. **限频**：试题批改提交 10 次/分钟；作文批改提交与查询均 2 次/分钟。
6. **计费**：试题批改 Submit 计费、Describe 免费；作文批改按页计费。`grade.py --dry-run` 零成本。

## 合规提醒

- 学生答卷/作文含个人信息，提交云端 API 前建议脱敏。
- 仅用于平时作业与限时训练，不用于高利害考试成绩评定；AI 只做初判，教师终裁。
- 本包基于腾讯云官方技能改造，**再分发前请确认腾讯云的服务条款与授权要求**。

## 目录结构

```
.
├── SKILL.md
├── 安装说明.md
├── _meta.json
├── _skillhub_meta.json
├── _icon.png
├── .gitignore
└── scripts/
    ├── grade.py
    ├── main.py
    ├── essay_main.py
    ├── env_loader.py
    └── channel_detect.py
```
