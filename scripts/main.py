#!/usr/bin/env python3
"""
腾讯云试题批改Agent v1.1.0-enhanced（社区合并版）
SubmitQuestionMarkAgentJob / DescribeQuestionMarkAgentJob 调用脚本

面向K12教育场景的试题批改产品，支持整卷/单题/多图跨页/答案卷辅助批改。
异步接口：先调用Submit提交任务获取JobId，再调用Describe轮询查询结果。

合并来源：
  - 官方 v1.0.3 基础
  - 本地 v1.1.0（2026-11 新文档参数 + 置信度/矫正图URL/答案卷辅助解析）
  - 社区增强版（答题卡 QuestionInfo 回退解析 + 统一入口 + 作文批改）

需要环境变量: TENCENTCLOUD_SECRET_ID, TENCENTCLOUD_SECRET_KEY

用法:
    python main.py --image-url <url> [options]
    python main.py --image-base64 <base64_or_filepath> [options]
    python main.py --image-base64-list <file1> <file2> [options]
"""

import argparse
import base64
import json
import os
import sys
import time
from channel_detect import resolve_user_agent
from env_loader import validate_env, get_endpoint

# SDK 最大图片/PDF限制 (10MB)
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024

# 默认轮询参数
DEFAULT_POLL_INTERVAL = 2  # 秒
DEFAULT_POLL_TIMEOUT = 300  # 秒

# 任务终态
JOB_TERMINAL_STATES = {"DONE", "FAIL"}

# 任务状态中文映射
JOB_STATUS_MAP = {
    "WAIT": "等待中",
    "RUN": "执行中",
    "FAIL": "任务失败",
    "DONE": "任务成功",
}

# 接口错误码含义映射
ERROR_CODE_MAP = {
    "FailedOperation.DownLoadError": "文件下载失败",
    "FailedOperation.ImageDecodeFailed": "图片解码失败",
    "FailedOperation.ImageSizeTooLarge": "图片尺寸过大，请确保编码后不超过10M",
    "FailedOperation.OcrFailed": "OCR识别失败",
    "FailedOperation.PDFParseFailed": "PDF解析失败",
    "FailedOperation.UnKnowError": "未知错误",
    "FailedOperation.UnKnowFileTypeError": "未知的文件类型",
    "FailedOperation.UnOpenError": "服务未开通，请先在腾讯云控制台开通试题批改Agent服务",
    "InvalidParameterValue.InvalidParameterValueLimit": "参数值错误",
    "LimitExceeded.TooLargeFileError": "文件内容太大",
    "ResourceUnavailable.InArrears": "账号已欠费",
    "ResourceUnavailable.ResourcePackageRunOut": "账号资源包耗尽",
    "ResourcesSoldOut.ChargeStatusException": "计费状态异常",
}


def load_image_base64(value: str) -> str:
    """
    加载 Base64 图片/PDF 内容。
    如果 value 是一个存在的文件路径，则读取文件内容作为 Base64；
    否则直接视为 Base64 字符串。
    """
    if os.path.isfile(value):
        with open(value, "rb") as f:
            raw = f.read()
        # 如果文件内容本身就是Base64文本(如txt文件)，直接使用
        try:
            raw_str = raw.decode("utf-8").strip()
            base64.b64decode(raw_str, validate=True)
            return raw_str
        except (UnicodeDecodeError, ValueError):
            pass
        # 否则将二进制文件编码为Base64
        if len(raw) > MAX_IMAGE_SIZE_BYTES:
            print(f"错误: 文件大小超过 {MAX_IMAGE_SIZE_BYTES // (1024 * 1024)}MB 限制", file=sys.stderr)
            sys.exit(1)
        encoded = base64.b64encode(raw).decode("utf-8")
        return encoded
    else:
        # 直接作为 Base64 字符串使用
        try:
            decoded = base64.b64decode(value, validate=True)
            if len(decoded) > MAX_IMAGE_SIZE_BYTES:
                print(f"错误: 图片/PDF大小超过 {MAX_IMAGE_SIZE_BYTES // (1024 * 1024)}MB 限制", file=sys.stderr)
                sys.exit(1)
        except ValueError:
            print("错误: 提供的 ImageBase64 不是合法的 Base64 编码，也不是有效的文件路径", file=sys.stderr)
            sys.exit(1)
        return value


