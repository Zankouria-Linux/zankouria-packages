import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages/tools/zankouria-cli"))

from zankourialib import cli, doctor, gpu, system  # noqa: E402
from zankourialib.doctor import Check  # noqa: E402
from zankourialib.repo import RepoEntry, parse_pacman_conf, repo_summary  # noqa: E402
from zankourialib.util import human_bytes, read_os_release, read_text, run  # noqa: E402


class TestUtil(unittest.TestCase):
    def test_read_text_missing(self):
        self.assertEqual(read_text("/nonexistent/file"), "")
        self.assertEqual(read_text("/nonexistent/file", "x"), "x")

    def test_read_os_release_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "os-release"
            path.write_text('NAME="Zankouria Linux"\nID=zankouria\nID_LIKE=arch\n', encoding="utf-8")
            data = read_os_release(str(path))
        self.assertEqual(data["NAME"], "Zankouria Linux")
        self.assertEqual(data["ID"], "zankouria")

    def test_read_os_release_missing(self):
        self.assertEqual(read_os_release("/nonexistent/os-release"), {})

    def test_run_success_and_error(self):
        ok = mock.Mock(returncode=0, stdout="salida", stderr="")
        with mock.patch("zankourialib.util.subprocess.run", return_value=ok):
            self.assertEqual(run(["x"]), (0, "salida"))
        err = mock.Mock(returncode=1, stdout="", stderr="fallo")
        with mock.patch("zankourialib.util.subprocess.run", return_value=err):
            self.assertEqual(run(["x"]), (1, "fallo"))

    def test_run_timeout(self):
        import subprocess
        with mock.patch("zankourialib.util.subprocess.run",
                        side_effect=subprocess.TimeoutExpired(cmd="x", timeout=1)):
            self.assertEqual(run(["x"]), (127, ""))

    def test_human_bytes(self):
        self.assertEqual(human_bytes(512), "512.0 B")
        self.assertEqual(human_bytes(2048), "2.0 KiB")
        self.assertEqual(human_bytes(0), "0.0 B")


class TestSystem(unittest.TestCase):
    def test_cpu_model(self):
        with mock.patch.object(system, "read_text", return_value="model name : CPU X\n"):
            self.assertEqual(system.cpu_model(), "CPU X")

    def test_memory_values(self):
        text = "MemTotal: 1024 kB\nMemAvailable: 512 kB\n"
        with mock.patch.object(system, "read_text", return_value=text):
            self.assertEqual(system.memory_values(), (1024 * 1024, 512 * 1024))

    def test_desktop_session(self):
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"}):
            self.assertEqual(system.desktop_session(), ("KDE", "wayland"))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(system.desktop_session(), ("ninguno", "desconocida"))

    def test_pacman_version(self):
        with mock.patch.object(system, "run", return_value=(0, "Pacman v7.1.0")):
            self.assertEqual(system.pacman_version(), "Pacman v7.1.0")
        with mock.patch.object(system, "run", return_value=(1, "")):
            self.assertEqual(system.pacman_version(), "no disponible")

    def test_gpu_devices_keeps_identical_cards_and_skips_connectors(self):
        with tempfile.TemporaryDirectory() as tmp:
            for card in ("card0", "card1"):
                device = Path(tmp) / card / "device"
                device.mkdir(parents=True)
                (device / "vendor").write_text("0x10de\n")
                (device / "device").write_text("0x1234\n")
            (Path(tmp) / "card0-DP-1").mkdir()
            (Path(tmp) / "card2").mkdir()
            devices = system.gpu_devices(tmp)
        self.assertEqual([d["path"] for d in devices], ["card0", "card1"])
        self.assertEqual(devices[0]["vendor"], "NVIDIA")

    def test_collect(self):
        with mock.patch.object(system, "read_os_release", return_value={"PRETTY_NAME": "Zankouria Linux"}):
            with mock.patch.object(system, "memory_values", return_value=(8, 4)):
                with mock.patch.object(system, "desktop_session", return_value=("KDE", "wayland")):
                    with mock.patch.object(system, "pacman_version", return_value="Pacman"):
                        with mock.patch.object(system, "plasma_version", return_value="plasmashell 6.5"):
                            with mock.patch.object(system, "gpu_devices", return_value=[]):
                                with mock.patch.object(system, "cpu_model", return_value="CPU"):
                                    with mock.patch.object(system.shutil, "disk_usage") as usage:
                                        usage.return_value = mock.Mock(total=100, free=50)
                                        info = system.collect()
        self.assertEqual(info.distro, "Zankouria Linux")
        self.assertEqual(info.storage_total, 100)
        self.assertEqual(info.gpus, [])
        self.assertEqual(info.plasma, "plasmashell 6.5")


