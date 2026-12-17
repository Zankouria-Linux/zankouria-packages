import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages/tools/zankouria-cli"))

from zankourialib import cli, doctor, gpu, profiles, system, welcome  # noqa: E402
from zankourialib.doctor import Check  # noqa: E402


def make_info(**overrides):
    base = dict(
        distro="Zankouria Linux 0.1 (Alpha)",
        version="0.1.0",
        kernel="7.3.0",
        arch="x86_64",
        cpu="CPU X",
        cores=8,
        memory_total=8 * 1024**3,
        memory_available=4 * 1024**3,
        storage_total=100 * 1024**3,
        storage_free=50 * 1024**3,
        desktop="KDE",
        session="wayland",
        pacman="Pacman v7",
        plasma="plasmashell 6.5",
        gpus=[],
    )
    base.update(overrides)
    return system.SystemInfo(**base)


class TestSystemProbes(unittest.TestCase):
    def test_pacman_version_skips_ascii_logo(self):
        with mock.patch.object(
            system,
            "run",
            return_value=(0, "....\n.--.    Pacman v7.1.0 - libalpm v16.0.1\n"),
        ):
            self.assertEqual(system.pacman_version(), "Pacman v7.1.0 - libalpm v16.0.1")

    def test_plasma_version_ok_and_missing(self):
        with mock.patch.object(system, "run", return_value=(0, "plasmashell 6.5\n")):
            self.assertEqual(system.plasma_version(), "plasmashell 6.5")
        with mock.patch.object(system, "run", return_value=(127, "")):
            self.assertEqual(system.plasma_version(), "no disponible")

    def test_gpu_driver_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            device = Path(tmp) / "device"
            device.mkdir()
            self.assertEqual(system.gpu_driver(str(device)), "")
            link = device / "driver"
            os.symlink("/sys/bus/pci/drivers/amdgpu", link)
            self.assertEqual(system.gpu_driver(str(device)), "amdgpu")

    def test_gpu_devices_includes_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            device = Path(tmp) / "card0" / "device"
            device.mkdir(parents=True)
            (device / "vendor").write_text("0x1002\n")
            (device / "device").write_text("0x7550\n")
            os.symlink("/sys/bus/pci/drivers/amdgpu", device / "driver")
            devices = system.gpu_devices(tmp)
        self.assertEqual(devices[0]["driver"], "amdgpu")
        self.assertEqual(devices[0]["vendor"], "AMD")

    def test_package_state_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("core.db", "extra.db", "core.db.sig"):
                (Path(tmp) / name).write_text("x")
            with mock.patch.object(
                system,
                "run",
                side_effect=[(0, "a\nb\n"), (1, "")],
            ):
                state = system.package_state(tmp)
            self.assertEqual(state["installed"], 2)
            self.assertEqual(state["upgradable"], 0)
            self.assertEqual(state["sync_dbs"], 2)
            self.assertEqual(state["detail"], "")
            with mock.patch.object(system, "run", return_value=(127, "")):
                missing = system.package_state(tmp)
            self.assertIsNone(missing["installed"])
            self.assertIn("no disponible", missing["detail"])
            with mock.patch.object(
                system, "run", side_effect=[(0, "a\n"), (1, "error de sync")]
            ):
                broken = system.package_state(tmp)
            self.assertIsNone(broken["upgradable"])
            self.assertIn("código 1", broken["detail"])

    def test_zankouria_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "version").write_text("0.1.0\n")
            (Path(tmp) / "channel").write_text("alpha\n")
            (Path(tmp) / "release").write_text("Zankouria Linux 0.1 (Alpha)\n")
            cfg = system.zankouria_config(tmp)
            self.assertTrue(cfg["present"])
            self.assertEqual(cfg["version"], "0.1.0")
            self.assertEqual(cfg["channel"], "alpha")
        missing = system.zankouria_config("/nonexistent/zankouria")
        self.assertFalse(missing["present"])


