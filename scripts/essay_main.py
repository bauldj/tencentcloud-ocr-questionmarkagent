#!/usr/bin/env python3
"""
腾讯云作文批改 Agent（教育SuperAgent）调用脚本 v1.1.0-enhanced
接口: SubmitMarkEssayAgentJob / DescribeMarkEssayAgentJob
域名: ocr.tencentcloudapi.com
密钥: 从环境变量 TENCENTCLOUD_SECRET_ID / TENCENTCLOUD_SECRET_KEY 读取

与 main.py（试题批改）并列，互不干扰。

v1.1.0-enhanced 新增：
  - 提交限频控制（接口 2 次/分钟，批量提交自动限速）
  - 年级标准 --grade（elementary / grade7-grade9 / grade10-grade12 / cet4 / cet6）
  - 作文题目 --prompt 与写作要求 --requirements
  - AgentResultJson 评分/四维度分项探测
  - --annotate 把 SentenceSuggests 的 Positions 坐标画回原卷（需 Pillow）

用法:
  python essay_main.py --image <图片路径> [--image <图片路径2> ...]
  python essay_main.py --image ./essay.jpg --structure 1 --grade grade9
  python essay_main.py --image ./essay.jpg --prompt "我的妈妈" --requirements "不少于600字"
  python essay_main.py --image ./essay.jpg --annotate --out-dir ./graded
  python essay_main.py --image ./essay.jpg --raw

说明: 实测 SentenceSuggests（逐句建议）稳定返回；总分/分项评分字段是否返回
      取决于接口配置，脚本会尽力探测并原样输出，探测不到时不臆造分数。
"""
import argparse
import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_loader import validate_env, get_endpoint

MAX_BYTES = 10 * 1024 * 1024

# 官方产品文档给出的年级标准取值
VALID_GRADES = {
    "elementary", "grade7-grade9", "grade10-grade12", "cet4", "cet6",
}
# 接口限频：提交 2 次/分钟 => 两次提交至少间隔 30 秒
DEFAULT_SUBMIT_INTERVAL = 30


def load_b64(path):
    with open(path, "rb") as f:
        raw = f.read()
    if len(raw) > MAX_BYTES:
        print(f"错误: {path} 超过 10MB", file=sys.stderr)
        sys.exit(1)
    return "data:image/" + ("png" if path.lower().endswith(".png") else "jpeg") + ";base64," + base64.b64encode(raw).decode()


def build_parser():
    p = argparse.ArgumentParser(description="腾讯云作文批改Agent调用工具 v1.1.0-enhanced")
    p.add_argument("--image", action="append", required=True, help="作文图片路径，可多次传（多页作文）")
    p.add_argument("--structure", type=int, default=0, help="是否输出篇章结构与内容分析：1开启，0关闭")
    p.add_argument("--agent-type", type=int, default=0, help="0=中英文作文批改(默认)，1/2=题库拆录")
    p.add_argument("--grade", type=str, default=None,
                   help="年级标准：elementary / grade7-grade9 / grade10-grade12 / cet4 / cet6")
    p.add_argument("--prompt", type=str, default=None, help="作文题目（可选，随配置传入）")
    p.add_argument("--requirements", type=str, default=None, help="写作要求（可选，随配置传入）")
    p.add_argument("--submit-interval", type=int, default=DEFAULT_SUBMIT_INTERVAL,
                   help=f"批量提交间隔秒数，接口限频 2 次/分钟，默认 {DEFAULT_SUBMIT_INTERVAL}")
    p.add_argument("--poll-interval", type=int, default=3, help="轮询间隔秒")
    p.add_argument("--poll-timeout", type=int, default=180, help="轮询超时秒")
    p.add_argument("--annotate", action="store_true", help="把 SentenceSuggests 的 Positions 坐标画回原卷（需 Pillow）")
    p.add_argument("--out-dir", type=str, default=None, help="--annotate 输出目录，默认 <图片目录>/graded")
    p.add_argument("--raw", action="store_true", help="输出原始JSON")
    p.add_argument("--region", default="ap-guangzhou")
    return p


def build_config(args):
    """组装 QuestionConfigMap：篇章结构 + 年级标准 + 题目/要求。"""
    cfg = {}
    if args.structure:
        cfg["StructureAndContent"] = "1"
    if args.grade:
        if args.grade not in VALID_GRADES:
            print(f"错误: --grade 只能是 {', '.join(sorted(VALID_GRADES))} 之一", file=sys.stderr)
            sys.exit(1)
        cfg["Grade"] = args.grade
    if args.prompt:
        cfg["Prompt"] = args.prompt
    if args.requirements:
        cfg["Requirements"] = args.requirements
    return json.dumps(cfg, ensure_ascii=False) if cfg else None


def probe_score(result):
    """尽力探测评分字段：顶层 -> AgentResultJson -> ThoughtContent。"""
    found = {}
    for key in ("Score", "TotalScore", "Comment", "总分", "评语", "Dimensions", "ScoreDetails"):
        v = result.get(key)
        if v not in (None, "", {}):
            found[key] = v
    for key in ("AgentResultJson", "ThoughtContent"):
        raw = result.get(key)
        if not raw:
            continue
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
        except (ValueError, TypeError):
            found[key + "原文"] = str(raw)[:2000]
            continue
        if isinstance(obj, dict):
            nested = {}
            for sk in ("Score", "TotalScore", "Comment", "Dimensions", "总分", "评语"):
                if obj.get(sk) not in (None, "", {}):
                    nested[sk] = obj[sk]
            if nested:
                found["来自" + key] = nested
        else:
            found[key + "原文"] = str(obj)[:2000]
    return found


