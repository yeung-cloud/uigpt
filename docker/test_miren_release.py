"""Offline tests for the UIGPT release entry point. No cluster or credentials required."""

import contextlib
import getpass
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("miren_release", Path(__file__).with_name("miren-release.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        refs = {
            entry["ref"]
            for directory in release.APPS
            for entry in release.app_config(directory)["env"]
            if entry.get("backend") == "cluster"
        }
        frontend = "uigpt-frontend"
        backend = "uigpt-backend"
        self.state = {
            ("version", "--server"): {"cli": {"version": "v0.18.0"}, "server": {"version": "v0.18.0", "ready": True}},
            ("app", "list"): [{"name": frontend}, {"name": backend}],
            ("secret", "list"): [
                {"path": ref, "versions": [{"current": True, "state": "enabled"}]} for ref in sorted(refs)
            ],
            ("addon", "list-available"): [
                {"name": "miren-mysql", "variants": ["shared", "small"]},
                {"name": "miren-valkey", "variants": ["small"]},
            ],
            ("addon", "list", "-a", frontend): None,
            ("addon", "list", "-a", backend): [
                {"name": "miren-mysql", "variant": "shared", "version": "8", "status": "active"},
                {"name": "miren-valkey", "variant": "small", "version": "8", "status": "active"},
            ],
            ("env", "list", "-a", frontend): [],
            ("env", "list", "-a", backend): [],
            ("route", "list"): [],
        }
        self.published = []
        self.fail_app = None
        self.cluster = "local"
        self.cli = self.enterContext(patch.object(release, "miren", side_effect=self.fake_miren))
        self.enterContext(patch.object(release, "secret_init_lock", side_effect=lambda cluster: contextlib.nullcontext()))

    def fake_miren(self, cluster, *command, metadata=False):
        self.assertEqual(cluster, self.cluster)
        if metadata:
            return self.state[command]
        if command[:2] in (("route", "set"), ("route", "timeout")):
            return
        if command[:2] == ("deploy", "-d"):
            if "--analyze" in command:
                return
            self.published.append(command[2])
            if command[2] == self.fail_app:
                raise subprocess.CalledProcessError(1, command)
            return
        self.fail(f"Unexpected write: {command}")

    def invoke(self, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["miren-release.py", *args]):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                release.main()
        return output.getvalue()

    def assert_secret_writes(self, run, values):
        expected = [
            (["miren", "secret", "set", "-C", self.cluster, path, "--value", "@/dev/stdin"], value)
            for path, value in values.items()
        ]
        self.assertCountEqual([(call.args[0], call.kwargs["input"]) for call in run.call_args_list], expected)

    def test_requires_exactly_one_explicit_cluster(self):
        for args in [("deploy",), ("-C", "local", "--cluster", "tencent-cloud", "deploy")]:
            with self.subTest(args=args), self.assertRaises(SystemExit) as error:
                self.invoke(*args)
            self.assertEqual(error.exception.code, 2)
        self.cli.assert_not_called()

    def test_missing_or_disabled_secret_blocks_publication(self):
        stored = self.state[("secret", "list")]
        ref = stored.pop()
        for entries in (stored, [*stored, {"path": ref["path"], "versions": [{"current": True, "state": "disabled"}]}]):
            with self.subTest(entries=len(entries)):
                self.state[("secret", "list")] = entries
                with self.assertRaisesRegex(ValueError, ref["path"]):
                    self.invoke("-C", "local", "deploy")
                self.assertEqual(self.published, [])

    def omit_secrets(self, *paths):
        entries = self.state[("secret", "list")]
        self.state[("secret", "list")] = [entry for entry in entries if entry["path"] not in paths]

    def mark_enabled(self, path):
        self.state[("secret", "list")].append({"path": path, "versions": [{"current": True, "state": "enabled"}]})

    def test_new_database_creates_independent_keys_and_prompts_for_provider_values(self):
        self.cluster = "tencent-cloud"
        providers = ("uigpt/apiyi", "uigpt/cos-id", "uigpt/cos-key", "uigpt/cos-bucket", "uigpt/cos-region")
        values = {path: ("offline-provider-value-" + str(i)).encode() for i, path in enumerate(providers)}
        self.omit_secrets("uigpt/jwt", "uigpt/model-key-master", *providers)
        rand = self.enterContext(patch.object(release.secrets, "token_urlsafe", side_effect=["offline-jwt", "offline-model"]))
        prompt = self.enterContext(patch.object(release, "prompt_secret", side_effect=values.__getitem__))
        self.enterContext(patch.object(sys.stdin, "isatty", return_value=True))
        run = self.enterContext(patch.object(release.subprocess, "run"))
        output = self.invoke("-C", self.cluster, "secrets", "--database-mode", "new")

        self.assertEqual(rand.call_count, 2)
        self.assertTrue(all(call.args[0] >= 32 for call in rand.call_args_list))
        self.assertCountEqual([c.args[0] for c in prompt.call_args_list], providers)
        values.update({"uigpt/jwt": b"offline-jwt", "uigpt/model-key-master": b"offline-model"})
        self.assert_secret_writes(run, values)
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)
            for value in values.values():
                self.assertNotIn(value.decode(), output)
                self.assertNotIn(value.decode(), repr(call.args))
                self.assertNotIn(value.decode(), repr(call.kwargs["env"]))

    def test_restore_preserves_original_model_key_and_generates_fresh_jwt(self):
        self.cluster = "tencent-cloud"
        self.omit_secrets("uigpt/jwt", "uigpt/model-key-master")
        original = b"offline-original-master"
        with (patch.object(release, "prompt_secret", return_value=original) as prompt,
              patch.object(release.secrets, "token_urlsafe", return_value="offline-new-jwt") as rand,
              patch.object(sys.stdin, "isatty", return_value=True),
              patch.object(release.subprocess, "run") as run):
            output = self.invoke("-C", self.cluster, "secrets", "--database-mode", "restore")
        prompt.assert_called_once_with("uigpt/model-key-master")
        rand.assert_called_once()
        self.assert_secret_writes(run, {"uigpt/model-key-master": original, "uigpt/jwt": b"offline-new-jwt"})
        self.assertNotIn(original.decode(), output)

    def test_absent_model_key_requires_database_mode_before_any_write(self):
        self.cluster = "tencent-cloud"
        self.omit_secrets("uigpt/jwt", "uigpt/model-key-master", "uigpt/backend-vhost")
        with patch.object(release.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                self.invoke("-C", self.cluster, "secrets")
            with self.assertRaises(SystemExit):
                self.invoke("-C", self.cluster, "secrets", "--generate-keys", "--database-mode", "restore")
            run.assert_not_called()

    def test_legacy_generate_keys_and_selected_jwt_work_without_a_terminal(self):
        self.cluster = "tencent-cloud"
        self.omit_secrets("uigpt/jwt", "uigpt/model-key-master", "uigpt/apiyi")
        with (patch.object(release.subprocess, "run") as run,
              patch.object(release.secrets, "token_urlsafe", return_value="offline-key"),
              patch.object(sys.stdin, "isatty", return_value=False)):
            self.invoke("-C", self.cluster, "secrets", "--only", "uigpt/jwt")
            self.assert_secret_writes(run, {"uigpt/jwt": b"offline-key"})
            run.reset_mock()
            self.invoke("-C", self.cluster, "secrets", "--only", "uigpt/model-key-master", "--generate-keys")
            self.assert_secret_writes(run, {"uigpt/model-key-master": b"offline-key"})

    def test_only_allows_declared_business_secret_paths(self):
        self.cluster = "tencent-cloud"
        with patch.object(release.subprocess, "run") as run:
            for path in ("uigpt/backend-ca", "uigpt/local-ingress-cert", "other/apiyi"):
                with self.subTest(path=path), self.assertRaises(SystemExit):
                    self.invoke("-C", self.cluster, "secrets", "--only", path)
            run.assert_not_called()
            self.cli.assert_not_called()

    def test_retry_skips_committed_writes_after_cli_failure(self):
        self.cluster = "tencent-cloud"
        self.omit_secrets("uigpt/jwt", "uigpt/apiyi", "uigpt/model-key-master")
        selected = ("-C", self.cluster, "secrets", "--only", "uigpt/jwt", "--only", "uigpt/apiyi")
        attempts = []
        first_pass = True

        def store(cmd, **kwargs):
            path = cmd[cmd.index("--value") - 1]
            attempts.append(path)
            if first_pass and len(attempts) == 2:
                raise subprocess.CalledProcessError(1, cmd)
            self.mark_enabled(path)

        with (patch.object(release.subprocess, "run", side_effect=store),
              patch.object(release.secrets, "token_urlsafe", return_value="offline-jwt"),
              patch.object(release, "prompt_secret", return_value=b"offline-provider"),
              patch.object(sys.stdin, "isatty", return_value=True)):
            with self.assertRaises((subprocess.CalledProcessError, RuntimeError, ValueError)):
                self.invoke(*selected)
            self.assertCountEqual(attempts, ["uigpt/jwt", "uigpt/apiyi"])
            missing = attempts[-1]
            first_pass = False
            attempts.clear()
            self.invoke(*selected)
            self.assertEqual(attempts, [missing])

    def test_rechecks_existence_after_interactive_input(self):
        self.cluster = "tencent-cloud"
        self.omit_secrets("uigpt/apiyi")

        def concurrent_creation(path):
            self.mark_enabled(path)
            return b"offline-ignored-input"

        with (patch.object(release, "prompt_secret", side_effect=concurrent_creation) as prompt,
              patch.object(sys.stdin, "isatty", return_value=True),
              patch.object(release.subprocess, "run") as run):
            output = self.invoke("-C", self.cluster, "secrets", "--only", "uigpt/apiyi")
            prompt.assert_called_once_with("uigpt/apiyi")
            run.assert_not_called()
            self.assertNotIn("offline-ignored-input", output)

    def test_terminal_that_cannot_hide_input_fails_before_reading_or_writing(self):
        self.cluster = "tencent-cloud"
        self.omit_secrets("uigpt/cos-key")

        def echoing_fallback(*args, **kwargs):
            warnings.warn("terminal echo enabled", getpass.GetPassWarning)
            self.fail("An unsafe terminal was allowed to read a value")

        with (patch.object(getpass, "getpass", side_effect=echoing_fallback),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch.object(release.subprocess, "run") as run):
            with self.assertRaises((ValueError, getpass.GetPassWarning)):
                self.invoke("-C", self.cluster, "secrets", "--only", "uigpt/cos-key")
            run.assert_not_called()

    def test_secret_status_checks_declared_metadata_only(self):
        self.cluster = "tencent-cloud"
        rows = self.state[("secret", "list")]
        with patch.object(release.subprocess, "run") as run:
            output = self.invoke("-C", self.cluster, "secret-status")
            for row in rows:
                self.assertIn(row["path"], output)
            self.omit_secrets("uigpt/apiyi")
            with self.assertRaises((ValueError, SystemExit)):
                self.invoke("-C", self.cluster, "secret-status")
            rows[0]["versions"][0]["state"] = "disabled"
            self.state[("secret", "list")] = rows
            with self.assertRaises((ValueError, SystemExit)):
                self.invoke("-C", self.cluster, "secret-status")
            run.assert_not_called()
            for call in self.cli.call_args_list:
                self.assertEqual(call.args, (self.cluster, "secret", "list"))
                self.assertTrue(call.kwargs["metadata"])

    def test_bootstrap_disabled_secret_blocks_every_write(self):
        stored = self.state[("secret", "list")]
        self.state[("secret", "list")] = [entry for entry in stored if entry["path"] != "uigpt/backend-vhost"]
        disabled = next(entry for entry in stored if entry["path"] == "uigpt/model-key-master")
        disabled["versions"][0]["state"] = "disabled"
        with patch.object(release.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, disabled["path"]):
                self.invoke("-C", "local", "secrets", "--domain", "example.test", "--generate-keys")
            run.assert_not_called()

    def test_noninteractive_bootstrap_waits_for_input_before_creating_any_paths(self):
        self.state[("secret", "list")] = []
        with patch.object(release.subprocess, "run") as run, patch.object(sys.stdin, "isatty", return_value=False):
            with self.assertRaisesRegex(ValueError, "uigpt/apiyi"):
                self.invoke("-C", "local", "secrets", "--domain", "example.test", "--generate-keys")
            run.assert_not_called()

    def test_undeclared_backend_addon_blocks_publication(self):
        self.state[("addon", "list", "-a", "uigpt-backend")].append(
            {"name": "miren-postgresql", "variant": "small", "version": "18", "status": "active"}
        )
        with self.assertRaisesRegex(ValueError, "miren-postgresql"):
            self.invoke("-C", "local", "deploy")
        self.assertEqual(self.published, [])

    def test_other_apps_shared_mysql_major_blocks_publication(self):
        self.state[("app", "list")].append({"name": "reports"})
        self.state[("addon", "list", "-a", "reports")] = [
            {"name": "miren-mysql", "variant": "shared", "version": "9", "status": "active"}
        ]
        with self.assertRaisesRegex(ValueError, "MySQL"):
            self.invoke("-C", "local", "deploy")
        self.assertEqual(self.published, [])

    def test_manual_addon_credentials_block_publication(self):
        for variable in ("MYSQL_HOST", "REDIS_PASSWORD"):
            with self.subTest(variable=variable):
                self.state[("env", "list", "-a", "uigpt-backend")] = [{"name": variable, "source": "manual"}]
                with self.assertRaisesRegex(ValueError, variable):
                    self.invoke("-C", "local", "deploy")
                self.assertEqual(self.published, [])

    def test_route_conflict_blocks_all_route_writes(self):
        # The API host could be configured, but the other host belongs to another app.
        self.state[("route", "list")] = [{"host": "uigpt.example.test", "app": "app/other", "service": "web"}]
        with self.assertRaisesRegex(ValueError, "uigpt.example.test"):
            self.invoke("-C", "local", "routes", "--domain", "example.test")
        self.assertTrue(all(call.kwargs.get("metadata") for call in self.cli.call_args_list))

    def test_route_bindings_for_each_cluster(self):
        cases = [
            ("tencent-cloud", (), "ui.yeung.cloud", "ui-api.yeung.cloud"),
            ("tencent-cloud", ("--domain", "yeung.cloud"), "ui.yeung.cloud", "ui-api.yeung.cloud"),
            ("local", ("--domain", "localhost"), "uigpt.localhost", "uigpt-api.localhost"),
        ]
        for cluster, options, frontend, backend in cases:
            with self.subTest(cluster=cluster, options=options):
                self.cluster = cluster
                self.cli.reset_mock()
                self.invoke("-C", cluster, "routes", *options)
                writes = [call.args[1:] for call in self.cli.call_args_list if not call.kwargs.get("metadata")]
                self.assertCountEqual(writes, [
                    ("route", "set", "-a", "uigpt-frontend", frontend),
                    ("route", "set", "-a", "uigpt-backend", backend),
                    ("route", "timeout", frontend, "10m"),
                    ("route", "timeout", backend, "10m"),
                ])

    def test_remote_secret_bootstrap_sets_api_host_and_tls_name(self):
        self.cluster = "tencent-cloud"
        stored = self.state[("secret", "list")]
        ingress = {"uigpt/backend-vhost", "uigpt/backend-tls-name", "uigpt/backend-ca"}
        values = {"uigpt/backend-vhost": b"ui-api.yeung.cloud", "uigpt/backend-tls-name": b"ui-api.yeung.cloud"}
        self.state[("secret", "list")] = [entry for entry in stored if entry["path"] not in ingress]
        with patch.object(release.subprocess, "run") as run:
            self.invoke("-C", self.cluster, "secrets", "--domain", "yeung.cloud")
            self.assert_secret_writes(run, {**values, "uigpt/backend-ca": b"system"})
            # Bootstrap must preserve even pre-existing network paths.
            self.state[("secret", "list")] = stored
            run.reset_mock()
            self.invoke("-C", self.cluster, "secrets")
            run.assert_not_called()

    def test_local_bootstrap_keeps_legacy_host_and_localhost_certificate_name(self):
        stored = self.state[("secret", "list")]
        values = {"uigpt/backend-vhost": b"uigpt-api.localhost", "uigpt/backend-tls-name": b"localhost"}
        self.state[("secret", "list")] = [entry for entry in stored if entry["path"] not in values]
        args = ("-C", "local", "secrets", "--domain", "localhost", "--tls-name", "localhost")
        with patch.object(release.subprocess, "run") as run:
            self.invoke(*args)
            self.assert_secret_writes(run, values)
            self.state[("secret", "list")] = stored
            run.reset_mock()
            self.invoke(*args)
            run.assert_not_called()

    def test_invalid_domain_or_remote_tls_name_stops_before_writes(self):
        cases = [
            ("local", "routes"), ("local", "secrets"),
            ("tencent-cloud", "routes", "--domain", "localhost"),
            ("tencent-cloud", "secrets", "--domain", "other.test"),
            ("tencent-cloud", "secrets", "--domain", "yeung.cloud", "--tls-name", "localhost"),
        ]
        for cluster, *args in cases:
            with self.subTest(cluster=cluster, args=args), patch.object(release.subprocess, "run") as run:
                self.cluster = cluster
                self.cli.reset_mock()
                with self.assertRaises((ValueError, SystemExit)):
                    self.invoke("-C", cluster, *args)
                run.assert_not_called()
                self.assertTrue(all(call.kwargs.get("metadata") for call in self.cli.call_args_list))

    def test_publishes_serially_and_stops_on_first_failure(self):
        self.invoke("-C", "local", "deploy")
        self.assertEqual(self.published, ["frontend", "backend"])

        self.published.clear()
        self.fail_app = "frontend"
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke("-C", "local", "deploy")
        self.assertEqual(self.published, ["frontend"])


class SecretLockTest(unittest.TestCase):
    def test_initializers_for_the_same_cluster_exclude_one_another(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(release, "Path", return_value=Path(directory)):
            with release.secret_init_lock("local"), release.secret_init_lock("tencent-cloud"):
                with self.assertRaises(ValueError):
                    with release.secret_init_lock("local"):
                        self.fail("A second initializer acquired the same lock")
            with release.secret_init_lock("local"):
                self.assertTrue(all(p.stat().st_size == 0 for p in Path(directory).iterdir()))


if __name__ == "__main__":
    unittest.main()
