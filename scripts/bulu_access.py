"""Classify a visible outdoor site prompt locally. Never opens a browser or retries a request."""
import argparse
import json
import re
import subprocess
import sys

if __package__:
    from .hiking import PLATFORMS
    from .process_env import child_env
else:
    from hiking import PLATFORMS
    from process_env import child_env

MESSAGES = {
    "debug": "两步路提示调试环境，已停用本轮自动访问。请在普通浏览器或手机查看该轨迹，提供去隐私的北向全线图、岔口编号或允许使用的轨迹。",
    "verify": "两步路要求本人验证。请在当前窗口完成确认，能看到轨迹详情与标注点后告诉我。",
    "login": "两步路需要登录。请在当前窗口自行登录，能看到轨迹详情与标注点后告诉我。",
    "limited": "两步路限制访问，已停止请求。请稍后人工查看，或提供去隐私的路线资料。",
    "unknown": "两步路详情或标注点尚未核实，请人工查看当前页面。",
}


def classify(prompt, *, details=False):
    text = re.sub(r"\s+", "", prompt).lower()
    if details:
        # Optional comments, favourites or downloads do not block a readable route.
        text = re.sub(r"(?:请先|请|需要|扫码|立即)?登录后(?:才可|可|才能)?(?:下载|收藏|评论|点赞)", "", text)
    for status, pattern in (
        ("debug", r"正在被调试|正在调试|调试环境|检测到.{0,12}调试|关闭.{0,8}开发者工具|debugger|devtools"),
        ("limited", r"访问受限|访问过于频繁|请求过于频繁|操作频繁|禁止访问|访问被拒绝|toomanyrequests"),
        ("verify", r"客户端异常|合法用户|人机验证|身份核验|安全验证|请完成验证|验证码"),
        ("login", r"请先登录|请登录|需要登录|登录后|扫码登录|立即登录|未登录"),
    ):
        if re.search(pattern, text):
            return status
    return "ready" if details else "unknown"


def notify(message):
    # Fixed text via argv only. Closing the dialog never implies permission to resume.
    if sys.platform != "darwin":
        return False
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-e", "on run argv", "-e",
             'display dialog (item 1 of argv) with title "旅行规划 · 需要人工协助" buttons {"知道了"} default button 1',
             "-e", "end run", message], capture_output=True, timeout=120, env=child_env())
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--platform", choices=PLATFORMS, default="bulu")
    cli.add_argument("--details", action="store_true", help="已经人工核对说明和标注点均可读")
    cli.add_argument("--popup", action="store_true", help="宿主无交互弹窗时用 macOS 对话框")
    args = cli.parse_args()
    status = classify(sys.stdin.readline(2048) if sys.stdin.isatty() else sys.stdin.read(2048), details=args.details)
    message = MESSAGES.get(status, "").replace("两步路", PLATFORMS[args.platform])
    shown = bool(message and args.popup and notify(message))
    print(json.dumps(dict(status=status, stop=status != "ready", message=message,
                          popup_acknowledged=shown), ensure_ascii=False))
    return 0 if status == "ready" else 2


if __name__ == "__main__":
    sys.exit(main())
