from abc import ABC, abstractmethod
from pathlib import Path


class ObjectStorage(ABC):
    provider_name: str = "abstract"

    @abstractmethod
    def put_bytes(self, object_key: str, data: bytes) -> str:
        """Persist bytes under object_key and return canonical object_key."""

    @abstractmethod
    def get_bytes(self, object_key: str) -> bytes:
        """Read bytes for object_key."""

    @abstractmethod
    def exists(self, object_key: str) -> bool:
        """Check whether object_key exists."""


class LocalObjectStorage(ObjectStorage):
    """Isolated local filesystem storage with path traversal protection."""

    provider_name = "local"

    def __init__(self, root_dir: str | Path) -> None:
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve_safe(self, object_key: str) -> Path:
        normalized = object_key.lstrip("/").replace("\\", "/")
        if ".." in Path(normalized).parts:
            raise ValueError("非法对象路径：禁止路径穿越")
        target = (self.root / normalized).resolve()
        if self.root not in target.parents:
            raise ValueError("非法对象路径：超出隔离根目录")
        return target

    def put_bytes(self, object_key: str, data: bytes) -> str:
        target = self._resolve_safe(object_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return object_key.lstrip("/")

    def get_bytes(self, object_key: str) -> bytes:
        target = self._resolve_safe(object_key)
        if not target.is_file():
            raise FileNotFoundError(f"对象不存在: {object_key}")
        return target.read_bytes()

    def exists(self, object_key: str) -> bool:
        try:
            return self._resolve_safe(object_key).is_file()
        except ValueError:
            return False
