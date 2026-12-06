---
name: tencentcloud-ocr-questionmarkagent
description: 腾讯云试题批改Agent v1.1.0-enhanced 社区合并版。基于官方 1.0.3，合并 2026-11 新参数与答题卡解析修复，并新增中英文作文批改能力。当用户需要批改试卷/试题/答题卡/作文（SubmitQuestionMarkAgentJob / DescribeQuestionMarkAgentJob / SubmitMarkEssayAgentJob / DescribeMarkEssayAgentJob），进行手写答案识别、知识点分析、逐句作文点评时，应使用此技能。异步接口，先提交任务再轮询查询结果。非腾讯云官方发布。
---

# 腾讯云试题批改Agent v1.1.0-enhanced（社区合并版）

> 本包由官方 v1.0.3 + 本地 v1.1.0（2026-11 新文档参数与解析）+ 社区增强版（答题卡回退解析、作文批改、统一入口）合并而成。**非腾讯云官方发布**。
> 版本：`1.1.0-enhanced`；目录名：`tencentcloud-ocr-questionmarkagent`（已去除官方命名空间冒充）。

## 用途

调用腾讯云OCR试题批改Agent接口，面向K12教育场景的试题批改产品，支持整卷/单题端到端处理（试卷切题+题目批改+手写坐标回显），聚焦试题批改（含手写答案）和试题解析（不含手写答案）。精准输出题目、正误判定、答案对比、错误分析及知识点等结构化评估结果。低年级算式批改效果优于线上数学作业批改。

核心能力：
- **异步双接口模式**：Submit 提交任务获取 JobId → Describe 轮询查询结果（DONE/FAIL 时完成）
- **整卷批改**：自动切题后逐题批改，返回每道题目的批改信息
- **单题批改**：跳过切题环节，直接对单题进行批改，支持传入参考答案
- **深度思考**：可选开启深度思考模式，进行更深层次推理分析（速度更慢）
- **知识点输出**：可配置输出题目关联的知识点信息
- **正确答案输出**：可配置输出题目的正确答案
- **手写答案坐标**：可配置输出手写答案在原图中的坐标位置
- **多格式输入**：支持 PNG、JPG、JPEG、BMP、GIF、WEBP、HEIC、TIFF、HEIF 及 PDF 格式
- **多图跨页 / 答案卷辅助**：`--image-base64-list` / `--image-url-list` 支持单题跨页多图或整页对照答案卷
- **作文批改**：`essay_main.py` 对接教育 SuperAgent，支持中英文作文、年级标准、篇章结构、逐句建议与坐标回写
- **统一入口**：`grade.py` 自动判断试卷/作文并路由，支持 `--dry-run` 零成本验证

官方文档：
- 提交任务：https://cloud.tencent.com/document/api/866/128273
- 查询任务：https://cloud.tencent.com/document/api/866/128274

## 使用时机

当用户提出以下需求时触发此技能：
- 需要对试卷图片/PDF进行自动批改
- 需要识别手写答案并判断正误
- 需要对K12试题进行批改分析
- 需要获取试题的知识点信息
- 需要获取试题的正确答案
- 需要对单道题目进行批改（含参考答案）
- 涉及试卷切题、试题解析的任何场景

## 环境要求

- Python 3.6+
- 依赖：`tencentcloud-sdk-python`（通过 `pip install tencentcloud-sdk-python` 安装）
- 环境变量：
  - `TENCENTCLOUD_SECRET_ID`：腾讯云API密钥ID
  - `TENCENTCLOUD_SECRET_KEY`：腾讯云API密钥Key

## 使用方式

本技能包含**两个独立脚本**，分别对接腾讯云的两个不同接口，互不干扰：

| 脚本 | 接口 | 用途 |
|---|---|---|
| `scripts/grade.py` | 自动路由 | **统一入口**：自动判断试卷/作文并调用对应脚本 |
| `scripts/main.py` | SubmitQuestionMarkAgentJob | 试题批改（数学等学科试卷/答题卡） |
| `scripts/essay_main.py` | SubmitMarkEssayAgentJob | 作文批改（中文/英文作文，教育SuperAgent） |

三者共用同一套环境变量密钥与 `ocr.tencentcloudapi.com` 域名。

### 小白用法：统一入口

```bash
# 一句话批改，自动判断类型
python scripts/grade.py <图片路径>

# 只判断不批改（省费用）
python scripts/grade.py <图片路径> --dry-run

# 判断不准时强制指定
python scripts/grade.py <图片路径> --force exam    # 试卷
python scripts/grade.py <图片路径> --force essay   # 作文
```

