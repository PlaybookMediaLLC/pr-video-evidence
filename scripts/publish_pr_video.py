#!/usr/bin/env python3
"""Publish narrated PR verification videos to PlaybookMediaLLC/pr-video-evidence.

Creates a self-contained GitHub Pages player directory:
  <repo>/pr-<number>-<short_sha>/
    - evidence.mp4     (full H.264/AAC narrated recording)
    - preview.webp     (animated inline preview for GitHub PR descriptions)
    - captions.vtt     (synchronized WebVTT captions, when provided)
    - index.html       (HTML5 <video controls> player with clickable chapters)

Prints JSON with player_url, mp4_url, preview_webp_url, and markdown_embed.
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import shutil
import subprocess
import sys


PAGES_BASE = "https://playbookmediallc.github.io/pr-video-evidence"
RAW_BASE = "https://raw.githubusercontent.com/PlaybookMediaLLC/pr-video-evidence/main"
REPO_ROOT = Path(__file__).resolve().parents[1]


def _parse_mm_ss(ts: str) -> int:
    parts = ts.strip().split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    except ValueError:
        pass
    return 0


def _generate_preview_webp(mp4_path: Path, out_webp: Path) -> None:
    """Create a lightweight looping animated WebP preview across the video."""
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    duration = max(4.0, float(probe.stdout.strip() or "10"))
    # Sample up to 6 even 1.8s slices across the clip
    segments = 6 if duration >= 18.0 else max(1, int(duration // 3))
    slice_len = min(1.8, duration / max(segments, 1))
    filters = []
    concat_inputs = []
    for i in range(segments):
        start = round((duration * (i + 0.15)) / segments, 2)
        start = min(start, max(0.0, duration - slice_len))
        filters.append(f"[0:v]trim=start={start}:duration={slice_len},setpts=PTS-STARTPTS[v{i}]")
        concat_inputs.append(f"[v{i}]")
    fc = "; ".join(filters) + f"; {''.join(concat_inputs)}concat=n={segments}:v=1:a=0,fps=8,scale=960:-2:flags=lanczos[out]"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(mp4_path),
            "-filter_complex",
            fc,
            "-map",
            "[out]",
            "-c:v",
            "libwebp_anim",
            "-lossless",
            "0",
            "-compression_level",
            "4",
            "-q:v",
            "72",
            "-loop",
            "0",
            str(out_webp),
        ],
        check=True,
        capture_output=True,
    )


def _render_player_html(
    *,
    repo_full: str,
    pr_number: int,
    commit_sha: str,
    title: str,
    has_vtt: bool,
    criteria: list[dict],
) -> str:
    pr_url = f"https://github.com/{repo_full}/pull/{pr_number}"
    short_sha = commit_sha[:8]
    track_tag = (
        '      <track kind="captions" src="./captions.vtt" srclang="en" label="English" default>'
        if has_vtt
        else ""
    )
    chapter_rows = []
    for item in criteria:
        ts = str(item.get("timestamp", "00:00"))
        sec = _parse_mm_ss(ts)
        crit = html.escape(str(item.get("criterion", "")))
        passed = bool(item.get("passed", True))
        badge = '<span class="badge ok">PASSED</span>' if passed else '<span class="badge err">FAILED</span>'
        chapter_rows.append(
            f'<li><button class="chap" onclick="seekTo({sec})"><code>{html.escape(ts)}</code> '
            f'<span class="chap-text">{crit}</span> {badge}</button></li>'
        )
    chapters_html = (
        f'<section class="chapters"><h2>Demonstrated Acceptance Criteria (click timestamp to jump)</h2><ul>{"".join(chapter_rows)}</ul></section>'
        if chapter_rows
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)} · PR #{pr_number} Video Evidence</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 28px 24px 64px;
      background: #0b0e14; color: #f1f5f9;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif;
    }}
    .wrap {{ max-width: 1180px; margin: 0 auto; }}
    header {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 12px; margin-bottom: 18px; padding-bottom: 14px; border-bottom: 1px solid #1e293b;
    }}
    h1 {{ margin: 0; font-size: 22px; letter-spacing: -0.02em; }}
    .meta {{ color: #94a3b8; font-size: 13.5px; margin-top: 4px; }}
    .actions {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .btn {{
      display: inline-flex; align-items: center; gap: 6px;
      padding: 8px 14px; border-radius: 8px; font-size: 13.5px; font-weight: 600;
      text-decoration: none; color: #f8fafc; background: #1e293b; border: 1px solid #334155;
    }}
    .btn:hover {{ background: #293548; }}
    .btn.primary {{ background: #2d4ed8; border-color: #60a5fa; }}
    .btn.primary:hover {{ background: #1d4ed8; }}
    .player-card {{
      background: #05070b; border: 1px solid #233046; border-radius: 14px;
      overflow: hidden; box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);
    }}
    video {{ width: 100%; display: block; max-height: 76vh; background: #000; }}
    .chapters {{
      margin-top: 22px; background: #121826; border: 1px solid #233046;
      border-radius: 14px; padding: 18px 20px;
    }}
    .chapters h2 {{ margin: 0 0 12px; font-size: 15px; color: #cbd5e1; }}
    .chapters ul {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }}
    .chap {{
      width: 100%; display: flex; align-items: center; gap: 12px; text-align: left;
      padding: 10px 12px; border-radius: 9px; border: 1px solid #1f2b3e;
      background: #0f1522; color: #e2e8f0; cursor: pointer; font-size: 13.5px;
    }}
    .chap:hover {{ background: #172033; border-color: #3b82f6; }}
    .chap code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      color: #60a5fa; font-weight: 700; flex: none;
    }}
    .chap-text {{ flex: 1; }}
    .badge {{
      font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px;
      border: 1px solid currentColor; flex: none;
    }}
    .ok {{ color: #22c55e; }} .err {{ color: #ef4444; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>{html.escape(title)}</h1>
        <div class="meta">{html.escape(repo_full)} · PR #{pr_number} · Commit <code>{html.escape(short_sha)}</code></div>
      </div>
      <div class="actions">
        <a class="btn" href="{html.escape(pr_url)}">Back to PR #{pr_number}</a>
        <a class="btn primary" href="./evidence.mp4" download>Download MP4</a>
      </div>
    </header>
    <div class="player-card">
      <video id="pr-video" controls playsinline preload="metadata" poster="./preview.webp">
        <source src="./evidence.mp4" type="video/mp4">
{track_tag}
        Your browser does not support HTML5 video. <a href="./evidence.mp4">Download MP4</a>.
      </video>
    </div>
    {chapters_html}
  </div>
  <script>
    function seekTo(sec) {{
      const v = document.getElementById('pr-video');
      if (!v) return;
      v.currentTime = sec;
      v.play().catch(() => {{}});
    }}
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish PR verification video to PlaybookMediaLLC/pr-video-evidence")
    parser.add_argument("--repo-name", required=True, help="Short repo name, e.g. textream")
    parser.add_argument("--repo-full", default=None, help="Full owner/repo, default PlaybookMediaLLC/<repo-name>")
    parser.add_argument("--pr-number", type=int, required=True)
    parser.add_argument("--commit", required=True, help="Commit SHA")
    parser.add_argument("--title", required=True, help="Human-readable PR title")
    parser.add_argument("--mp4", required=True, help="Path to rendered H.264/AAC MP4")
    parser.add_argument("--vtt", default=None, help="Optional WebVTT captions file")
    parser.add_argument("--preview-webp", default=None, help="Optional pre-generated animated WebP preview")
    parser.add_argument("--manifest", default=None, help="Optional manifest.json for acceptance criteria chapters")
    parser.add_argument("--push", action="store_true", help="Commit and push to PlaybookMediaLLC/pr-video-evidence")
    args = parser.parse_args()

    repo_full = args.repo_full or f"PlaybookMediaLLC/{args.repo_name}"
    short_sha = args.commit[:8]
    rel_dir = Path(args.repo_name) / f"pr-{args.pr_number}-{short_sha}"
    target_dir = REPO_ROOT / rel_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    mp4_dst = target_dir / "evidence.mp4"
    shutil.copy2(Path(args.mp4).resolve(), mp4_dst)

    webp_dst = target_dir / "preview.webp"
    if args.preview_webp:
        shutil.copy2(Path(args.preview_webp).resolve(), webp_dst)
    else:
        _generate_preview_webp(mp4_dst, webp_dst)

    has_vtt = False
    if args.vtt and Path(args.vtt).is_file():
        shutil.copy2(Path(args.vtt).resolve(), target_dir / "captions.vtt")
        has_vtt = True

    criteria: list[dict] = []
    if args.manifest and Path(args.manifest).is_file():
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        criteria = manifest.get("acceptance_criteria") or []

    index_html = _render_player_html(
        repo_full=repo_full,
        pr_number=args.pr_number,
        commit_sha=args.commit,
        title=args.title,
        has_vtt=has_vtt,
        criteria=criteria,
    )
    (target_dir / "index.html").write_text(index_html, encoding="utf-8")

    if args.push:
        subprocess.run(["git", "add", ".nojekyll", "index.html", "scripts/publish_pr_video.py", str(rel_dir)], cwd=str(REPO_ROOT), check=True)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(REPO_ROOT))
        if diff.returncode != 0:
            subprocess.run(
                ["git", "commit", "-m", f"chore(evidence): publish {args.repo_name} PR #{args.pr_number} ({short_sha})"],
                cwd=str(REPO_ROOT),
                check=True,
            )
            subprocess.run(["git", "push", "origin", "main"], cwd=str(REPO_ROOT), check=True)

    player_url = f"{PAGES_BASE}/{rel_dir.as_posix()}/"
    mp4_url = f"{PAGES_BASE}/{rel_dir.as_posix()}/evidence.mp4"
    preview_url = f"{RAW_BASE}/{rel_dir.as_posix()}/preview.webp"
    embed = (
        f"[![Watch Narrated PR #{args.pr_number} Verification Video (1080p · Kokoro TTS)]({preview_url})]({player_url})\n\n"
        f"> **Watch full narrated video with audio & captions:** [Play in Browser (HTML5 Player)]({player_url}) · [Direct MP4]({mp4_url})"
    )

    print(
        json.dumps(
            {
                "player_url": player_url,
                "mp4_url": mp4_url,
                "preview_webp_url": preview_url,
                "markdown_embed": embed,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
