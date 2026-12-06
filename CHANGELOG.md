# 变更记录

## v1.1.0-enhanced（社区合并版）

本版本把官方 v1.1.0 的试题批改能力与社区增强版的答题卡解析、作文批改能力合并为一份可独立运行的技能包。

### 新增能力

- **作文批改全链路**：`SubmitMarkEssayAgentJob` / `DescribeMarkEssayAgentJob`（教育 SuperAgent）
  - `AgentType`：`0` 作文批改、`1` / `2` 题库拆录
  - `QuestionConfigMap.StructureAndContent`：篇章结构分析开关
  - `Grade`：`elementary` / `grade7-grade9` / `grade10-grade12` / `cet4` / `cet6`
  - `Prompt` / `Requirements`：作文题目与写作要求
  - 返回 `SentenceSuggests`、`MarkEssaySuggestions`、`Positions[].Position`（四角点共 8 个数字）
- **作文建议回画原卷**：`--annotate` 依据 `Positions[].Position` 在原图上画建议框与编号
- **提交限频保护**：默认 30 秒间隔（接口限 2 次/分钟），批量作文不会触发 429
- **统一路由入口** `scripts/grade.py`：用 `--force exam|essay` 强制指定类型，`--dry-run` 只输出判断结果

### 补回的 v1.1.0 入参

社区增强版缺失，本版已补：

- `--image-url-list`：批量 URL 输入（`ImageUrlList.N`）
- `--image-base64-list`：批量本地文件 / Base64 输入（`ImageBase64List.N`）
- `--answer-assist-map`：答案卷辅助模式，键白名单 `ReferenceAnswer` / `QuestionAuxStem`
- 结果字段 `Confidence`（题目级置信度）、`ReturnImageUrl`（矫正图 URL）、`AnswerAnalysis`（题目维度解析）

### 结果解析

- **两版解析器共存**：v1.1.0 主解析器优先命中；未命中时自动回退到答题卡结构解析
- `批改结果来源` 字段写明实际通路，便于排查：
  - `QuestionInfo.ResultList（MarkInfos 为空，答案卷辅助模式）`
  - `QuestionInfo.ResultList.Answer（答题卡结构）`

### 身份与合规

- 移除社区增强版中冒用官方命名空间 `tencent-adm` 的元数据，改为 `@community/...`
- `_meta.json` 版本号 `1.1.0-enhanced`，标注 `localModified`、`communityEnhanced`
- 本包为社区合并版，**非腾讯云官方发布**，不代表官方支持

### 已知限制

- 作文评分字段（`Score` / `Comment` / `Dimensions`）需真实作文实测确认，会消耗接口额度
- PDF 输入需注意单次页数上限，超限会返回参数错误
- 图片 Base64 体积随分辨率线性增长，高清原卷建议先压缩到长边 2000px 以内
