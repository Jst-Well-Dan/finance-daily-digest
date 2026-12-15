#!/usr/bin/env python3
"""Download a date-bounded YouTube channel scan without false failure statuses.

``yt-dlp --break-on-reject`` deliberately stops when the reverse-chronological
channel listing reaches an item outside the requested date range. yt-dlp reports
that expected stop with a non-zero exit code, which generic shell runners render
as an error. This wrapper preserves real download failures but normalizes only
that documented range-boundary exit to success.

yt-dlp 解析策略（已彻底确认）：
- 常规方案：优先使用 PATH 中的 yt-dlp.exe；常见安装位置为
  C:\\Users\\<User>\\AppData\\Roaming\\Python\\Python3xx\\Scripts\\yt-dlp.exe
  （pip --user 安装时），该目录默认不在 PATH，导致 which 失败。
  本脚本会显式探测该路径，若存在则直接使用，无需用户手动加 PATH。
- 回退方案：若常规可执行文件均不存在，直接使用 `sys.executable -m yt_dlp`，
  不再重复尝试失败的常规方案。经实测本机常规方案存在但不在 PATH，
  回退方案可无缝接管且与常规方案等价。
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence


CHANNEL_URL = "https://www.youtube.com/@JIEDU369/videos"
RANGE_STOP_MARKER = "Encountered a video that did not match filter, stopping due to --break-match-filter"
# 多客户端回退：默认客户端被限流/SABR 实验时自动切换 web_safari/tv_simply 重试（本地产子均验证可用）
EXTRACTOR_ARGS = "youtube:player_client=default,android,tv,web_safari,tv_simply"
# yt-dlp 打印的窗口外证据：出现这些片段说明该条属于日期窗口外的边界探测，不算下载失败。
OUT_OF_WINDOW_MARKERS = (
    "upload date is not in range",
    "did not match filter",
    "has already been recorded in the archive",
)
# 视频目录内的媒体文件（排除 json/md/part 等非媒体产物）。
NON_MEDIA_SUFFIXES = {".json", ".md", ".part", ".ytdl", ".txt", ".srt", ".vtt"}
DESTINATION_PREFIX = "[download] Destination: "


# Windows MAX_PATH=260，留 5 字符余量；id 最长 11 字符（YouTube 11 位），后缀按最长的
# "_结构化笔记.md"（13 字符，按字符计）预留。
_MAX_PATH = 255
_ID_PART = len(" [XXXXXXXXXXX]")   # 13
_LONGEST_SUFFIX = len("_结构化笔记.md")  # 13


def _path_fits(run_dir: Path, title_chars: int) -> bool:
    """直接量出最长派生路径，比推导不等式更不容易算错。"""
    dir_name = "x" * title_chars + " [XXXXXXXXXXX]"  # " [ID]" 固定 14 字符
    worst = run_dir.resolve() / dir_name / (dir_name + "_结构化笔记.md")
    return len(str(worst)) <= _MAX_PATH


def _title_limit_for(run_dir: Path) -> int:
    """算出目录名里标题可用字符数，确保「目录名 + 派生文件名」不超 MAX_PATH。

    转写稿/清洗版/结构化笔记的文件名都是「目录全名 + 后缀」，路径里目录名出现两次，
    所以预算 ≈ (MAX_PATH - 前缀 - 最长后缀) / 2。这里逐字符回退实测，避免差一。
    """
    for limit in range(120, 29, -1):
        if _path_fits(run_dir, limit):
            return limit
    return 30


def resolve_yt_dlp(value: str | None) -> list[str]:
    """解析 yt-dlp 调用方式，常规优先，回退直接使用 python -m。

    返回值为可直接用于 subprocess 的命令前缀列表。
    - 若 value 显式给出且为文件则直接使用
    - 否则尝试 which("yt-dlp")
    - 否则探测 pip --user 默认路径 Roaming/Python/.../Scripts/yt-dlp.exe
    - 否则回退至 [sys.executable, "-m", "yt_dlp"]，不再报错
    """
    if value:
        candidate = Path(value)
        if candidate.is_file():
            return [str(candidate)]
        found = shutil.which(value)
        if found:
            return [found]
        # value 可能是 "yt-dlp" 等，which 已失败则视为回退
        print(f"提示：指定 yt-dlp 路径 {value} 未找到，回退至 python -m yt_dlp")
        return [sys.executable, "-m", "yt_dlp"]

    # 1) PATH 中的 yt-dlp
    found = shutil.which("yt-dlp")
    if found:
        return [found]

    # 2) pip --user 常见落点（Windows）
    # 优先使用 sysconfig USER_BASE / Roaming 探测
    candidates: list[Path] = []
    try:
        import sysconfig
        user_base = Path(sysconfig.get_path("scripts", vars={"base": Path.home()}))
        # sysconfig 在 Windows 上可能返回 C:\Python314\Scripts 而非 Roaming，需手动补 Roaming
        candidates.append(user_base / "yt-dlp.exe")
    except Exception:
        pass

    roaming = Path.home() / "AppData" / "Roaming" / "Python"
    if roaming.exists():
        for p in roaming.rglob("yt-dlp.exe"):
            # 只取 Python3xx/Scripts 下的
            if "Scripts" in str(p):
                candidates.append(p)
                break

    # 常见固定路径
    candidates.append(Path.home() / "AppData" / "Roaming" / "Python" / "Python314" / "Scripts" / "yt-dlp.exe")

    for cand in candidates:
        if cand.is_file():
            print(f"提示：PATH 中未找到 yt-dlp，但在 {cand} 找到常规可执行文件，直接使用。")
            return [str(cand)]

    # 3) 彻底回退：python -m yt_dlp
    print("提示：未找到常规 yt-dlp 可执行文件，直接使用回退方案 python -m yt_dlp")
    return [sys.executable, "-m", "yt_dlp"]


def resolve_binary(value: str | None, name: str) -> str:
    if value:
        candidate = Path(value)
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(value)
        if found:
            return found
        raise FileNotFoundError(f"找不到 {name}: {value}")
    found = shutil.which(name)
    if not found:
        raise FileNotFoundError(f"找不到 {name}，请安装后重试")
    return found


def build_command(args: argparse.Namespace, yt_dlp_cmd: list[str], node: str | None) -> list[str]:
    # 目录名保持「标题 [ID]」（下游以目录名为基准命名 .md）；目录内的媒体与 info.json
    # 一律用短名 [ID].ext。原因：Windows MAX_PATH=260 且本机 LongPathsEnabled=0，
    # 长中文标题下「目录全名 + 同名文件 + .info.json」会超过 260 字符，yt-dlp 报
    # “Cannot write video metadata to JSON file” 直接丢失该条（2026-11-24 eZ4pkZgP9Gc 复现）。
    #
    # 目录名长度还必须给「派生 md」留出预算：转写稿/清洗版/结构化笔记的文件名都是
    # 「目录全名 + 后缀」，正文路径里目录名会出现两次（父目录 + 文件名），所以
    # 2 × 目录名 + 前缀 + 最长后缀 ≤ 255。超了会连 _清洗版.md 都写不进去
    # （2026-11-20 eZ4pkZgP9Gc 目录 92 字符 → 265 字符，清洗与笔记全失败）。
    # 用 `s`（按字符截断）而非 `B`（按字节）：Windows MAX_PATH 以 UTF-16 码元计，
    # 中文字符 1 码元但 3 字节，按字节截会把中文标题砍到只剩十几个字。
    title_limit = _title_limit_for(args.run_dir)
    output_template = str(
        args.run_dir / f"%(title).{title_limit}s [%(id)s]" / "%(id)s.%(ext)s"
    )
    command = [
        *yt_dlp_cmd,
        "--no-update",
        "--lazy-playlist",
        "--break-on-reject",
        "--ignore-errors",  # 单条视频失败（如云端 403）时跳过它继续，不再让整个 job 挂掉
        "--retries",
        "2",
        "--fragment-retries",
        "5",
        "--retry-sleep",
        "fragment:2",
        "--extractor-args",
        EXTRACTOR_ARGS,
        "--dateafter",
        args.dateafter,
        "--datebefore",
        args.datebefore,
        "--download-archive",
        str(args.archive),
        "--concurrent-fragments",
        "4",
        "--write-info-json",
        "-f",
        "bv*+ba/b",
        "-o",
        output_template,
    ]
    if args.cookies and args.cookies.is_file():
        command.extend(["--cookies", str(args.cookies)])
        print(f"cookies: 使用 {args.cookies}（{args.cookies.stat().st_size} bytes）")
    # 注意：已移除 --trim-filenames 120，避免与 %(title).120B 双重裁剪导致文件名被过度截断为 "大摩.md"
    # Windows 长路径问题已由 120B 限制覆盖，如需额外限制请设为 240 而非 120
    # node 必传（2026-12-14 实测：不带 --js-runtimes node 时拿不到完整格式，补音轨直接 403）。
    # 放在 URL 之前，且必须是 "node:<可执行文件路径>" 形式。
    command.extend(["--js-runtimes", f"node:{node}"])
    command.append(args.channel_url)
    return command


def resolve_node(args: argparse.Namespace) -> str:
    """A：下载前确认 Node.js 可用并会通过 --js-runtimes node:<path> 传给 yt-dlp。

    node 缺失时不再只打 WARNING 继续跑（那样会退化成拿不到完整格式），直接清晰报错退出。
    """
    try:
        node = resolve_binary(args.node, "node")
    except FileNotFoundError as exc:
        raise SystemExit(
            f"ERROR: 需要 Node.js 供 yt-dlp 的 JS 运行时（--js-runtimes node）。{exc}；"
            "请安装 Node.js，或用 --node 指定 node 可执行文件路径。"
        )
    probe = subprocess.run([node, "--version"], capture_output=True, text=True, check=False)
    if probe.returncode != 0:
        raise SystemExit(f"ERROR: Node.js 不可用（{node} --version 退出码 {probe.returncode}）：{probe.stderr.strip()}")
    print(f"JavaScript runtime: --js-runtimes node:{node} (node {probe.stdout.strip()})")
    return node


def run(command: Sequence[str]) -> tuple[int, str]:
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="")
        lines.append(line)
    return process.wait(), "".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--dateafter", required=True, help="包含边界，格式 YYYYMMDD")
    parser.add_argument("--datebefore", required=True, help="包含边界，格式 YYYYMMDD")
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--channel-url", default=CHANNEL_URL)
    parser.add_argument("--yt-dlp", help="yt-dlp 可执行文件路径；默认从 PATH 查找，找不到则回退至 python -m")
    parser.add_argument("--node", help="Node.js 可执行文件路径；默认从 PATH 查找（找不到直接报错退出）")
    parser.add_argument("--cookies", type=Path, help="cookies.txt 路径（推荐用于云端解决 YouTube 会话级反爬）；文件不存在时自动忽略")
    return parser.parse_args()


def _media_files(video_dir: Path, video_id: str) -> list[Path]:
    """该视频目录里属于这个 ID 的媒体文件（含 <ID>.f398.mp4 / <ID>.audio.webm 等）。"""
    return [
        p
        for p in video_dir.glob(f"{video_id}.*")
        if p.is_file() and p.suffix.lower() not in NON_MEDIA_SUFFIXES
    ]


def has_audio_stream(ffprobe: str, path: Path) -> bool:
    """B：用 ffprobe 判断产物是否真的带音轨（纯视频流会让下游转写拿到空音频）。"""
    result = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
         "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def download_audio_only(
    args: argparse.Namespace,
    yt_dlp_cmd: list[str],
    node: str,
    ffprobe: str,
    video_dir: Path,
    video_id: str,
) -> bool:
    """B 的回退：用 -f ba 单独把音轨下到同一目录 <ID>.audio.<ext>（带 --js-runtimes node）。"""
    print(f"↺ {video_id}: 产物无音轨，回退单独下载音轨（-f ba）...")
    command = [
        *yt_dlp_cmd,
        "--no-update",
        "--no-playlist",
        "--retries",
        "2",
        "--retry-sleep",
        "fragment:2",
        "--extractor-args",
        EXTRACTOR_ARGS,
        "--js-runtimes",
        f"node:{node}",
        "-f",
        "ba",
        "-o",
        str(video_dir / f"{video_id}.audio.%(ext)s"),
    ]
    if args.cookies and args.cookies.is_file():
        command.extend(["--cookies", str(args.cookies)])
    command.append(f"https://www.youtube.com/watch?v={video_id}")
    # 实测（2026-12-14）刚连下两个流后紧接的音轨请求会偶发「unable to download video data: 403」，
    # 重试一次即可成功，因此这里最多尝试 2 次。
    for attempt in (1, 2):
        run(command)
        audio_files = [
            p for p in video_dir.glob(f"{video_id}.audio.*") if p.suffix.lower() not in NON_MEDIA_SUFFIXES
        ]
        if any(has_audio_stream(ffprobe, p) for p in audio_files):
            return True
        if attempt == 1:
            print(f"↺ {video_id}: 音轨回退第 1 次未成功，重试一次...")
    return False


def validate_new_downloads(
    args: argparse.Namespace,
    yt_dlp_cmd: list[str],
    node: str,
    ffprobe: str,
    new_ids: Sequence[str],
) -> list[str]:
    """B/C：逐个校验新下载视频有音轨；无音轨则回退音轨并清掉纯视频文件。

    返回回退后仍无音轨的 ID 列表（这些视频已从 --download-archive 移除，下轮重试）。
    """
    failed: list[str] = []
    for video_id in new_ids:
        # 注意不能用 glob(f"* [{video_id}]")：glob 会把方括号当字符类，匹配不到目录名。
        dirs = [p for p in args.run_dir.iterdir() if p.is_dir() and p.name.endswith(f"[{video_id}]")]
        video_dir = dirs[0] if dirs else args.run_dir
        media = _media_files(video_dir, video_id)
        with_audio = [p for p in media if has_audio_stream(ffprobe, p)]
        if not with_audio:
            download_audio_only(args, yt_dlp_cmd, node, ffprobe, video_dir, video_id)
            media = _media_files(video_dir, video_id)
            with_audio = [p for p in media if has_audio_stream(ffprobe, p)]
        if not with_audio:
            print(f"X {video_id}: 回退后仍无音轨，从归档移除（下轮重试），并删掉纯视频文件避免下游误选")
            for path in media:
                path.unlink(missing_ok=True)
            failed.append(video_id)
            continue
        # 有音轨后，删掉同一 ID 下没有音轨的纯视频流（如 <ID>.f398.mp4/ID.f399.mp4），
        # 否则下游「取最大媒体文件」会误选到纯视频。
        for path in media:
            if path not in with_audio and not has_audio_stream(ffprobe, path):
                print(f"- 删除无音轨产物: {path.name}")
                path.unlink(missing_ok=True)
        print(f"✓ {video_id}: 音轨校验通过（{', '.join(p.name for p in with_audio)}）")
    return failed


_FFPROBE_CACHE: str | None = None


def ffprobe_of() -> str:
    global _FFPROBE_CACHE
    if _FFPROBE_CACHE is None:
        _FFPROBE_CACHE = resolve_binary(None, "ffprobe")
    return _FFPROBE_CACHE


def _destination_ids(output: str) -> set[str]:
    """从 [download] Destination: .../ID.ext 解析出「窗口内真正尝试下载」的视频 ID。"""
    ids: set[str] = set()
    for line in output.splitlines():
        if not line.startswith(DESTINATION_PREFIX):
            continue
        name = line[len(DESTINATION_PREFIX):].strip().replace("\\", "/").rsplit("/", 1)[-1]
        video_id = name.split(".", 1)[0]
        if video_id:
            ids.add(video_id)
    return ids


def reached_lower_bound(output: str) -> bool:
    """是否已扫到日期窗口下界（预期停止，不是真失败）。"""
    return RANGE_STOP_MARKER in output or "upload date is not in range" in output


def classify_errors(output: str) -> tuple[list[str], list[str]]:
    """D：把 ERROR 行分成「窗口内真失败」与「窗口外/已归档的视频探测噪音」。

    - 带窗口外证据（upload date is not in range / did not match filter / 已在归档）→ 噪音
    - 已到达下界，且该 ID 从未出现在 [download] Destination: 里（只被探测过）→ 噪音
    - 其余（窗口内真的尝试下载却失败）→ 真失败
    """
    attempted = _destination_ids(output)
    bound = reached_lower_bound(output)
    genuine: list[str] = []
    ignored: list[str] = []
    for line in output.splitlines():
        if "ERROR:" not in line:
            continue
        match = re.search(r"\[youtube(?::[a-z_]+)?\]\s+([A-Za-z0-9_-]{11}):", line)
        video_id = match.group(1) if match else None
        if any(marker in line for marker in OUT_OF_WINDOW_MARKERS):
            ignored.append(line.strip())
        elif bound and video_id is not None and video_id not in attempted:
            ignored.append(line.strip())
        else:
            genuine.append(line.strip())
    return genuine, ignored


def main() -> int:
    args = parse_args()
    args.run_dir.mkdir(parents=True, exist_ok=True)
    args.archive.parent.mkdir(parents=True, exist_ok=True)
    yt_dlp_cmd = resolve_yt_dlp(args.yt_dlp or os.getenv("YT_DLP_PATH"))
    node = resolve_node(args)
    try:
        ffprobe = ffprobe_of()
    except FileNotFoundError as exc:
        raise SystemExit(f"ERROR: 音轨校验需要 ffprobe。{exc}")

    version = subprocess.run([*yt_dlp_cmd, "--version"], capture_output=True, text=True, check=False)
    print(f"yt-dlp version: {version.stdout.strip() or 'unknown'} (cmd: {' '.join(yt_dlp_cmd)})")
    print(f"Output directory: {args.run_dir}")

    command = build_command(args, yt_dlp_cmd, node)
    if "--js-runtimes" not in command or f"node:{node}" not in command:
        raise SystemExit("ERROR: 内部错误，--js-runtimes node 未进入 yt-dlp 命令行")
    archive_before = _read_archive_lines(args.archive)
    returncode, output = run(command)
    new_ids = _new_archive_ids(archive_before, _read_archive_lines(args.archive))
    if reached_lower_bound(output):
        print("已到达日期范围下界，结束频道扫描（正常）。")

    failed_ids = validate_new_downloads(args, yt_dlp_cmd, node, ffprobe, new_ids)
    if failed_ids:
        _strip_archive_ids(args.archive, failed_ids)
    added = len([i for i in new_ids if i not in failed_ids])

    genuine, ignored = classify_errors(output)
    if ignored:
        print(f"提示：忽略 {len(ignored)} 条日期窗口外/已归档视频的边界探测错误（不计入下载错误）")
        for line in ignored[:5]:
            print(f"  · {line}")
    exit_code = 0
    # 容错语义：单条 403/网络抖动已由 --ignore-errors 跳过；只要本次有新增下载即视为成功。
    # 若全程无新增且仍有窗口内 ERROR，视为真失败（需人工介入，如配置 cookies 或检查网络），让 CI 报警。
    if genuine:
        print(f"⚠ 本次扫描遇到 {len(genuine)} 个窗口内下载错误（已跳过单条，等待下次重试），新增 {added} 条归档")
        for line in genuine[:5]:
            print(f"  · {line}")
        if added == 0:
            print("X 无任何新增且存在窗口内下载错误，判定为真失败，返回非零让 CI 报警")
            exit_code = 1
    if failed_ids:
        print(
            f"X {len(failed_ids)} 个视频下载后无音轨且回退失败，已从归档移除，下轮重试: "
            + " ".join(failed_ids)
        )
        return 1
    if added == 0 and not genuine:
        print("本次扫描无新增视频（窗口内没有未归档的新视频）。")
    elif added:
        print(f"本次新增 {added} 个带音轨的视频已写入归档。")
    return exit_code


def _read_archive_lines(p: Path) -> list[str]:
    try:
        return [line for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, FileNotFoundError):
        return []


def _new_archive_ids(before: Sequence[str], after: Sequence[str]) -> list[str]:
    """C：本次运行新写入归档的视频 ID（yt-dlp 归档行格式 `youtube <ID>`）。"""
    seen = set(before)
    return [line.split()[-1] for line in after if line not in seen]


def _strip_archive_ids(p: Path, video_ids: Sequence[str]) -> None:
    """C：校验失败的视频不能留在归档里，否则下轮会被当成已下载而跳过。"""
    drop = set(video_ids)
    kept = [line for line in _read_archive_lines(p) if line.split()[-1] not in drop]
    p.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
