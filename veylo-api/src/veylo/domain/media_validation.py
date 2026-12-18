import json
import shutil
import subprocess
import tempfile
from functools import partial
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from veylo.core.sandbox import isolated

MAX_IMAGE_BYTES = 25 * 1024 * 1024  # 25 MiB
MAX_IMAGE_PIXELS = 25_000_000  # 25 MP
MAX_VIDEO_BYTES = 100 * 1024 * 1024  # 100 MiB
MAX_VIDEO_PIXELS = 33_177_600  # 8K (7680x4320)

_ALLOWED_IMAGE_FORMATS: dict[str, tuple[str, str]] = {
    "PNG": ("image/png", "png"),
    "JPEG": ("image/jpeg", "jpg"),
    "WEBP": ("image/webp", "webp"),
}


def validate_image_bytes(
    raw: bytes,
    *,
    max_bytes: int = MAX_IMAGE_BYTES,
    max_pixels: int = MAX_IMAGE_PIXELS,
) -> tuple[str, str]:
    """Decode-validate raster image bytes strictly in-memory without external resource access.

    Returns (mime_type, file_ext) on success; raises ValueError on invalid/corrupt/oversized media.
    """
    if not raw:
        raise ValueError("图像内容为空")
    if len(raw) > max_bytes:
        raise ValueError(f"图像体积超出限制 ({len(raw)} > {max_bytes} bytes)")

    try:
        with Image.open(BytesIO(raw)) as im:
            fmt = (im.format or "").upper()
            if fmt not in _ALLOWED_IMAGE_FORMATS:
                raise ValueError(f"不支持或无效的图像格式: {fmt or 'unknown'}")
            width, height = im.size
            if width <= 0 or height <= 0 or width * height > max_pixels:
                raise ValueError(f"图像分辨率无效或超出限制: {width}x{height}")
            im.verify()

        # Re-open and decode pixel payload to catch truncated or corrupted image bodies
        with Image.open(BytesIO(raw)) as im_decode:
            im_decode.load()
    except ValueError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError(f"图像解码校验失败: {exc}") from exc

    return _ALLOWED_IMAGE_FORMATS[fmt]


def validate_video_mp4_bytes(
    raw: bytes,
    *,
    max_bytes: int = MAX_VIDEO_BYTES,
    max_pixels: int = MAX_VIDEO_PIXELS,
    timeout_sec: int = 10,
    sandbox: bool = False,
) -> None:
    """Decode-validate MP4 video bytes using local ffmpeg/ffprobe with strict protocol, thread, and time limits.

    Never reads external/network resources (-protocol_whitelist file). Raises ValueError on invalid media.
    """
    if not raw or len(raw) < 32:
        raise ValueError("回调未提供有效视频媒体内容，拒绝归档与扣费")
    if len(raw) > max_bytes:
        raise ValueError(f"视频媒体体积超出限制 ({len(raw)} > {max_bytes} bytes)")
    if b"ftyp" not in raw[:32]:
        raise ValueError("回调媒体不符合 MP4 容器格式（缺少 ftyp 头），拒绝归档与扣费")

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError("媒体解码校验引擎 ffmpeg 不可用，拒绝归档与扣费")

    with tempfile.TemporaryDirectory(prefix="veylo_video_val_") as tmp_dir:
        execute = partial(isolated, tmp_dir) if sandbox else subprocess.run
        in_path = Path(tmp_dir) / "input.mp4"
        in_path.write_bytes(raw)

        ffprobe = shutil.which("ffprobe")
        if ffprobe:
            try:
                probe = execute(
                    [
                        ffprobe,
                        "-v",
                        "error",
                        "-protocol_whitelist",
                        "file",
                        "-select_streams",
                        "v:0",
                        "-show_entries",
                        "format=format_name:stream=codec_type,codec_name,width,height",
                        "-of",
                        "json",
                        str(in_path),
                    ],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
            except subprocess.TimeoutExpired as exc:
                raise ValueError("视频媒体元数据校验超时，拒绝归档与扣费") from exc

            if probe.returncode != 0:
                raise ValueError("视频媒体无法被 ffprobe 解析，拒绝归档与扣费")
            try:
                info = json.loads(probe.stdout or "{}")
            except json.JSONDecodeError as exc:
                raise ValueError("视频媒体探针输出无效，拒绝归档与扣费") from exc

            fmt_name = str((info.get("format") or {}).get("format_name") or "").lower()
            if "mp4" not in fmt_name and "mov" not in fmt_name:
                raise ValueError(f"视频容器类型不匹配 ({fmt_name or 'unknown'})，拒绝归档与扣费")

            streams = info.get("streams") or []
            if not streams or streams[0].get("codec_type") != "video":
                raise ValueError("视频媒体不含有效视频流，拒绝归档与扣费")
            width = int(streams[0].get("width") or 0)
            height = int(streams[0].get("height") or 0)
            if width <= 0 or height <= 0 or width * height > max_pixels:
                raise ValueError(f"视频分辨率无效或超出限制: {width}x{height}")

        try:
            decode = execute(
                [
                    ffmpeg,
                    "-nostdin",
                    "-hide_banner",
                    "-progress",
                    "pipe:1",
                    "-v",
                    "error",
                    "-err_detect",
                    "explode",
                    "-xerror",
                    "-protocol_whitelist",
                    "file",
                    "-threads",
                    "1",
                    "-i",
                    str(in_path),
                    "-map",
                    "0:v:0",
                    "-f",
                    "null",
                    "-",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("视频媒体解码校验超时，拒绝归档与扣费") from exc

        if decode.returncode != 0:
            raise ValueError("视频媒体实际解码失败（文件可能损坏或截断），拒绝归档与扣费")

        decoded_frames = 0
        for line in (decode.stdout or "").splitlines():
            if line.startswith("frame="):
                raw_val = line.split("=", 1)[1].strip()
                if raw_val.isdigit():
                    decoded_frames = max(decoded_frames, int(raw_val))
        if decoded_frames < 1:
            raise ValueError("视频媒体未解码出有效视频帧，拒绝归档与扣费")