class TestRepo(unittest.TestCase):
    def test_parse_skips_options_and_reads_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pacman.conf"
            path.write_text(
                "[options]\nColor\n[core]\nServer = https://core\n"
                "[zankouria]\nServer = file:///opt/zankouria/repo/$arch\n"
                "SigLevel = Required DatabaseOptional\n",
                encoding="utf-8",
            )
            repos = parse_pacman_conf(str(path))
        self.assertEqual([r.name for r in repos], ["core", "zankouria"])
        self.assertEqual(repos[-1].siglevel, "Required DatabaseOptional")

    def test_repo_summary_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "pacman.conf"
            conf.write_text("[zankouria]\nServer = x\n", encoding="utf-8")
            repo_dir = Path(tmp) / "repo"
            repo_dir.mkdir()
            keyring = Path(tmp) / "gnupg"
            keyring.mkdir()
            key = Path(tmp) / "dev.gpg"
            key.write_text("x", encoding="utf-8")
            data = repo_summary(str(conf), str(repo_dir), str(keyring), str(key))
        self.assertTrue(data["zankouria_configured"])
        self.assertTrue(data["local_repo"])
        self.assertTrue(data["keyring"])
        self.assertTrue(data["dev_key"])


class TestDoctor(unittest.TestCase):
    def _info(self, **overrides):
        base = dict(
            distro="Zankouria Linux",
            version="0.1",
            kernel="7.3",
            arch="x86_64",
            cpu="CPU",
            cores=4,
            memory_total=8 * 1024**3,
            memory_available=4 * 1024**3,
            storage_total=100 * 1024**3,
            storage_free=50 * 1024**3,
            desktop="KDE",
            session="wayland",
            pacman="Pacman v7",
            gpus=[],
        )
        base.update(overrides)
        return system.SystemInfo(**base)

    def test_firmware_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(doctor._firmware_present(tmp))
            (Path(tmp) / "fw.bin").write_text("x")
            self.assertTrue(doctor._firmware_present(tmp))
        self.assertFalse(doctor._firmware_present("/nonexistent/firmware"))

    def test_checks_statuses_and_nvidia_note(self):
        info = self._info(gpus=[{"vendor": "NVIDIA", "device_id": "0x1234"}])
        repo = {"zankouria_configured": True, "dev_key": True}
        with mock.patch.object(doctor.system, "collect", return_value=info):
            with mock.patch.object(doctor, "repo_summary", return_value=repo):
                with mock.patch.object(doctor, "_firmware_present", return_value=False):
                    with mock.patch.object(
                        doctor.system,
                        "package_state",
                        return_value={"installed": 100, "upgradable": 0, "sync_dbs": 2, "detail": ""},
                    ):
                        with mock.patch.object(
                            doctor.system,
                            "zankouria_config",
                            return_value={
                                "path": "/etc/zankouria",
                                "present": True,
                                "version": "0.1.0",
                                "channel": "alpha",
                                "release": "Zankouria Linux 0.1 (Alpha)",
                            },
                        ):
                            results = doctor.checks()
        by_name = {item.name: item for item in results}
        self.assertEqual(by_name["Distribución"].status, doctor.OK)
        self.assertEqual(by_name["Sesión"].status, doctor.OK)
        self.assertEqual(by_name["Firmware"].status, doctor.WARN)
        self.assertIn("NVIDIA", by_name)

    def test_checks_warn_for_other_distro_and_low_memory(self):
        info = self._info(distro="Otra", memory_total=1024**3, desktop="ninguno")
        repo = {"zankouria_configured": False, "dev_key": False}
        with mock.patch.object(doctor.system, "collect", return_value=info):
            with mock.patch.object(doctor, "repo_summary", return_value=repo):
                with mock.patch.object(doctor, "_firmware_present", return_value=True):
                    with mock.patch.object(
                        doctor.system,
                        "package_state",
                        return_value={"installed": 100, "upgradable": 0, "sync_dbs": 2, "detail": ""},
                    ):
                        with mock.patch.object(
                            doctor.system,
                            "zankouria_config",
                            return_value={
                                "path": "/etc/zankouria",
                                "present": True,
                                "version": "0.1.0",
                                "channel": "alpha",
                                "release": "Zankouria Linux 0.1 (Alpha)",
                            },
                        ):
                            results = doctor.checks()
        by_name = {item.name: item for item in results}
        self.assertEqual(by_name["Distribución"].status, doctor.WARN)
        self.assertEqual(by_name["Memoria"].status, doctor.WARN)
        self.assertEqual(by_name["Escritorio"].status, doctor.WARN)
        self.assertEqual(by_name["Repositorio Zankouria"].status, doctor.WARN)

    def test_worst_status_and_format(self):
        self.assertEqual(doctor.worst_status([Check("a", "OK", "")]), 0)
        self.assertEqual(doctor.worst_status([Check("a", "WARN", "")]), 1)
        self.assertEqual(doctor.worst_status([Check("a", "ERROR", "")]), 2)
        text = doctor.format_results([Check("CPU", "OK", "x")])
        self.assertIn("[OK]", text)

    def test_report(self):
        with mock.patch.object(doctor, "checks", return_value=[Check("a", "WARN", "")]):
            text, code = doctor.report()
        self.assertIn("[WARN]", text)
        self.assertEqual(code, 1)