**判断机制与局限**：`grade.py` 先用通用 OCR 提取文字，按关键词打分。试卷（含"选择题/填空题/答题卡/每小题"等）识别可靠；**纯作文正文因不含"作文/字数"等元信息，常判为"无法确定"**——此时脚本会退出并提示用 `--force` 指定，不会瞎猜。

**对话场景更优**：用户直接上传图片并说明"批改这份数学卷"或"批改这篇作文"，由助手看图判断后调用对应脚本，比 OCR 关键词更准。这是推荐用法。

### 作文批改（essay_main.py）

```bash
# 单篇作文（可多次传 --image 实现多页作文）
python scripts/essay_main.py --image ./essay.jpg --structure 1

# 输出原始JSON
python scripts/essay_main.py --image ./essay.jpg --raw
```

要点：
- `--structure 1` 开启篇章结构与内容分析，实测能返回"篇章结构层面""内容层面"建议；不传则主要是词汇/语句层面建议。
- 返回以 `SentenceSuggests`（逐句建议，含原文/修改/说明/类型）为主。**实测 `AgentResultJson`、`ThoughtContent` 可能为空，总分/分项评分字段未必返回**——若需分数，须人工依据建议裁定或另配评分方案。
- 支持 `ImageBase64List`，可直接传本地图片，无需公网 URL。
- 并发限制 2 次/分钟（比试题批改的 10 次/分钟更严格）；脚本 `--submit-interval` 默认 30 秒自动限速。
- **年级标准** `--grade`：`elementary` / `grade7-grade9` / `grade10-grade12` / `cet4` / `cet6`；另有 `--prompt`（作文题目）、`--requirements`（写作要求）随配置传入。
- **坐标回写** `--annotate`：把 `SentenceSuggests[].Positions[].Position` 的 4 角点坐标画红框+编号到原卷（依赖 Pillow，输出目录 `--out-dir`）。
- **评分探测**：`probe_score()` 依次查顶层字段与 `AgentResultJson` / `ThoughtContent` 内的 `Score`/`Dimensions` 等，探测不到时不臆造分数。
- 计费约 0.30 元/题起，首次开通有免费资源包。

### 试题批改（main.py）

运行 `scripts/main.py` 脚本完成试题批改。该接口为**异步接口**，脚本会自动提交任务并轮询查询结果。

### 请求参数

#### 提交任务 (SubmitQuestionMarkAgentJob) 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| ImageBase64 | str | 否(二选一) | 图片/PDF的Base64值，编码后不超过10M，分辨率建议600*800以上，支持PNG/JPG/JPEG/BMP/PDF格式 |
| ImageUrl | str | 否(二选一) | 图片/PDF的URL地址，下载时间不超过3秒。都提供时只使用ImageUrl。建议存储于腾讯云 |
| PdfPageNumber | int | 否 | PDF页码，仅支持单页识别，不传时按接口默认（第1页）。**多页实测必须逐页提交**，直接整份提交会导致切题严重不全 |
| BoolSingleQuestion | bool | 否 | 是否单题批改（跳过切题），默认false |
| EnableDeepThink | bool | 否 | 是否开启深度思考（更深层推理，速度更慢），默认false |
| QuestionConfigMap | str | 否 | 题目信息输出配置（JSON字符串）。新版key：QuickGradingEnabled(快速模式,默认true)/StepCorrection(步骤级批改)；旧版key：KnowledgePoints/TrueAnswer 仍可用。⚠ ReturnAnswerPosition 已被接口拒绝，脚本会自动剔除 |
| ReferenceAnswer | str | 否 | 单题批改时的参考答案，仅单题时有效，多题时不生效 |
| **ModelType** | str | 否 | 批改模型：yuanbao_correction_model(默认,快速约8s) / youtu_correction_model(深度12-30s,精度更高,支持题目级置信度) |
| **AssistMarkType** | int | 否 | 辅助批改类型：0无 / 1单题文本辅助(配合AnswerAssistMap) / 2整页辅助批改(答案页走ImageBase64List，最多1张) |
| **AnswerAssistMap** | str | 否 | 单题辅助文本JSON，AssistMarkType=1时生效。key：ReferenceAnswer(参考答案) / QuestionAuxStem(辅助题干) |
| **ImageBase64List.N** | array | 否 | 批量图片。AssistMarkType=2时放答案页(最多1张)；否则作多图同时批改(解决单题跨页) |
| **ImageUrlList.N** | array | 否 | 批量图片 URL，语义同 ImageBase64List.N；CLI 参数 `--image-url-list` |
| **EnableImageCrop** | bool | 否 | 开启切边/弯曲矫正/方向矫正等图片前处理，默认false |