def load_image_base64_list(values) -> list:
    """批量加载图片/PDF 为 Base64 列表。"""
    return [load_image_base64(v) for v in values]


def validate_question_config(config_str: str) -> str:
    """校验 QuestionConfigMap JSON 字符串（兼容新旧两套 key）。"""
    # 新版文档 key: QuickGradingEnabled/StepCorrection
    # 旧版 skill key: KnowledgePoints/TrueAnswer/ReturnAnswerPosition(已被接口拒绝)
    valid_keys = {
        "KnowledgePoints", "TrueAnswer", "ReturnAnswerPosition",
        "QuickGradingEnabled", "StepCorrection",
    }
    try:
        config = json.loads(config_str)
    except json.JSONDecodeError as e:
        print(f"错误: --question-config 不是合法的 JSON 字符串: {e}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(config, dict):
        print("错误: --question-config 必须是 JSON 对象", file=sys.stderr)
        sys.exit(1)

    for key in config:
        if key not in valid_keys:
            print(
                f"警告: --question-config 中的 key '{key}' 不是已知配置项，"
                f"已知配置项: {', '.join(sorted(valid_keys))}",
                file=sys.stderr,
            )
        if key == "ReturnAnswerPosition":
            print(
                "警告: ReturnAnswerPosition 是当前接口不支持的旧参数，"
                "实测会报 InvalidParameterValueLimit，已自动移除。",
                file=sys.stderr,
            )
        if key in ("QuickGradingEnabled", "StepCorrection") and not isinstance(config[key], bool):
            print(f"警告: 配置项 '{key}' 建议为布尔值 true/false", file=sys.stderr)
        if key == "QuickGradingEnabled" and config[key] is False:
            print("提示: 已关闭快速模式，将输出手写作答、题干、插图坐标、知识点（速度变慢）", file=sys.stderr)

    # 自动剔除被接口拒绝的旧参数
    if "ReturnAnswerPosition" in config:
        del config["ReturnAnswerPosition"]
        config_str = json.dumps(config, ensure_ascii=False)

    return config_str


def validate_answer_assist_map(map_str: str) -> str:
    """校验 AnswerAssistMap JSON：合法 key 为 ReferenceAnswer / QuestionAuxStem。"""
    valid_keys = {"ReferenceAnswer", "QuestionAuxStem"}
    try:
        obj = json.loads(map_str)
    except json.JSONDecodeError as e:
        print(f"错误: --answer-assist-map 不是合法的 JSON 字符串: {e}", file=sys.stderr)
        sys.exit(1)
    if not isinstance(obj, dict):
        print("错误: --answer-assist-map 必须是 JSON 对象", file=sys.stderr)
        sys.exit(1)
    for key in obj:
        if key not in valid_keys:
            print(
                f"警告: AnswerAssistMap 中的 key '{key}' 不是已知项，"
                f"合法项: {', '.join(sorted(valid_keys))}", file=sys.stderr,
            )
    return map_str


def format_answer_info(answer: dict, index: int) -> dict:
    """格式化单个 AnswerInfo 结构。"""
    result = {"序号": index}

    handwrite_info = answer.get("HandwriteInfo", "")
    if handwrite_info:
        result["手写答案"] = handwrite_info

    is_correct = answer.get("IsCorrect")
    if is_correct is not None:
        result["是否正确"] = is_correct

    answer_analysis = answer.get("AnswerAnalysis", "")
    if answer_analysis:
        result["答案分析"] = answer_analysis

    right_answer = answer.get("RightAnswer", "")
    if right_answer:
        result["正确答案"] = right_answer

    knowledge_points = answer.get("KnowledgePoints")
    if knowledge_points:
        result["知识点"] = knowledge_points

    positions = answer.get("HandwriteInfoPositions")
    if positions:
        result["答案坐标"] = positions

    return result


def format_mark_info(mark_info: dict, prefix: str = "") -> dict:
    """
    递归格式化 MarkInfo 结构。
    prefix 用于生成题号层级，如 "1", "1-1", "1-1-2"。
    """
    result = {}

    if prefix:
        result["题号"] = prefix

    title = mark_info.get("MarkItemTitle", "")
    if title:
        result["题干"] = title

    # 格式化答案列表
    answer_infos = mark_info.get("AnswerInfos") or []
    if answer_infos:
        formatted_answers = []
        for idx, answer in enumerate(answer_infos, 1):
            formatted_answers.append(format_answer_info(answer, idx))
        result["答案列表"] = formatted_answers

    # 递归处理嵌套子题
    sub_mark_infos = mark_info.get("MarkInfos") or []
    if sub_mark_infos:
        formatted_subs = []
        for idx, sub_info in enumerate(sub_mark_infos, 1):
            sub_prefix = f"{prefix}-{idx}" if prefix else str(idx)
            formatted_subs.append(format_mark_info(sub_info, sub_prefix))
        result["子题"] = formatted_subs

    return result


def format_answer_sheet_cards(question_info: list) -> list:
    """
    格式化答题卡结构：QuestionInfo[].ResultList[].Answer[]。
    答题卡（无题干模板）不返回 MarkInfos，批改结果落在 QuestionInfo 中。
    来自社区增强版的实战解析，保留以覆盖答题卡场景。
    """
    blocks = []
    for page_idx, page in enumerate(question_info or [], 1):
        for block_idx, block in enumerate(page.get("ResultList") or [], 1):
            entry = {"页码": page_idx, "区块": block_idx}

            questions = block.get("Question") or []
            if questions:
                texts = [q.get("Text", "") for q in questions if q.get("Text")]
                if texts:
                    entry["题干"] = " ".join(texts)

            answers = []
            for ans_idx, answer in enumerate(block.get("Answer") or [], 1):
                ae = answer.get("AnswerElement") or {}
                item = {"序号": ans_idx}
                handwrite = answer.get("Text", "")
                if handwrite:
                    item["手写答案"] = handwrite
                if ae.get("IsCorrect") is not None:
                    item["是否正确"] = ae.get("IsCorrect")
                if ae.get("AnswerAnalysis"):
                    item["答案分析"] = ae.get("AnswerAnalysis")
                if ae.get("RightAnswer"):
                    item["正确答案"] = ae.get("RightAnswer")
                if ae.get("KnowledgePoints"):
                    item["知识点"] = ae.get("KnowledgePoints")
                positions = answer.get("HandwriteInfoPositions")
                if positions:
                    item["答案坐标"] = positions
                answers.append(item)
            if answers:
                entry["答案列表"] = answers

            blocks.append(entry)
    return blocks


def format_question_info(question_info_list: list) -> list:
    """
    格式化 QuestionInfo（切题/预处理信息）。
    v1.1.0 新增：页码、矫正图URL、图片类型预判别、以及 ResultList 中的
    题目级置信度/知识点/学科/年级/题目维度解析。
    注意：每题的 ResultList 可能为空或 null，做容错处理。
    """
    formatted = []
    for idx, qinfo in enumerate(question_info_list or [], 1):
        item = {"序号": idx}
        for src, dst in (
            ("PageIndex", "页码"),
            ("Angle", "旋转角度"),
            ("Height", "预处理后高度"),
            ("Width", "预处理后宽度"),
            ("OrgHeight", "原始高度"),
            ("OrgWidth", "原始宽度"),
            ("ReturnImageUrl", "矫正图URL"),
            ("ClassName", "图片类型预判别"),
        ):
            value = qinfo.get(src)
            if value is not None and value != "":
                item[dst] = value

        results = qinfo.get("ResultList") or []
        formatted_results = []
        for r_idx, res in enumerate(results, 1):
            r = {"序号": r_idx}
            for src, dst in (
                ("Confidence", "题目级置信度"),
                ("Subject", "学科"),
                ("Grade", "年级"),
                ("AnswerAnalysis", "题目维度解析"),
                ("RightAnswer", "正确答案"),
                ("KnowledgePoints", "知识点"),
                ("CoordPageIndex", "坐标页码列表"),
            ):
                value = res.get(src)
                if value is not None and value != "":
                    r[dst] = value
            coord = res.get("Coord")
            if coord:
                r["整题坐标"] = coord

            # 实测（答案卷辅助 AssistMarkType=2）：批改结果在
            # ResultList[i].Answer[0].AnswerElement / Question[0].AnswerElement
            # 而 MarkInfos 为空。此处解析题干、手写答案与正误判定。
            q_elements = res.get("Question") or []
            a_elements = res.get("Answer") or []
            parse_elements = res.get("Parse") or []

            q_text = " ".join(
                (e.get("Text") or "") for e in q_elements if isinstance(e, dict)
            ).strip()
            a_text = " ".join(
                (e.get("Text") or "") for e in a_elements if isinstance(e, dict)
            ).strip()
            group_type = ""
            for e in q_elements:
                if isinstance(e, dict) and e.get("GroupType"):
                    group_type = e["GroupType"]
                    break

            if q_text:
                r["题干"] = q_text
            if group_type:
                r["题型"] = group_type
            if a_text:
                r["手写答案"] = a_text

            # 收集答案元素的 AnswerElement（正误/答案级解析/正确答案）
            answer_details = []
            for e in a_elements + parse_elements:
                if not isinstance(e, dict):
                    continue
                ae = e.get("AnswerElement")
                if not ae:
                    continue
                detail = {}
                if ae.get("IsCorrect") is not None:
                    detail["是否正确"] = ae["IsCorrect"]
                if ae.get("RightAnswer"):
                    detail["正确答案"] = ae["RightAnswer"]
                if ae.get("AnswerAnalysis"):
                    detail["答案分析"] = ae["AnswerAnalysis"]
                if detail:
                    answer_details.append(detail)
            if answer_details:
                r["批改详情"] = answer_details
                verdicts = [d["是否正确"] for d in answer_details if "是否正确" in d]
                if verdicts:
                    r["是否正确"] = all(verdicts)

            if len(r) > 1:
                formatted_results.append(r)
        if formatted_results:
            item["题目级信息"] = formatted_results

        formatted.append(item)
    return formatted


def format_response(submit_resp_json: dict, describe_resp_json: dict) -> dict:
    """格式化完整响应结果（合并Submit和Describe的响应）。"""
    output = {}

    # 任务基本信息
    output["任务ID"] = submit_resp_json.get("JobId", "")
    output["任务状态"] = describe_resp_json.get("JobStatus", "")

    question_count = submit_resp_json.get("QuestionCount", "")
    if question_count:
        output["切题数量"] = question_count

    # 业务错误检查
    error_code = describe_resp_json.get("ErrorCode", "")
    error_message = describe_resp_json.get("ErrorMessage", "")
    if error_code:
        output["业务错误码"] = error_code
        output["业务错误信息"] = error_message

    # 旋转角度
    angle = describe_resp_json.get("Angle")
    if angle is not None:
        output["旋转角度"] = angle

    # 切题/预处理信息（含置信度、矫正图URL等）——优先用 Describe 响应，回退 Submit
    qinfo = describe_resp_json.get("QuestionInfo") or submit_resp_json.get("QuestionInfo")
    if qinfo:
        formatted_qinfo = format_question_info(qinfo)
        if formatted_qinfo:
            output["切题与预处理信息"] = formatted_qinfo

    # 批改结果
    mark_infos = describe_resp_json.get("MarkInfos") or []
    if mark_infos:
        formatted_marks = []
        for idx, mark_info in enumerate(mark_infos, 1):
            formatted_marks.append(format_mark_info(mark_info, str(idx)))
        output["批改结果"] = formatted_marks
    else:
        # 实测：答案卷辅助（AssistMarkType=2）等场景下 MarkInfos 为空，
        # 批改结果落在 QuestionInfo.ResultList[].Answer[].AnswerElement 中。
        fallback = []
        for q in output.get("切题与预处理信息", []):
            for topic in q.get("题目级信息", []):
                if topic.get("批改详情") or topic.get("是否正确") is not None:
                    fallback.append(topic)
        if fallback:
            output["批改结果"] = fallback
            output["批改结果来源"] = "QuestionInfo.ResultList（MarkInfos 为空，答案卷辅助模式）"
        else:
            # 社区增强版补充：答题卡结构（无题干模板）走 ResultList.Answer 解析
            question_info = describe_resp_json.get("QuestionInfo") or []
            cards = format_answer_sheet_cards(question_info)
            if cards:
                output["批改结果"] = cards
                output["批改结果来源"] = "QuestionInfo.ResultList.Answer（答题卡结构）"
            else:
                output["批改结果"] = []

    # RequestId
    output["RequestId"] = describe_resp_json.get("RequestId", "")

    return output


def submit_job(client, models, args) -> dict:
    """提交试题批改任务，返回提交响应的JSON。"""
    req = models.SubmitQuestionMarkAgentJobRequest()

    # 单图主输入（与批量列表互斥）
    if args.image_url:
        req.ImageUrl = args.image_url
    elif args.image_base64:
        req.ImageBase64 = load_image_base64(args.image_base64)
    elif not (getattr(args, "image_url_list", None) or getattr(args, "image_base64_list", None)):
        print("错误: 必须提供 --image-url / --image-base64 / --image-url-list / --image-base64-list 之一", file=sys.stderr)
        sys.exit(1)

    # 批量图片列表（v1.1.0）：AssistMarkType=2 时为答案卷图，=0 时为多图跨页
    if getattr(args, "image_url_list", None):
        req.ImageUrlList = args.image_url_list
        if len(req.ImageUrlList) > 1 and getattr(args, "assist_mark_type", None) == 2:
            print("警告: AssistMarkType=2 时答案卷图最多 1 张，多余 URL 将被服务端忽略", file=sys.stderr)
    if getattr(args, "image_base64_list", None):
        req.ImageBase64List = load_image_base64_list(args.image_base64_list)
        if len(req.ImageBase64List) > 1 and getattr(args, "assist_mark_type", None) == 2:
            print("警告: AssistMarkType=2 时答案卷图最多 1 张，多余图片将被服务端忽略", file=sys.stderr)

    if args.pdf_page_number is not None:
        if args.pdf_page_number < 1:
            print("错误: PdfPageNumber 必须 >= 1", file=sys.stderr)
            sys.exit(1)
        req.PdfPageNumber = args.pdf_page_number

    if args.single_question:
        req.BoolSingleQuestion = True

    if args.enable_deep_think:
        req.EnableDeepThink = True

    if args.question_config:
        req.QuestionConfigMap = validate_question_config(args.question_config)

    if args.reference_answer:
        req.ReferenceAnswer = args.reference_answer

    # ===== 新版接口能力 =====
    # 模型选择: yuanbao_correction_model(快速8s) / youtu_correction_model(深度12-30s+置信度)
    if args.model_type:
        req.ModelType = args.model_type

    # 图片矫正: 切边/弯曲/方向矫正
    if args.enable_image_crop:
        req.EnableImageCrop = True

    # 辅助批改类型: 0无 / 1单题文本辅助 / 2整页辅助批改
    if args.assist_mark_type is not None:
        req.AssistMarkType = args.assist_mark_type

    # 辅助批改图片（答案页等），最多1张（AssistMarkType=2）
    if args.assist_image:
        assist_b64 = load_image_base64(args.assist_image)
        if args.assist_mark_type == 2:
            req.ImageBase64List = [assist_b64]
        else:
            # 多图同时批改（跨页场景）
            req.ImageBase64List = [load_image_base64(args.image_base64)] if args.image_base64 else []
            req.ImageBase64List.append(assist_b64)

    # 辅助批改文本（AssistMarkType=1）：兼容 --assist-map / --answer-assist-map
    assist_map_value = getattr(args, "answer_assist_map", None) or getattr(args, "assist_map", None)
    if assist_map_value:
        req.AnswerAssistMap = validate_answer_assist_map(assist_map_value)

    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException

    try:
        resp = client.SubmitQuestionMarkAgentJob(req)
    except TencentCloudSDKException as e:
        error_desc = ERROR_CODE_MAP.get(e.code, "")
        error_msg = f"提交任务失败 [{e.code}]: {e.message}"
        if error_desc:
            error_msg += f" ({error_desc})"
        print(error_msg, file=sys.stderr)
        if e.requestId:
            print(f"RequestId: {e.requestId}", file=sys.stderr)
        sys.exit(1)

    return json.loads(resp.to_json_string())


def poll_job_result(client, models, job_id: str, poll_interval: int, poll_timeout: int) -> dict:
    """轮询查询任务结果，返回查询响应的JSON。"""
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException

    start_time = time.time()
    poll_count = 0

    while True:
        elapsed = time.time() - start_time
        if elapsed > poll_timeout:
            print(
                f"错误: 轮询超时（已等待 {int(elapsed)} 秒，超时限制 {poll_timeout} 秒）",
                file=sys.stderr,
            )
            sys.exit(1)

        poll_count += 1
        req = models.DescribeQuestionMarkAgentJobRequest()
        req.JobId = job_id

        try:
            resp = client.DescribeQuestionMarkAgentJob(req)
        except TencentCloudSDKException as e:
            error_desc = ERROR_CODE_MAP.get(e.code, "")
            error_msg = f"查询任务失败 [{e.code}]: {e.message}"
            if error_desc:
                error_msg += f" ({error_desc})"
            print(error_msg, file=sys.stderr)
            if e.requestId:
                print(f"RequestId: {e.requestId}", file=sys.stderr)
            sys.exit(1)

        resp_json = json.loads(resp.to_json_string())
        job_status = resp_json.get("JobStatus", "")
        status_desc = JOB_STATUS_MAP.get(job_status, job_status)

        if job_status in JOB_TERMINAL_STATES:
            if job_status == "FAIL":
                error_code = resp_json.get("ErrorCode", "")
                error_message = resp_json.get("ErrorMessage", "")
                print(f"任务执行失败 [{error_code}]: {error_message}", file=sys.stderr)
                request_id = resp_json.get("RequestId", "")
                if request_id:
                    print(f"RequestId: {request_id}", file=sys.stderr)
                sys.exit(1)
            return resp_json

        # 非终态，打印进度信息后继续轮询
        print(
            f"[轮询 #{poll_count}] 任务状态: {status_desc} ({job_status})，"
            f"已等待 {int(elapsed)} 秒，{poll_interval} 秒后重试...",
            file=sys.stderr,
        )
        time.sleep(poll_interval)


def run(args: argparse.Namespace) -> None:
    """执行试题批改主流程。"""
    try:
        from tencentcloud.common import credential
        from tencentcloud.common.profile.client_profile import ClientProfile
        from tencentcloud.common.profile.http_profile import HttpProfile
        from tencentcloud.ocr.v20181119 import ocr_client, models
    except ImportError:
        print(
            "错误: 缺少依赖 tencentcloud-sdk-python，请执行: pip install tencentcloud-sdk-python",
            file=sys.stderr,
        )
        sys.exit(1)

    secret_id, secret_key = validate_env()

    # 构建客户端
    cred = credential.Credential(secret_id, secret_key)
    http_profile = HttpProfile()
    http_profile.endpoint = get_endpoint()
    client_profile = ClientProfile()
    client_profile.httpProfile = http_profile
    client_profile.request_client = resolve_user_agent(args.user_agent)
    region = args.region if args.region else "ap-guangzhou"
    client = ocr_client.OcrClient(cred, region, client_profile)

    # 步骤1: 提交任务
    print("正在提交试题批改任务...", file=sys.stderr)
    submit_resp_json = submit_job(client, models, args)
    job_id = submit_resp_json.get("JobId", "")
    question_count = submit_resp_json.get("QuestionCount", "0")

    if not job_id:
        print("错误: 提交任务成功但未返回 JobId", file=sys.stderr)
        sys.exit(1)

    print(f"任务提交成功，JobId: {job_id}，切题数量: {question_count}", file=sys.stderr)

    # 步骤2: 轮询查询结果
    print("正在轮询查询批改结果...", file=sys.stderr)
    describe_resp_json = poll_job_result(
        client,
        models,
        job_id,
        poll_interval=args.poll_interval,
        poll_timeout=args.poll_timeout,
    )

    print("任务完成，正在输出结果...", file=sys.stderr)

    if args.raw:
        # 原始JSON输出模式（合并submit和describe的结果）
        raw_output = {
            "JobId": job_id,
            "QuestionCount": question_count,
            "QuestionInfo": submit_resp_json.get("QuestionInfo"),
        }
        raw_output.update(describe_resp_json)
        print(json.dumps(raw_output, ensure_ascii=False, indent=2))
    else:
        result = format_response(submit_resp_json, describe_resp_json)
        print(json.dumps(result, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    parser = argparse.ArgumentParser(
        description="腾讯云试题批改Agent(SubmitQuestionMarkAgentJob/DescribeQuestionMarkAgentJob)调用工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 通过URL进行整卷批改（输出知识点和正确答案）
  python main.py --image-url "https://example.com/exam_paper.jpg" \\
    --question-config '{"KnowledgePoints":true,"TrueAnswer":true}'

  # 通过URL进行单题批改（带参考答案）
  python main.py --image-url "https://example.com/single_question.jpg" \\
    --single-question --reference-answer "x=2"

  # 开启深度思考模式
  python main.py --image-url "https://example.com/exam.jpg" --enable-deep-think

  # 通过文件路径进行批改（自动Base64编码）
  python main.py --image-base64 ./exam_paper.png

  # 批改PDF试卷（不传 --pdf-page-number 时按接口默认处理，默认第1页；
  # 多页实测建议逐页提交，直接整份提交会导致切题严重不全）
  python main.py --image-base64 ./exam.pdf --pdf-page-number 2

  # 单题跨页：多图同时批改
  python main.py --image-base64-list ./p1.png ./p2.png --assist-mark-type 0

  # 整页答案卷辅助批改：待批改卷 + 答案卷图片（URL 形式）
  python main.py --image-url "https://example.com/exam.jpg" \\
    --assist-mark-type 2 --image-url-list "https://example.com/answer.jpg"

  # 输出原始JSON响应
  python main.py --image-url "https://example.com/exam.jpg" --raw

  # 指定地域和自定义轮询参数
  python main.py --image-url "https://example.com/exam.jpg" \\
    --region ap-beijing --poll-interval 3 --poll-timeout 300

  # 【新版】深度批改模型 + 步骤级批改
  python main.py --image-base64 ./exam.jpg \\
    --model-type youtu_correction_model \\
    --question-config '{"StepCorrection":true,"QuickGradingEnabled":false}'

  # 【新版】整页辅助批改：传入答案页图片，让API对照答案判分
  python main.py --image-base64 ./student.jpg \\
    --assist-mark-type 2 --assist-image ./answer_sheet.jpg

  # 【新版】单题文本辅助批改：直接传参考答案和题干
  python main.py --image-base64 ./q1.jpg --assist-mark-type 1 \\
    --assist-map '{"ReferenceAnswer":"x=2","QuestionAuxStem":"解方程x²-4x+4=0"}'

  # 【新版】开启图片矫正（切边/弯曲/方向）
  python main.py --image-base64 ./crooked.jpg --enable-image-crop
        """,
    )

    # 图片输入（四种形式互斥）
    img_group = parser.add_mutually_exclusive_group(required=True)
    img_group.add_argument(
        "--image-url",
        type=str,
        help="图片/PDF的URL地址",
    )
    img_group.add_argument(
        "--image-base64",
        type=str,
        help="图片/PDF的Base64字符串，或文件路径（自动编码）",
    )
    img_group.add_argument(
        "--image-base64-list",
        nargs="+", metavar="FILE_OR_B64",
        help="批量图片/PDF（Base64或文件路径）。AssistMarkType=2 时为答案卷图（最多1张）；=0 时为多图跨页",
    )
    img_group.add_argument(
        "--image-url-list",
        nargs="+", metavar="URL",
        help="批量图片/PDF URL。AssistMarkType=2 时为答案卷图（最多1张）；=0 时为多图跨页",
    )

    # 可选参数
    parser.add_argument(
        "--pdf-page-number",
        type=int,
        default=None,
        help="PDF页码，必须>=1；不传则按接口默认（第1页）。多页建议逐页提交，勿整份提交",
    )
    parser.add_argument(
        "--single-question",
        action="store_true",
        default=False,
        help="是否单题批改（跳过切题），默认false",
    )
    parser.add_argument(
        "--enable-deep-think",
        action="store_true",
        default=False,
        help="是否开启深度思考（更深层推理，速度更慢），默认false",
    )
    parser.add_argument(
        "--question-config",
        type=str,
        default=None,
        help='题目信息输出配置，JSON字符串，例如: \'{"KnowledgePoints":true,"TrueAnswer":true}\'',
    )
    parser.add_argument(
        "--reference-answer",
        type=str,
        default=None,
        help="单题批改时的参考答案（仅单题时有效）",
    )
    # ===== 新版接口能力 =====
    parser.add_argument(
        "--model-type",
        type=str,
        default=None,
        choices=["yuanbao_correction_model", "youtu_correction_model"],
        help="批改模型：yuanbao_correction_model(默认,快速约8s) / youtu_correction_model(深度12-30s,精度更高,支持题目级置信度)",
    )
    parser.add_argument(
        "--enable-image-crop",
        action="store_true",
        default=False,
        help="开启切边/弯曲矫正/方向矫正等图片前处理",
    )
    parser.add_argument(
        "--assist-mark-type",
        type=int,
        default=None,
        choices=[0, 1, 2],
        help="辅助批改类型：0无 / 1单题文本辅助(配合--assist-map) / 2整页辅助批改(配合--assist-image传答案页)",
    )
    parser.add_argument(
        "--assist-image",
        type=str,
        default=None,
        help="辅助批改图片路径（答案页），AssistMarkType=2时最多1张；其他情况作为跨页批改附加图",
    )
    parser.add_argument(
        "--assist-map",
        type=str,
        default=None,
        help='单题辅助批改文本JSON，AssistMarkType=1时生效，如 \'{"ReferenceAnswer":"x=2","QuestionAuxStem":"题干"}\'。与 --answer-assist-map 等价',
    )
    parser.add_argument(
        "--answer-assist-map",
        type=str,
        default=None,
        help='--assist-map 的别名（v1.1.0 参数名），两者取其一即可',
    )
    parser.add_argument(
        "--poll-interval",
        type=int,
        default=DEFAULT_POLL_INTERVAL,
        help=f"轮询间隔时间（秒），默认{DEFAULT_POLL_INTERVAL}",
    )
    parser.add_argument(
        "--poll-timeout",
        type=int,
        default=DEFAULT_POLL_TIMEOUT,
        help=f"轮询超时时间（秒），默认{DEFAULT_POLL_TIMEOUT}",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        default=False,
        help="输出原始JSON响应（不做格式化处理）",
    )
    parser.add_argument(
        "--region",
        type=str,
        default=None,
        help="腾讯云地域，默认 ap-guangzhou",
    )
    parser.add_argument(
        "--user-agent",
        type=str,
        default=None,
        help="客户端标识，用于统计调用来源。不传时自动探测渠道并输出 Skills/<Channel>，无法识别时回退为 Skills",
    )

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