class TestGPU(unittest.TestCase):
    def test_summary_with_nvidia(self):
        with mock.patch.object(gpu.system, "gpu_devices", return_value=[
            {"vendor": "NVIDIA", "device_id": "0x1234", "vendor_id": "0x10de", "path": "card0"}
        ]):
            text = gpu.summary()
        self.assertIn("NVIDIA", text)
        self.assertIn("no incluida", text)

    def test_summary_without_gpu(self):
        with mock.patch.object(gpu.system, "gpu_devices", return_value=[]):
            self.assertIn("No se detectaron", gpu.summary())


class TestCLI(unittest.TestCase):
    def test_info(self):
        with mock.patch.object(cli, "read_os_release", return_value={"PRETTY_NAME": "Zankouria Linux"}):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.cmd_info(), 0)
        self.assertIn("Zankouria Linux", out.getvalue())

    def test_system_info(self):
        info = system.SystemInfo(
            distro="Zankouria Linux", version="0.1", kernel="7.3", arch="x86_64",
            cpu="CPU", cores=4, memory_total=8, memory_available=4,
            storage_total=100, storage_free=50, desktop="KDE", session="wayland",
            pacman="Pacman", gpus=[],
        )
        with mock.patch.object(cli.system, "collect", return_value=info):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.cmd_system_info(), 0)
        self.assertIn("Kernel", out.getvalue())

    def test_doctor(self):
        with mock.patch.object(cli.doctor, "report", return_value=("salida", 0)):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.cmd_doctor(), 0)
        self.assertIn("Estado: OK", out.getvalue())

    def test_doctor_json_uses_build_report_and_error_fallback(self):
        import json

        report = {
            "schema_version": "1.0",
            "status": "DEGRADED",
            "code": 1,
            "summary": {"OK": 1, "INFO": 0, "WARN": 1, "ERROR": 0},
            "checks": [
                {"id": "a", "name": "A", "status": "OK", "detail": "x"},
                {"id": "b", "name": "B", "status": "WARN", "detail": "y"},
            ],
        }
        args = cli.build_parser().parse_args(["doctor", "--json"])
        self.assertTrue(args.json)
        with mock.patch.object(cli.doctor, "build_report", return_value=report, create=True):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.cmd_doctor(args), 1)
        self.assertEqual(json.loads(out.getvalue()), report)
        with mock.patch.object(
            cli.doctor, "build_report", side_effect=RuntimeError("boom"), create=True
        ):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.cmd_doctor(args), 2)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "BROKEN")
        self.assertEqual(payload["code"], 2)
        self.assertEqual(payload["summary"], {"OK": 0, "INFO": 0, "WARN": 0, "ERROR": 1})
        self.assertIn("RuntimeError: boom", payload["error"])

    def test_gpu_info(self):
        with mock.patch.object(cli.gpu, "summary", return_value="GPU"):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.cmd_gpu_info(), 0)
        self.assertIn("GPU", out.getvalue())

    def test_repo_status(self):
        data = {
            "names": ["zankouria"],
            "repos": [RepoEntry("zankouria", ["file:///x"], "Required")],
            "local_repo": True,
            "keyring": True,
            "dev_key": False,
        }
        with mock.patch.object(cli, "repo_summary", return_value=data):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.cmd_repo_status(), 0)
        self.assertIn("zankouria", out.getvalue())

    def test_parser_and_main(self):
        parser = cli.build_parser()
        self.assertEqual(parser.parse_args(["doctor"]).command, "doctor")
        with mock.patch.object(cli, "cmd_info", return_value=0) as handler:
            self.assertEqual(cli.main(["info"]), 0)
            handler.assert_called_once()
        self.assertEqual(cli.main([]), 2)


if __name__ == "__main__":
    unittest.main()