> 注：旧参数 BoolSingleQuestion / EnableDeepThink SDK 仍接受，但官方文档已不列出，优先用新参数。

#### 查询任务 (DescribeQuestionMarkAgentJob) 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| JobId | str | 是 | 任务唯一ID，由Submit接口返回，长度不超过32字符 |
| **UserAgent** | **str** | **否** | **请求来源标识(可选)，不传时自动探测平台** |

### 输出格式

识别成功后返回 JSON 格式结果：

**格式化输出模式（默认）**：
```json
{
  "任务ID": "1410885500986064896",
  "任务状态": "DONE",
  "切题数量": "2",
  "旋转角度": 0.0,
  "批改结果": [
    {
      "题号": 1,
      "题干": "1. 小琪在做作业时发现有一道题的一部分被墨水遮住了...",
      "子题": [
        {
          "题号": "1-1",
          "题干": "(1)小琪猜测,墨水遮住的内容是"2a",请你根据小琪的猜测完成计算;",
          "答案列表": [
            {
              "手写答案": "\\frac{2}{a-1}...",
              "是否正确": false,
              "答案分析": "首先将除法转化为乘法，对分子分母因式分解后约分...",
              "正确答案": "...",
              "知识点": ["分式运算", "因式分解"],
              "答案坐标": [113, 648, 558, 648, 558, 698, 113, 698]
            }
          ]
        }
      ]
    }
  ],
  "RequestId": "xxx"
}
```

**原始输出模式（--raw）**：
```json
{
  "JobId": "1410885500986064896",
  "JobStatus": "DONE",
  "ErrorCode": "",
  "ErrorMessage": "",
  "Angle": 0.0,
  "MarkInfos": [
    {
      "MarkItemTitle": "1. 小琪在做作业时...",
      "AnswerInfos": [],
      "MarkInfos": [
        {
          "MarkItemTitle": "(1)小琪猜测...",
          "AnswerInfos": [
            {
              "HandwriteInfo": "\\frac{2}{a-1}...",
              "IsCorrect": false,
              "AnswerAnalysis": "首先将除法转化为乘法...",
              "RightAnswer": "",
              "KnowledgePoints": [],
              "HandwriteInfoPositions": [113, 648, 558, 648, 558, 698, 113, 698]
            }
          ],
          "MarkInfos": []
        }
      ]
    }
  ],
  "RequestId": "xxx"
}
```

### 响应数据结构说明

#### SubmitQuestionMarkAgentJob 响应

| 参数 | 类型 | 说明 |
|------|------|------|
| JobId | str | 任务唯一ID，用于查询结果 |
| QuestionInfo | list of QuestionInfo | 切题题目边框坐标列表（BoolSingleQuestion=true时为空） |
| QuestionCount | str | 切题数量，作为计费题目数总量 |
| RequestId | str | 唯一请求ID |

#### DescribeQuestionMarkAgentJob 响应

| 参数 | 类型 | 说明 |
|------|------|------|
| JobStatus | str | 任务状态：WAIT(等待中)/RUN(执行中)/FAIL(失败)/DONE(成功) |
| ErrorCode | str | 任务执行错误码（非FAIL时为空） |
| ErrorMessage | str | 任务执行错误信息（非FAIL时为空） |
| Angle | float | 图片旋转角度（角度制），水平方向为0，顺时针为正 |
| MarkInfos | list of MarkInfo | 试题批改信息 |
| RequestId | str | 唯一请求ID |

**MarkInfo 结构（嵌套递归）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| MarkItemTitle | str | 题目的题干信息 |
| AnswerInfos | list of AnswerInfo | 批改答案列表（按从左到右、从上到下排列） |
| MarkInfos | list of MarkInfo | 嵌套子题信息（无子题则为空） |

**AnswerInfo 结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| HandwriteInfo | str | 手写答案内容（如选择题的手写选项、填空题的手写内容） |
| IsCorrect | bool | 答案是否正确 |
| AnswerAnalysis | str | 答案分析结果 |
| HandwriteInfoPositions | list of int | 答案区域4角点坐标（长度8数组：左上/右上/右下/左下），需配置ReturnAnswerPosition。可能返回null |
| RightAnswer | str | 正确答案内容，需配置 QuestionConfigMap 的 TrueAnswer 为 true |
| KnowledgePoints | list of str | 知识点内容，需配置 QuestionConfigMap 的 KnowledgePoints 为 true。可能返回null |

