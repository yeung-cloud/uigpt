"""Offline consistency checks. Never build an image, read env, or call Miren."""
import runpy
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGETS = ("local", "tencent-cloud")
SECRETS = {"VEYLO_" + key for key in (
    "JWT_SECRET", "ADMIN_EMAIL", "MASTER_KEY", "DATABASE_URL", "COS_REGION",
    "COS_BUCKET", "COS_ID", "COS_KEY", "MAIL_HOST", "MAIL_USER", "MAIL_FROM",
    "MAIL_PASSWORD",
)} | {"FORWARDED_ALLOW_IPS"}


def manifest(target, name="app"):
    return tomllib.loads((HERE / target / ".miren" / f"{name}.toml").read_text())


class TestDeploy(unittest.TestCase):
    def test_cluster_binding(self):
        for target in TARGETS:
            self.assertEqual(manifest(target, "deploy"), {"targets": [
                {"name": target, "cluster": target}]})
            app = manifest(target)
            self.assertEqual(app["name"], f"veylo-public-{target}")
            self.assertEqual(app["build"], {"dockerfile": "Dockerfile"})
            self.assertEqual(set(app), {"name", "build", "services"})
            web, api = (app["services"][role] for role in ("web", "api"))
            self.assertNotIn("env", web)
            self.assertEqual(web["port"], 8080)
            self.assertEqual(api["port_type"], "tcp")
            self.assertNotIn("node_port", api)
            self.assertEqual(api["concurrency"], {"mode": "fixed", "num_instances": 1})
            self.assertIn("--workers 1", api["command"])
            self.assertIn("veylo.api.app:app", api["command"])

    def test_secrets_only_on_api(self):
        for target in TARGETS:
            entries = manifest(target)["services"]["api"]["env"]
            expected = {"VEYLO_ENV": "production", "VEYLO_TARGET": target,
                        "VEYLO_STORAGE_PROVIDER": "cos", "VEYLO_MAIL_PORT": "465"}
            self.assertCountEqual(entries, [
                {"key": key, "value": value} for key, value in expected.items()
            ] + [{"key": key, "backend": "cluster", "ref": f"veylo-public-{target}/{key}"}
                 for key in SECRETS])

    def test_proxy(self):
        proxy = (HERE / "nginx.conf").read_text()
        for directive in ("listen 8080;", "location /api/", "api.app.miren:8090",
                          "proxy_buffering off;", "proxy_cache off;", "gzip off;",
                          "proxy_read_timeout 3600s;", "proxy_http_version 1.1;",
                          "if ($http_x_forwarded_proto != https)", "return 403;",
                          'proxy_set_header Connection "";', "access_log off;"):
            self.assertIn(directive, proxy)

    def test_context_whitelist(self):
        files = runpy.run_path(str(HERE / "prepare.py"))["files"]
        for target in TARGETS:
            entries = list(files(target))
            self.assertTrue(all(src.is_file() and src.resolve() == src for src, _ in entries))
            paths = {str(path) for _, path in entries}
            self.assertIn("veylo-api/src/veylo/api/app.py", paths)
            self.assertIn("veylo-web/src/main.tsx", paths)
            self.assertFalse(any(p.startswith(("/", "..")) or ".env" in p or "local_storage" in p
                                 or ".venv" in p or "node_modules" in p for p in paths))
            self.assertEqual({str(src.parent) for src, path in entries if ".miren" in path.parts},
                             {str(HERE / target / ".miren")})
        with self.assertRaises(ValueError):
            list(files("default"))

    def test_start_guard(self):
        guard = (HERE / "api.sh").read_text()
        for target in TARGETS:
            command = manifest(target)["services"]["api"]["command"]
            self.assertTrue(command.startswith(f"/bin/sh /opt/veylo/api.sh {target} uvicorn "))
        self.assertIn('"${VEYLO_ENV:-}" = production', guard)
        self.assertIn('"${VEYLO_TARGET:-}" = "$1"', guard)
        self.assertIn("FORWARDED_ALLOW_IPS", guard)
        self.assertIn('exec "$@"', guard)

    def test_runtime(self):
        dockerfile = (HERE / "Dockerfile").read_text()
        for token in ("USER 10001:10001", "HEALTHCHECK", "/api/v1/health",
                      "bubblewrap", "ffmpeg", "util-linux", "npm ci"):
            self.assertIn(token, dockerfile)
        self.assertNotRegex(dockerfile, r"npx|privileged|COPY \. |\.env|SECRET|DATABASE_URL")


if __name__ == "__main__":
    unittest.main()
