#!/usr/bin/env python3
"""
统一入口：自动判断输入是「试卷」还是「作文」，路由到对应脚本。

用法:
  python grade.py <图片路径> [--force exam|essay] [--dry-run]

判断逻辑：
  1. 调用腾讯云通用OCR识别图片文字
  2. 按关键词特征打分（试卷特征词 vs 作文特征词）
  3. 分数高者胜出；差距不明显时默认按试卷处理并提示

--force 可强制指定类型，跳过判断。
--dry-run 只显示判断结果，不实际调用批改接口（省费用）。
"""
import argparse
import json
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 试卷特征词（命中加分）
EXAM_KEYWORDS = [
    "选择题", "填空题", "解答题", "答题卡", "考生号", "座位号", "班别", "姓名",
    "本题共", "每小题", "共30分", "共15分", "解方程", "求证", "如图", "已知",
    "A.", "B.", "C.", "D.", "得分", "评分标准", "参考答案", "数 学", "数学",
]
# 作文特征词
ESSAY_KEYWORDS = [
    "作文", "写作", "请以", "为题", "文体", "字数", "不少于", "记叙文", "议论文",
    "审题", "立意", " paragraphs", "essay", "composition", "write about",
    "题目：", "要求：", "写一篇", "自拟", "命题作文", "半命题",
]


def ocr_text(image_path):
    """调用通用OCR识别图片文字，返回文本。"""
    from tencentcloud.common import credential
    from tencentcloud.common.profile.client_profile import ClientProfile
    from tencentcloud.common.profile.http_profile import HttpProfile
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
    from tencentcloud.ocr.v20181119 import ocr_client, models

    sid = os.environ.get("TENCENTCLOUD_SECRET_ID")
    skey = os.environ.get("TENCENTCLOUD_SECRET_KEY")
    if not sid or not skey:
        print("错误: 缺少腾讯云密钥", file=sys.stderr)
        sys.exit(1)

    cred = credential.Credential(sid, skey)
    hp = HttpProfile()
    hp.endpoint = "ocr.tencentcloudapi.com"
    cp = ClientProfile()
    cp.httpProfile = hp
    client = ocr_client.OcrClient(cred, "ap-guangzhou", cp)

    import base64
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()

    req = models.GeneralBasicOCRRequest()
    req.ImageBase64 = b64
    try:
        resp = client.GeneralBasicOCR(req)
    except TencentCloudSDKException as e:
        print(f"OCR失败 [{e.code}]: {e.message}，将按试卷处理", file=sys.stderr)
        return ""

    data = json.loads(resp.to_json_string())
    texts = [x.get("DetectedText", "") for x in (data.get("TextDetections") or [])]
    return "\n".join(texts)


def judge(text):
    """返回 (类型, 试卷分, 作文分, 命中详情)。类型可能为 exam/essay/unknown。"""
    exam_hits = [k for k in EXAM_KEYWORDS if k in text]
    essay_hits = [k for k in ESSAY_KEYWORDS if k in text.lower()]
    # 给"作文"类词更高权重，避免试卷中出现"作文题"误判
    exam_score = len(exam_hits)
    essay_score = sum(3 if k in ("作文", "写作", "写一篇", "essay", "composition") else 2 for k in essay_hits)

    if exam_score == 0 and essay_score == 0:
        kind = "unknown"  # 无任何特征，交给用户/上层判断
    elif essay_score > exam_score:
        kind = "essay"
    elif exam_score > essay_score:
        kind = "exam"
    else:
        kind = "unknown"  # 平局也不猜
    return kind, exam_score, essay_score, {"试卷特征": exam_hits, "作文特征": essay_hits}


def build_parser():
    p = argparse.ArgumentParser(description="自动判断试卷/作文并路由到对应批改脚本")
    p.add_argument("image", help="图片路径")
    p.add_argument("--force", choices=["exam", "essay"], help="强制指定类型，跳过判断")
    p.add_argument("--dry-run", action="store_true", help="只显示判断结果")
    p.add_argument("--structure", type=int, default=1, help="作文批改时的篇章结构开关")
    p.add_argument("--grade", type=str, default=None,
                   help="作文年级标准：elementary / grade7-grade9 / grade10-grade12 / cet4 / cet6")
    p.add_argument("--prompt", type=str, default=None, help="作文题目")
    p.add_argument("--requirements", type=str, default=None, help="作文写作要求")
    p.add_argument("--annotate", action="store_true", help="作文批改时把建议坐标画回原卷")
    p.add_argument("--question-config", type=str, default=None,
                   help="试卷批改时透传的 QuestionConfigMap JSON")
    return p


def main():
    args = build_parser().parse_args()

    if not os.path.isfile(args.image):
        print(f"错误: 文件不存在: {args.image}", file=sys.stderr)
        sys.exit(1)

    if args.force:
        kind, es, ys, hits = args.force, 0, 0, {"说明": "用户强制指定"}
    else:
        print("正在识别图片类型...", file=sys.stderr)
        text = ocr_text(args.image)
        kind, es, ys, hits = judge(text)

    label = {"exam": "试卷", "essay": "作文", "unknown": "无法确定"}[kind]
    print(f"判断结果: {label} (试卷特征分={es}, 作文特征分={ys})", file=sys.stderr)
    print(json.dumps(hits, ensure_ascii=False), file=sys.stderr)

    if kind == "unknown":
        print("提示: 图片缺少可识别的题型特征，无法自动判断。请用 --force exam 或 --force essay 指定类型。", file=sys.stderr)

    if args.dry_run:
        print(json.dumps({"类型": kind, "试卷分": es, "作文分": ys, "命中": hits}, ensure_ascii=False, indent=2))
        return

    if kind == "unknown":
        # 不确定时不猜，避免用错接口浪费费用
        print(json.dumps({"状态": "需人工指定类型", "类型": kind, "命中": hits}, ensure_ascii=False, indent=2))
        sys.exit(2)

    script = "main.py" if kind == "exam" else "essay_main.py"
    if kind == "exam":
        cmd = [sys.executable, os.path.join(SCRIPT_DIR, script), "--image-base64", args.image]
        qc = args.question_config or '{"KnowledgePoints":true,"TrueAnswer":true}'
        cmd += ["--question-config", qc]
    else:
        cmd = [sys.executable, os.path.join(SCRIPT_DIR, script), "--image", args.image]
        if args.structure:
            cmd += ["--structure", str(args.structure)]
        if args.grade:
            cmd += ["--grade", args.grade]
        if args.prompt:
            cmd += ["--prompt", args.prompt]
        if args.requirements:
            cmd += ["--requirements", args.requirements]
        if args.annotate:
            cmd += ["--annotate"]

    print(f"路由到: {script}", file=sys.stderr)
    r = subprocess.run(cmd)
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