class TestDoctorExtended(unittest.TestCase):
    def _checks(self, info, repo=None, packages=None, config=None, firmware=False):
        repo = repo or {
            "names": ["core", "extra", "zankouria"],
            "zankouria_configured": True,
            "dev_key": True,
        }
        packages = packages or {
            "installed": 120,
            "upgradable": 3,
            "sync_dbs": 3,
            "detail": "",
        }
        config = config or {
            "path": "/etc/zankouria",
            "present": True,
            "version": "0.1.0",
            "channel": "alpha",
            "release": "Zankouria Linux 0.1 (Alpha)",
        }
        with mock.patch.object(doctor.system, "collect", return_value=info):
            with mock.patch.object(doctor, "repo_summary", return_value=repo):
                with mock.patch.object(doctor, "_firmware_present", return_value=firmware):
                    with mock.patch.object(doctor.system, "package_state", return_value=packages):
                        with mock.patch.object(doctor.system, "zankouria_config", return_value=config):
                            return doctor.checks()

    def test_new_checks_ok(self):
        info = make_info(
            gpus=[{"vendor": "AMD", "device_id": "0x7550", "driver": "amdgpu"}]
        )
        by_name = {item.name: item for item in self._checks(info)}
        self.assertEqual(by_name["Repositorios base"].status, doctor.OK)
        self.assertEqual(by_name["Driver GPU"].status, doctor.OK)
        self.assertEqual(by_name["Plasma"].status, doctor.OK)
        self.assertEqual(by_name["Paquetes"].status, doctor.OK)
        self.assertIn("actualizables", by_name["Paquetes"].detail)
        self.assertEqual(by_name["Configuración Zankouria"].status, doctor.OK)
        self.assertIn("alpha", by_name["Configuración Zankouria"].detail)

    def test_new_checks_degraded_and_non_kde(self):
        info = make_info(
            desktop="ninguno",
            plasma="no disponible",
            gpus=[{"vendor": "Intel", "device_id": "0x1234"}],
        )
        by_name = {
            item.name: item
            for item in self._checks(
                info,
                repo={"names": ["core"], "zankouria_configured": False, "dev_key": False},
                packages={"installed": None, "upgradable": None, "sync_dbs": 0, "detail": "pacman no disponible"},
                config={"path": "/etc/zankouria", "present": False, "version": "", "channel": "", "release": ""},
            )
        }
        self.assertEqual(by_name["Repositorios base"].status, doctor.WARN)
        self.assertEqual(by_name["Driver GPU"].status, doctor.WARN)
        self.assertEqual(by_name["Plasma"].status, doctor.INFO)
        self.assertEqual(by_name["Paquetes"].status, doctor.WARN)
        self.assertIn("pacman no disponible", by_name["Paquetes"].detail)
        self.assertEqual(by_name["Configuración Zankouria"].status, doctor.WARN)

    def test_packages_upgradable_unknown_warns(self):
        info = make_info()
        by_name = {
            item.name: item
            for item in self._checks(
                info,
                packages={"installed": 5, "upgradable": None, "sync_dbs": 0, "detail": "actualizaciones no disponibles (código 1)"},
            )
        }
        self.assertEqual(by_name["Paquetes"].status, doctor.WARN)
        self.assertIn("5 instalados", by_name["Paquetes"].detail)

    def test_gpu_summary_shows_driver(self):
        with mock.patch.object(
            gpu.system,
            "gpu_devices",
            return_value=[
                {
                    "vendor": "AMD",
                    "device_id": "0x7550",
                    "vendor_id": "0x1002",
                    "path": "card0",
                    "driver": "amdgpu",
                }
            ],
        ):
            text = gpu.summary()
        self.assertIn("driver amdgpu", text)


