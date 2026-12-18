import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from veylo.core.sandbox import isolated, read_output


@dataclass
class ScultaRealResult:
    glb_bytes: bytes
    preview_png_bytes: bytes | None
    engine_used: str
    stdout_summary: str


def run_real_sculta_eval(
    *,
    script: str,
    unit: str = "mm",
    timeout_sec: int = 45,
    sandbox: bool = False,
) -> ScultaRealResult:
    """Execute the REAL Sculta Rust/WASM 3D modeling engine via native `sculta` or `npx -y sculta-3d`.

    Never falls back to a fake hardcoded cube; raises RuntimeError if Sculta is unavailable or fails strict validation.
    """
    sculta_bin = shutil.which("sculta")
    npx_bin = None if sandbox else shutil.which("npx")
    if not sculta_bin and not npx_bin:
        raise RuntimeError("未找到本机 sculta 或 npx，无法执行真实 Sculta 3D 建模。")

    with tempfile.TemporaryDirectory(prefix="veylo_sculta_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        out_glb = tmp_path / "model.glb"
        out_png = tmp_path / "preview.png"

        base_cmd = [sculta_bin] if sculta_bin else [npx_bin, "-y", "sculta-3d"]
        cmd = [
            *base_cmd,
            "eval",
            "--strict",
            "--scene",
            "--unit",
            unit,
            "--out",
            str(out_glb),
            "--render",
            str(out_png),
        ]
        if sandbox and (not sculta_bin or unit not in ("mm", "cm", "m", "in") or len(script) > 50000):
            raise RuntimeError("建模引擎、单位或输入不可用")
        proc = isolated(tmp_path, cmd, input=script, timeout=timeout_sec) if sandbox else subprocess.run(
            cmd,
            input=script,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if proc.returncode != 0 or not out_glb.is_file():
            err_msg = (proc.stderr or proc.stdout or "unknown error").strip()
            raise RuntimeError(f"Sculta 严格建模执行失败: {err_msg[-400:]}")

        glb_bytes = read_output(out_glb)
        png_bytes = read_output(out_png) if out_png.is_file() else None

    return ScultaRealResult(
        glb_bytes=glb_bytes,
        preview_png_bytes=png_bytes,
        engine_used="sculta-native-cli" if sculta_bin else "sculta-3d-wasm-cli",
        stdout_summary="已完成隔离建模" if sandbox else (proc.stdout or "").strip()[:1000],
    )


@dataclass
class VideoCompositionResult:
    mp4_bytes: bytes
    engine_used: str
    duration_sec: float
    shot_count: int
    source_html: str | None = None


def _compose_real_shots_with_ffmpeg(
    *,
    sandbox: bool = False,
    shot_media: list[tuple[bytes, str, int]],
    title: str,
) -> VideoCompositionResult:
    """Compose REAL user-selected shot images/videos into a playable H.264/AAC MP4.

    Every shot's real media bytes are decoded, scaled to 640x360, concatenated in exact
    storyboard order, and verified to produce a non-empty MP4. Never generates fake solid-color placeholders.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("本机未安装 ffmpeg，无法合成视频成片。")
    if not shot_media:
        raise ValueError("至少需要 1 个真实选定的镜头素材才能合成成片。")

    with tempfile.TemporaryDirectory(prefix="veylo_compose_") as tmp_dir:
        tmp = Path(tmp_dir)
        segment_paths: list[Path] = []
        total_dur = 0

        for idx, (raw_bytes, mime_type, dur_sec) in enumerate(shot_media):
            d = max(1, int(dur_sec))
            total_dur += d
            seg_out = tmp / f"seg_{idx}.mp4"

            if mime_type.startswith("image/"):
                ext = ".png" if "png" in mime_type else ".jpg"
                in_img = tmp / f"in_{idx}{ext}"
                in_img.write_bytes(raw_bytes)
                cmd = [
                    ffmpeg,
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    str(in_img),
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=channel_layout=stereo:sample_rate=44100:d={d}",
                    "-t",
                    str(d),
                    "-vf",
                    "scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2",
                    "-c:v",
                    "libx264",
                    "-r",
                    "24",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-shortest",
                    str(seg_out),
                ]
            else:
                in_vid = tmp / f"in_{idx}.mp4"
                in_vid.write_bytes(raw_bytes)
                cmd = [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(in_vid),
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=channel_layout=stereo:sample_rate=44100:d={d}",
                    "-t",
                    str(d),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-vf",
                    "scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2",
                    "-c:v",
                    "libx264",
                    "-r",
                    "24",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-shortest",
                    str(seg_out),
                ]

            if sandbox:
                cmd[1:1] = ["-nostdin", "-v", "error", "-protocol_whitelist", "file",
                            "-format_whitelist", "image2,png_pipe,jpeg_pipe,webp_pipe,mov", "-threads", "1"]
                cmd[-1:-1] = ["-threads", "2"]
            proc = isolated(tmp, cmd, timeout=45) if sandbox else subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            if proc.returncode != 0 or not seg_out.is_file():
                raise RuntimeError(f"镜头 {idx + 1} 转码失败: {proc.stderr[-300:]}")
            segment_paths.append(seg_out)

        concat_list = tmp / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in segment_paths),
            encoding="utf-8",
        )
        final_out = tmp / "final.mp4"
        concat_cmd = [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            "-metadata",
            f"title={title}",
            str(final_out),
        ]
        if sandbox:
            concat_cmd[1:1] = ["-nostdin", "-protocol_whitelist", "file", "-threads", "1"]
            concat_cmd[-1:-1] = ["-threads", "2"]
        proc = isolated(tmp, concat_cmd, timeout=60) if sandbox else subprocess.run(concat_cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not final_out.is_file():
            raise RuntimeError(f"多镜头拼接失败: {proc.stderr[-300:]}")

        if sandbox:
            probe = isolated(tmp, [shutil.which("ffprobe"), "-v", "error", "-show_entries",
                "format=duration", "-of", "csv=p=0", str(final_out)], timeout=10)
            actual = float(probe.stdout.strip())
            if not 0 < actual <= total_dur + 1:
                raise RuntimeError("成片时长无效")
            total_dur = actual
        return VideoCompositionResult(
            mp4_bytes=read_output(final_out),
            engine_used="ffmpeg-real-shot-composer",
            duration_sec=float(total_dur),
            shot_count=len(shot_media),
        )


def render_real_hyperframes_project(
    *,
    shot_media: list[tuple[bytes, str, int]],
    title: str,
    subtitle: str = "",
) -> VideoCompositionResult:
    """Render a real video composition using local HyperFrames CLI when available,
    building an editable HTML composition from real user-selected shot assets;
    if HyperFrames headless browser render is unavailable in sandbox, uses real shot-asset FFmpeg composition
    and truthfully reports the exact engine used.
    """
    hf_bin = shutil.which("hyperframes") or (
        "/home/yang/.local/bin/hyperframes"
        if Path("/home/yang/.local/bin/hyperframes").is_file()
        else None
    )

    if hf_bin and shot_media and all(m.startswith("image/") for _, m, _ in shot_media):
        with tempfile.TemporaryDirectory(prefix="veylo_hf_proj_") as tmp_dir:
            proj_dir = Path(tmp_dir)
            total_sec = sum(max(1, d) for _, _, d in shot_media)
            slides_html = []
            offset = 0
            for idx, (raw_bytes, mime_type, dur) in enumerate(shot_media):
                d = max(1, int(dur))
                ext = ".png" if "png" in mime_type else ".jpg"
                fname = f"shot_{idx}{ext}"
                (proj_dir / fname).write_bytes(raw_bytes)
                slides_html.append(
                    f'<div class="shot" data-start="{offset}" data-duration="{d}" '
                    f'style="position:absolute;inset:0;">'
                    f'<img src="{fname}" style="width:100%;height:100%;object-fit:cover;display:block;" />'
                    f'</div>'
                )
                offset += d

            html_doc = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8"/>
<style>html,body{{margin:0;width:640px;height:360px;overflow:hidden;background:#000;}}</style>
</head>
<body>
<div id="composition" data-composition-id="veylo" data-start="0" data-duration="{total_sec}" data-width="640" data-height="360" data-fps="24" style="position:relative;width:640px;height:360px;">
{''.join(slides_html)}
<div style="position:absolute;bottom:16px;left:0;right:0;text-align:center;color:#fff;font:600 18px sans-serif;text-shadow:0 1px 4px #000;">{subtitle or title}</div>
</div>
</body>
</html>"""
            (proj_dir / "index.html").write_text(html_doc, encoding="utf-8")
            out_mp4 = proj_dir / "render.mp4"
            proc = subprocess.run(
                [hf_bin, "render", str(proj_dir), "-o", str(out_mp4)],
                capture_output=True,
                text=True,
                timeout=90,
            )
            if proc.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 1024:
                return VideoCompositionResult(
                    mp4_bytes=out_mp4.read_bytes(),
                    engine_used="hyperframes-cli",
                    duration_sec=float(total_sec),
                    shot_count=len(shot_media),
                    source_html=html_doc,
                )

    return _compose_real_shots_with_ffmpeg(shot_media=shot_media, title=title)