def annotate_images(args, results):
    """用 SentenceSuggests[].Positions[].Position 的 4 角点坐标在原卷画红框与编号。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("警告: 未安装 Pillow，跳过 --annotate。请执行 pip install pillow", file=sys.stderr)
        return
    out_dir = args.out_dir or os.path.join(os.path.dirname(os.path.abspath(args.image[0])), "graded")
    os.makedirs(out_dir, exist_ok=True)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", 28)
    except Exception:
        font = ImageFont.load_default()

    for idx, (img_path, result) in enumerate(zip(args.image, results), 1):
        im = Image.open(img_path).convert("RGBA")
        overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        suggests = result.get("SentenceSuggests") or []
        for s in suggests:
            sid = s.get("ID", "?")
            label = str(s.get("SubType") or s.get("Type") or "")
            for pos in s.get("Positions") or []:
                p = pos.get("Position") or []
                if len(p) < 8:
                    continue
                pts = [(int(p[i]), int(p[i + 1])) for i in range(0, 8, 2)]
                d.line(pts + [pts[0]], fill=(220, 20, 30, 255), width=4)
                d.text((pts[0][0], max(0, pts[0][1] - 30)), f"#{sid} {label}", font=font, fill=(220, 20, 30, 255))
        out_path = os.path.join(out_dir, f"作文批改_{os.path.basename(img_path).rsplit('.', 1)[0]}.jpg")
        Image.alpha_composite(im, overlay).convert("RGB").save(out_path, quality=90)
        print(f"已生成批注图: {out_path}（{len(suggests)} 条建议）", file=sys.stderr)


def main():
    args = build_parser().parse_args()

    from tencentcloud.common import credential
    from tencentcloud.common.profile.client_profile import ClientProfile
    from tencentcloud.common.profile.http_profile import HttpProfile
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
    from tencentcloud.ocr.v20181119 import ocr_client, models

    sid, skey = validate_env()
    cred = credential.Credential(sid, skey)
    hp = HttpProfile()
    hp.endpoint = get_endpoint()
    cp = ClientProfile()
    cp.httpProfile = hp
    client = ocr_client.OcrClient(cred, args.region, cp)

    config = build_config(args)
    images = [load_b64(p) for p in args.image]

    # 提交（按限频间隔逐张提交）
    print("正在提交作文批改任务...", file=sys.stderr)
    job_ids = []
    for i, img in enumerate(images):
        if i > 0 and args.submit_interval > 0:
            print(f"接口限频 2 次/分钟，等待 {args.submit_interval} 秒后提交下一篇...", file=sys.stderr)
            time.sleep(args.submit_interval)
        req = models.SubmitMarkEssayAgentJobRequest()
        req.ImageBase64List = [img]
        req.AgentType = args.agent_type
        if config:
            req.QuestionConfigMap = config
        try:
            resp = client.SubmitMarkEssayAgentJob(req)
        except TencentCloudSDKException as e:
            print(f"提交失败 [{e.code}]: {e.message}", file=sys.stderr)
            if e.requestId:
                print(f"RequestId: {e.requestId}", file=sys.stderr)
            sys.exit(1)
        submit_json = json.loads(resp.to_json_string())
        if args.raw:
            print("=== SUBMIT ===")
            print(json.dumps(submit_json, ensure_ascii=False, indent=2))
        ids = submit_json.get("JobIds") or []
        if not ids:
            print("错误: 未返回 JobIds", file=sys.stderr)
            sys.exit(1)
        job_ids.extend(ids)
        print(f"提交成功, JobIds: {ids}", file=sys.stderr)

    # 轮询（每个 JobId）
    results = []
    start = time.time()
    for jid in job_ids:
        while True:
            if time.time() - start > args.poll_timeout:
                print("错误: 轮询超时", file=sys.stderr)
                sys.exit(1)
            dreq = models.DescribeMarkEssayAgentJobRequest()
            dreq.JobId = jid
            try:
                dresp = client.DescribeMarkEssayAgentJob(dreq)
            except TencentCloudSDKException as e:
                print(f"查询失败 [{e.code}]: {e.message}", file=sys.stderr)
                sys.exit(1)
            dj = json.loads(dresp.to_json_string())
            status = dj.get("JobStatus", "")
            print(f"[{jid}] 状态: {status}", file=sys.stderr)
            if status in ("DONE", "FAIL"):
                results.append(dj)
                break
            time.sleep(args.poll_interval)

    if args.raw:
        print("=== RESULT ===")
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        out = {"任务数": len(results), "年级标准": args.grade or "未指定", "批改结果": []}
        for r in results:
            item = {
                "任务状态": r.get("JobStatus"),
                "错误码": r.get("ErrorCode"),
                "旋转角度": r.get("Angle"),
            }
            grouped = {}
            for s in r.get("SentenceSuggests") or []:
                t = s.get("Type", "未分类")
                grouped.setdefault(t, []).append({
                    "原文": s.get("Origin"),
                    "建议": s.get("Replace"),
                    "说明": s.get("Message"),
                    "子类型": s.get("SubType"),
                })
            item["逐句建议"] = grouped
            item["建议总数"] = len(r.get("SentenceSuggests") or [])
            score = probe_score(r)
            if score:
                item["评分与评语"] = score
            out["批改结果"].append(item)
        print(json.dumps(out, ensure_ascii=False, indent=2))

    if args.annotate:
        annotate_images(args, results)


if __name__ == "__main__":
    main()
