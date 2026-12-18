import re

from veylo.core.storage import CosStorage
from veylo.domain.commerce import cipher


def production_store(cfg):
    required = [cfg.cos_id, cfg.cos_key, cfg.mail_user, cfg.mail_password]
    if (not all(required) or cfg.target not in ("local", "tencent-cloud")
            or cfg.storage_provider != "cos" or not cfg.database_url.startswith("postgresql+asyncpg://")
            or not re.fullmatch(r"[a-z0-9-]+", cfg.cos_region)
            or not re.fullmatch(r"[a-z0-9-]+-[0-9]+", cfg.cos_bucket)
            or cfg.mail_port not in (465, 587) or not re.fullmatch(r"[a-zA-Z0-9.-]+", cfg.mail_host)
            or any(not re.fullmatch(r"[a-zA-Z0-9._+%-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", e)
                   for e in (cfg.admin_email, cfg.mail_from))):
        raise RuntimeError("公开部署缺少目标、数据库、COS、管理员或邮件配置")
    try:
        cipher(cfg)
    except Exception:
        raise RuntimeError("未配置有效的独立主密钥") from None
    return CosStorage(cfg)