class TestWelcome(unittest.TestCase):
    def _collect(self, profiles_dir=None):
        info = make_info(
            gpus=[{"vendor": "AMD", "device_id": "0x7550", "driver": "amdgpu"}]
        )
        checks = [
            Check("Distribución", doctor.OK, "Zankouria Linux"),
            Check("Firmware", doctor.WARN, "ausente"),
        ]
        with mock.patch.object(welcome.system, "collect", return_value=info):
            with mock.patch.object(
                welcome,
                "repo_summary",
                return_value={"zankouria_configured": True},
            ):
                with mock.patch.object(welcome.doctor, "checks", return_value=checks):
                    with mock.patch.object(
                        welcome.profiles,
                        "list_profiles",
                        return_value=[
                            {
                                "id": "development",
                                "name": "Development",
                                "description": "Herramientas de desarrollo",
                                "default_enabled": False,
                            }
                        ],
                    ):
                        with mock.patch.object(
                            welcome.profiles, "installed_profiles", return_value=[]
                        ):
                            with mock.patch.object(
                                welcome.profiles, "catalog_dir", return_value=profiles_dir or "/x/profiles"
                            ):
                                with mock.patch.object(
                                    welcome,
                                    "read_os_release",
                                    return_value={"ID": "zankouria"},
                                ):
                                    with mock.patch.object(
                                        welcome.system,
                                        "package_state",
                                        return_value={
                                            "installed": 100,
                                            "upgradable": 2,
                                            "detail": "",
                                        },
                                    ):
                                        with mock.patch.object(
                                            welcome.system,
                                            "zankouria_config",
                                            return_value={"channel": "alpha"},
                                        ):
                                            with mock.patch.object(
                                                welcome, "_docs_local", return_value=[]
                                            ):
                                                return welcome.collect(profiles_dir)

    def test_collect_and_render(self):
        data = self._collect()
        self.assertEqual(data["distro"], "Zankouria Linux 0.1 (Alpha)")
        self.assertEqual(data["system"]["plasma"], "plasmashell 6.5")
        self.assertEqual(data["diagnostics"]["status"], "DEGRADED")
        text = welcome.render(data)
        for expected in (
            "Conoce Zankouria",
            "Zankouria Linux 0.1 (Alpha)",
            "Sistema y hardware",
            "Perfiles disponibles",
            "development (Development)",
            "desactivado por defecto",
            "Actualizaciones y repositorios",
            "Paquetes: 100 instalados, 2 actualizables",
            "Diagnóstico",
            "DEGRADED",
            "Documentación",
            "no descarga, no instala y no modifica",
        ):
            self.assertIn(expected, text)
        self.assertNotIn("\x1b[", text)

    def test_collect_handles_missing_profiles_and_docs(self):
        with mock.patch.object(welcome.system, "collect", return_value=make_info()):
            with mock.patch.object(
                welcome, "repo_summary", return_value={"zankouria_configured": False}
            ):
                with mock.patch.object(
                    welcome.doctor, "checks", return_value=[Check("CPU", doctor.OK, "x")]
                ):
                    with mock.patch.object(
                        welcome.profiles,
                        "list_profiles",
                        side_effect=profiles.ProfileError("CATALOG_MISSING", "sin catálogo"),
                    ):
                        with mock.patch.object(
                            welcome.profiles, "installed_profiles", return_value=[]
                        ):
                            with mock.patch.object(
                                welcome.profiles, "catalog_dir", return_value="/tmp/no-profiles"
                            ):
                                with mock.patch.object(
                                    welcome, "read_os_release", return_value={}
                                ):
                                    with mock.patch.object(
                                        welcome.system,
                                        "package_state",
                                        return_value={
                                            "installed": None,
                                            "upgradable": None,
                                            "detail": "pacman no disponible",
                                        },
                                    ):
                                        with mock.patch.object(
                                            welcome.system,
                                            "zankouria_config",
                                            return_value={"channel": ""},
                                        ):
                                            data = welcome.collect()
        text = welcome.render(data)
        self.assertIn("No se pudo leer el catálogo de perfiles", text)
        self.assertIn("CATALOG_MISSING", text)
        self.assertIn("pacman no disponible", text)
        self.assertIn("No hay documentación local instalada", text)
        self.assertIn("ninguno registrado", text)

    def test_cmd_welcome_text_and_json(self):
        data = {"distro": "Zankouria", "system": {}, "updates": {}, "diagnostics": {}, "documentation": {}}
        with mock.patch.object(cli.welcome, "collect", return_value=data):
            with mock.patch.object(cli.welcome, "render", return_value="TEXTO"):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = cli.cmd_welcome(mock.Mock(profiles_dir=None, json=False))
        self.assertEqual(code, 0)
        self.assertIn("TEXTO", out.getvalue())
        with mock.patch.object(cli.welcome, "collect", return_value={"ok": True}):
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.cmd_welcome(mock.Mock(profiles_dir=None, json=True))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), {"ok": True})

    def test_main_welcome_parser(self):
        parser = cli.build_parser()
        args = parser.parse_args(["welcome", "--json", "--profiles-dir", "/tmp/x"])
        self.assertEqual(args.command, "welcome")
        self.assertTrue(args.json)
        self.assertEqual(args.profiles_dir, "/tmp/x")
        with mock.patch.object(cli, "cmd_welcome", return_value=0) as handler:
            self.assertEqual(cli.main(["welcome"]), 0)
            handler.assert_called_once()


if __name__ == "__main__":
    unittest.main()