**QuestionInfo 结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| Angle | float | 旋转角度 |
| Height | int | 预处理后图片高度 |
| Width | int | 预处理后图片宽度 |
| ResultList | list of ResultList | 文档元素（可能返回null） |
| OrgHeight | int | 输入图片高度 |
| OrgWidth | int | 输入图片宽度 |
| ImageBase64 | str | 预处理后的图片base64编码 |

### 错误码说明

| 错误码 | 含义 |
|--------|------|
| FailedOperation.DownLoadError | 文件下载失败 |
| FailedOperation.ImageDecodeFailed | 图片解码失败 |
| FailedOperation.ImageSizeTooLarge | 图片尺寸过大，请确保编码后不超过10M |
| FailedOperation.OcrFailed | OCR识别失败 |
| FailedOperation.PDFParseFailed | PDF解析失败 |
| FailedOperation.UnKnowError | 未知错误 |
| FailedOperation.UnKnowFileTypeError | 未知的文件类型 |
| FailedOperation.UnOpenError | 服务未开通，请先在腾讯云控制台开通试题批改Agent服务 |
| InvalidParameterValue.InvalidParameterValueLimit | 参数值错误 |
| LimitExceeded.TooLargeFileError | 文件内容太大 |
| ResourceUnavailable.InArrears | 账号已欠费 |
| ResourceUnavailable.ResourcePackageRunOut | 账号资源包耗尽 |
| ResourcesSoldOut.ChargeStatusException | 计费状态异常 |

### 重要业务逻辑

1. **异步双接口模式**：Submit 提交任务 → Describe 轮询，JobStatus 为 DONE/FAIL 时完成
2. **Submit 计费，Describe 不计费**
3. **ImageBase64 和 ImageUrl 必须提供其一**，都提供时只使用 ImageUrl
4. 支持格式：PNG/JPG/JPEG/BMP/GIF/WEBP/HEIC/TIFF/HEIF 及 PDF
5. PdfPageNumber 必须为正整数，仅支持单页识别
6. BoolSingleQuestion=true 时跳过切题，直接单题批改
7. QuestionConfigMap 示例：`{"KnowledgePoints":true,"TrueAnswer":true}`（勿加 ReturnAnswerPosition，实测报错）
8. ReferenceAnswer 仅单题时有效，多题时不生效
9. JobId 长度不超过32字符
10. **默认接口请求并发限制：10题/分钟**
11. 建议图片存储于腾讯云COS以获得更高的下载速度和稳定性
12. MarkInfo 为递归嵌套结构，可能存在多层子题

### ⚠ 答题卡（无题干模板）批改要点 —— 实战验证

批改「学生作答答题卡」（只有填涂/手写、无印刷题干）时，接口行为与普通试卷**不同**，务必注意：

1. **结果位置不同**：答题卡的批改结果在 `QuestionInfo[].ResultList[].Answer[]`，而**不在** `MarkInfos`。已修复 `main.py` 的 `format_response`，MarkInfos 为空时自动回退解析 QuestionInfo，默认输出即可见结果（标记`"结果格式":"答题卡结构(QuestionInfo)"`）。`--raw` 仍可用。
2. **选择题判定无效**：无题干时 API 返回"无对应题干，无法推导正确答案"，**全部判错**。不可直接采信，必须取出学生填涂字母后，对照标准答案（如教师分工模板的红笔标记）自行判定。
3. **填空题判定是循环论证**：API 的"正确答案"照抄学生手写后自判为对，无判别力。填空题须人工核对标准答案。
4. **易混填涂需放大核验**：API 可能把 C 识别成 B（实战发生），判"对"前必须放大逐笔核对填涂/字形。
5. **解答题推导可信度较高**：API 会独立推导（配方法、韦达定理等），可作为初判依据，但仍需核对书写过程是否与结论一致（实战有"结果对、过程错"案例）。

**结论：AI 初判 + 教师核验不可省略。** 本接口在答题卡场景的定位是"识别 + 辅助推导"，不是"自动判分"。

