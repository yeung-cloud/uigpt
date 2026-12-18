"""Constrain public media executables to a private work directory and read-only runtime."""
from pathlib import Path
import shutil
import subprocess
import tempfile


def available(tool):
    binaries = ("ffmpeg", "ffprobe") if tool == "video" else ("sculta",)
    return all(shutil.which(name) for name in ("bwrap", "prlimit", *binaries))


def isolated(directory, command, *, timeout, input=None, **kwargs):
    binary = Path(command[0]).resolve()
    if binary.name not in {"ffmpeg", "ffprobe", "sculta"} or not all(
            shutil.which(name) for name in ("bwrap", "prlimit")):
        raise RuntimeError("当前环境不支持隔离执行")
    root = str(Path(directory).resolve())
    args = [shutil.which("prlimit"), "--as=2147483648", "--cpu=60", "--fsize=67108864",
            "--nofile=128", "--nproc=128", "--", shutil.which("bwrap"), "--unshare-all",
            "--new-session", "--die-with-parent", "--cap-drop", "ALL", "--clearenv",
            "--setenv", "HOME", root, "--setenv", "TMPDIR", root, "--dev", "/dev",
            "--ro-bind", "/usr/lib", "/usr/lib", "--symlink", "usr/lib", "/lib",
            "--ro-bind-try", "/lib64", "/lib64", "--ro-bind", str(binary), "/engine",
            "--bind", root, root, "--chdir", root, "--", "/engine", *command[1:]]
    # Never expose inherited environment or unbounded engine output.
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(args, timeout=timeout, env={}, input=input, text=True,
                                    stdin=subprocess.DEVNULL if input is None else None,
                                    stdout=output, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError("隔离运行失败或超时") from None
        if result.returncode:
            raise RuntimeError("隔离环境不可用或素材处理失败")
        output.seek(0)
        result.stdout = output.read(65536).decode(errors="replace")
        result.stderr = ""
        return result


def read_output(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 67108864:
        raise RuntimeError("无效的隔离输出")
    return path.read_bytes()