**✅ 新版辅助批改可破解第 2 条痛点（2026-12-04 实测）**：用 `--assist-mark-type 1` + `--assist-map '{"ReferenceAnswer":"A","QuestionAuxStem":"题干..."}'` 对单题填涂区批改，API 不再返回"无题干无法判定"，而是正确返回 `正确答案:A` 并给出学科分析，学生涂 B 判 `IsCorrect:false`。因此选择题/填空题应优先走辅助批改路径传参考答案，而非裸调。`--assist-mark-type 2` + `--assist-image <答案页>` 可整页对照答案批改，待进一步实测。

### 调用示例

```bash
# 通过URL进行整卷批改（输出知识点和正确答案）
python scripts/main.py --image-url "https://example.com/exam_paper.jpg" \
  --question-config '{"KnowledgePoints":true,"TrueAnswer":true}'

# 通过URL进行单题批改（带参考答案）
python scripts/main.py --image-url "https://example.com/single_question.jpg" \
  --single-question --reference-answer "x=2"

# 开启深度思考模式
python scripts/main.py --image-url "https://example.com/exam.jpg" --enable-deep-think

# 通过文件路径进行批改（自动Base64编码）
python scripts/main.py --image-base64 ./exam_paper.png

# 批改PDF试卷（指定页码）
python scripts/main.py --image-base64 ./exam.pdf --pdf-page-number 2

# 输出原始JSON响应
python scripts/main.py --image-url "https://example.com/exam.jpg" --raw

# 指定地域和自定义轮询参数
python scripts/main.py --image-url "https://example.com/exam.jpg" \
  --region ap-beijing --poll-interval 3 --poll-timeout 300```

### 作文批改调用示例（essay_main.py）

```bash
# 中文/英文作文批改，开启篇章结构分析
python scripts/essay_main.py --image ./chinese_essay.jpg --structure 1

# 多页作文
python scripts/essay_main.py --image ./p1.jpg --image ./p2.jpg --structure 1

# 原始JSON（调试字段结构用）
python scripts/essay_main.py --image ./essay.jpg --raw
```


---

## 合并版实测记录（2026-12-06）

### 试题批改（来自本地 v1.1.0 真实批改）
1. `AssistMarkType=2` 答案卷辅助模式下，**主图不支持 PDF**，必须先转 PNG/JPG，否则报 `InvalidParameterValue.InvalidParameterValueLimit`。
2. 该模式下 `MarkInfos` 为空，批改结果在 `QuestionInfo.ResultList[].Answer[].AnswerElement`；本包 `format_response()` 会回退解析并标注 `批改结果来源`。
3. `Confidence`（题目级置信度）实测在 yuanbao 快速模式也返回 100；`ModelType=youtu_correction_model` 才更能体现题目级置信度的意义。
4. **多页 PDF 不要合成超长图**：实测合并长图仅切出 9–12 题（漏题严重），按页分别提交后恢复到每页 10 + 7/8 题。
5. 云端题号可能被题干噪声干扰（实测第 13 题识别成 "19"），落图标注前需校验题号。

### 答题卡场景（来自社区增强版实战）
1. 无题干答题卡的选择题，API 返回"无对应题干，无法推导正确答案"并**全部判错**；填空题的"正确答案"照抄学生手写后自判为对（循环论证）。必须自行对照标准答案。
2. 易混填涂需放大核验（实战把 C 识别成 B）；解答题推导可信度较高，但仍有"结果对、过程错"案例。
3. 破解路径：`--assist-mark-type 1 --assist-map '{"ReferenceAnswer":"A","QuestionAuxStem":"题干..."}'`，实测选择题判定恢复正常。

### 作文批改接口核对
- 本机 SDK `tencentcloud-sdk-python 3.1.221` 已含 `SubmitMarkEssayAgentJob`/`DescribeMarkEssayAgentJob`；密钥连通性实测通过（返回参数校验错误而非"服务未开通"）。
- 官方 API 文档输出参数只列 `SentenceSuggests`/`AgentResultJson`/`QuestionInfo`/`ThoughtContent`，未显式列分数字段；产品页与社区文档则称有"总分 + 四维度评分 + 年级标准"。脚本以 `probe_score()` 尽力探测，**探测不到不臆造分数**，需真实作文实测确认。
- 腾讯云另有 ECC 英文作文批改（`EHOCR`/`CorrectMultiImage`），不在本机 SDK 3.1.221 的 OCR 模型中，属另一产品。

### 升级保护
本包为社区合并版，官方 SkillHub 升级可能覆盖 `scripts/` 与 `SKILL.md`。升级前请备份本目录。
