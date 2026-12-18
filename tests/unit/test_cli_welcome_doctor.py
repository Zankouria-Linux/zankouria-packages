#!/usr/bin/env python3
"""Pruebas de sistema, doctor, repos/firmas y Welcome/autostart."""

import builtins
import configparser
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_support import (  # noqa: E402
    BASE_PACKAGES,
    ROOT,
    ProfileFixture,
    make_info,
    repo_data,
    run_cli_main,
)

from zankourialib import cli, doctor, gpu, profiles, system, welcome  # noqa: E402
from zankourialib.doctor import Check  # noqa: E402
from zankourialib.repo import RepoEntry  # noqa: E402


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

    def test_installed_package_names_pacman_fake(self):
        with mock.patch.object(system, "run", return_value=(0, "git\npython\n")) as run:
            self.assertEqual(system.installed_package_names(), {"git", "python"})
            run.assert_called_once_with(["pacman", "-Qq"], timeout=10)
        with mock.patch.object(system, "run", return_value=(127, "")):
            self.assertIsNone(system.installed_package_names())

    def test_network_interfaces_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "lo").mkdir()
            for name, state in (("enp1s0", "up"), ("wlan0", "down")):
                (base / name).mkdir()
                (base / name / "operstate").write_text(state + "\n", encoding="utf-8")
                (base / name / "address").write_text("00:11:22:33:44:55\n", encoding="utf-8")
            interfaces = system.network_interfaces(str(base))
        self.assertEqual([item["name"] for item in interfaces], ["enp1s0", "wlan0"])
        self.assertEqual(interfaces[0]["state"], "up")
        self.assertNotIn("lo", [item["name"] for item in interfaces])
        self.assertEqual(system.network_interfaces("/nonexistent/net"), [])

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
                system, "run", side_effect=[(0, "a\nb\n"), (1, "")]
            ):
                state = system.package_state(tmp)
            self.assertEqual(state["installed"], 2)
            self.assertEqual(state["upgradable"], 0)
            self.assertEqual(state["sync_dbs"], 2)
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
        repo = repo or repo_data(names=["core", "extra", "zankouria"])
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

    def test_new_checks_ok_and_firmas_ok(self):
        info = make_info(
            gpus=[{"vendor": "AMD", "device_id": "0x7550", "driver": "amdgpu"}]
        )
        by_name = {item.name: item for item in self._checks(info)}
        self.assertEqual(by_name["Repositorios base"].status, doctor.OK)
        self.assertEqual(by_name["Driver GPU"].status, doctor.OK)
        self.assertEqual(by_name["Plasma"].status, doctor.OK)
        self.assertEqual(by_name["Paquetes"].status, doctor.OK)
        self.assertEqual(by_name["Firmas de pacman"].status, doctor.OK)
        self.assertIn("Required", by_name["Firmas de pacman"].detail)
        self.assertEqual(by_name["Configuración Zankouria"].status, doctor.OK)

    def test_firmas_insecure_and_parse_errors_never_ok(self):
        info = make_info()
        by_name = {
            item.name: item
            for item in self._checks(
                info, repo=repo_data(names=["core", "extra"], insecure=["extra"])
            )
        }
        self.assertEqual(by_name["Firmas de pacman"].status, doctor.WARN)
        self.assertIn("INSEGURA", by_name["Firmas de pacman"].detail)
        self.assertIn("extra", by_name["Firmas de pacman"].detail)
        by_name = {
            item.name: item
            for item in self._checks(
                info, repo=repo_data(names=["core"], parse_errors=["Include circular"])
            )
        }
        self.assertEqual(by_name["Firmas de pacman"].status, doctor.WARN)
        self.assertIn("Include circular", by_name["Firmas de pacman"].detail)
        # Sin información de firmas no se asume OK.
        by_name = {
            item.name: item
            for item in self._checks(
                info,
                repo={
                    "names": ["core", "extra"],
                    "zankouria_configured": False,
                    "dev_key": False,
                },
            )
        }
        self.assertEqual(by_name["Firmas de pacman"].status, doctor.WARN)
        self.assertIn("no se asume OK", by_name["Firmas de pacman"].detail)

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
                packages={
                    "installed": None,
                    "upgradable": None,
                    "sync_dbs": 0,
                    "detail": "pacman no disponible",
                },
                config={
                    "path": "/etc/zankouria",
                    "present": False,
                    "version": "",
                    "channel": "",
                    "release": "",
                },
            )
        }
        self.assertEqual(by_name["Repositorios base"].status, doctor.WARN)
        self.assertEqual(by_name["Driver GPU"].status, doctor.WARN)
        self.assertEqual(by_name["Plasma"].status, doctor.INFO)
        self.assertEqual(by_name["Paquetes"].status, doctor.WARN)
        self.assertEqual(by_name["Configuración Zankouria"].status, doctor.WARN)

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
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)
        self.fixture.write_base_and_dev()
        self.root = str(self.fixture.root)
        self.state_dir = str(self.fixture.state_dir)
        self.selection = str(self.fixture.selection_file)

    def _collect(self, installed=None, info=None, repo=None):
        info = info or make_info(
            gpus=[{"vendor": "NVIDIA", "device_id": "0x2684", "driver": "nvidia"}]
        )
        repo = repo or repo_data(names=["core", "extra", "zankouria"])
        checks = [
            Check("Distribución", doctor.OK, "Zankouria Linux"),
            Check("Firmware", doctor.WARN, "ausente"),
        ]
        network = [
            {"name": "enp7s0", "state": "up", "address": "00:11:22:33:44:55"},
            {"name": "wlan0", "state": "down", "address": "66:77:88:99:aa:bb"},
        ]
        with mock.patch.object(system, "collect", return_value=info):
            with mock.patch.object(welcome, "repo_summary", return_value=repo):
                with mock.patch.object(welcome.doctor, "checks", return_value=checks):
                    with mock.patch.object(
                        system, "network_interfaces", return_value=network
                    ):
                        with mock.patch.object(
                            profiles,
                            "_installed_package_names",
                            return_value=set(installed if installed is not None else {"base", "zankouria-base"}),
                        ):
                            with mock.patch.object(
                                welcome.system,
                                "package_state",
                                return_value={"installed": 100, "upgradable": 2, "detail": ""},
                            ):
                                with mock.patch.object(
                                    welcome.system,
                                    "zankouria_config",
                                    return_value={"channel": "alpha"},
                                ):
                                    with mock.patch.object(
                                        welcome, "read_os_release", return_value={"ID": "zankouria"}
                                    ):
                                        with mock.patch.object(welcome, "_docs_local", return_value=[]):
                                            return welcome.collect(
                                                self.root,
                                                state_dir=self.state_dir,
                                                selection_file=self.selection,
                                            )

    def test_collect_and_render_full(self):
        data = self._collect()
        self.assertEqual(data["distro"], "Zankouria Linux 0.1 (Alpha)")
        self.assertEqual(data["version"], "0.1.0")
        self.assertEqual(data["system"]["plasma"], "plasmashell 6.5")
        self.assertEqual(
            data["system"]["network_text"], "enp7s0 (up), wlan0 (down)"
        )
        self.assertEqual(
            data["network"],
            [
                {"name": "enp7s0", "state": "up", "address": "00:11:22:33:44:55"},
                {"name": "wlan0", "state": "down", "address": "66:77:88:99:aa:bb"},
            ],
        )
        self.assertEqual(data["diagnostics"]["status"], "DEGRADED")
        by_id = {item["id"]: item for item in data["profiles_available"]}
        self.assertEqual(by_id["base"]["status"], "installed")
        self.assertEqual(by_id["development"]["status"], "not_installed")
        self.assertEqual([p["id"] for p in data["profiles_installed"]], ["base"])
        text = welcome.render(data)
        for expected in (
            "Conoce Zankouria",
            "Zankouria Linux 0.1 (Alpha)",
            "versión 0.1.0",
            "Sistema y hardware",
            "Red: enp7s0 (up), wlan0 (down)",
            "GPU: NVIDIA 0x2684 (nvidia)",
            "Perfiles disponibles e instalados",
            "development (Development)",
            "Not installed",
            "Perfiles instalados: base (Installed)",
            "Actualizaciones y repositorios",
            "Paquetes: 100 instalados, 2 actualizables",
            "Diagnóstico",
            "DEGRADED",
            "Acciones no destructivas y documentación",
            "no descarga, no instala y no modifica",
            "welcome-seen",
            "rm -f ~/.local/state/zankouria/welcome-seen",
        ):
            self.assertIn(expected, text)
        self.assertNotIn("\x1b[", text)

    def test_welcome_missing_catalog_and_docs(self):
        info = make_info()
        with mock.patch.object(system, "collect", return_value=info):
            with mock.patch.object(
                welcome, "repo_summary", return_value=repo_data(names=["core", "extra"])
            ):
                with mock.patch.object(
                    welcome.doctor, "checks", return_value=[Check("Firmware", doctor.WARN, "x")]
                ):
                    with mock.patch.object(
                        system,
                        "network_interfaces",
                        return_value=[{"name": "eth0", "state": "up", "address": "aa:bb"}],
                    ):
                        with mock.patch.object(
                            welcome.system,
                            "package_state",
                            return_value={"installed": None, "upgradable": None, "detail": "pacman no disponible"},
                        ):
                            with mock.patch.object(
                                welcome.system,
                                "zankouria_config",
                                return_value={"channel": "alpha"},
                            ):
                                with mock.patch.object(
                                    welcome, "read_os_release", return_value={"ID": "zankouria"}
                                ):
                                    with mock.patch.object(
                                        profiles, "_installed_package_names", return_value=None
                                    ):
                                        data = welcome.collect(
                                            "/nonexistent/profiles",
                                            state_dir=self.state_dir,
                                            selection_file=self.selection,
                                        )
        self.assertIn("PROFILES_DIR_MISSING", data["profiles_error"])
        self.assertIn("zankouria-profiles", data["profiles_error"])
        self.assertEqual(data["profiles_available"], [])
        text = welcome.render(data)
        self.assertIn("No se pudo leer el catálogo de perfiles", text)
        self.assertIn("zankouria-profiles", text)
        self.assertIn("se puede cerrar sin cambios", text)
        self.assertIn("No hay documentación local instalada", text)

    def test_welcome_pending_selection_valid_and_invalid_no_break(self):
        self.fixture.write_selection(
            {
                "schema_version": "1.0",
                "kind": "zankouria.profile-selection",
                "status": "pending",
                "source": "archinstall",
                "created_at": "2026-12-17T00:00:00Z",
                "profiles": ["development"],
                "options": {"include_optional": False},
                "notes": "selección del instalador",
            }
        )
        data = self._collect()
        self.assertEqual(data["pending_selection"]["profiles"], ["development"])
        self.assertEqual(data["pending_selection_error"], "")
        by_id = {item["id"]: item for item in data["profiles_available"]}
        self.assertEqual(by_id["development"]["status"], "pending")
        text = welcome.render(data)
        self.assertIn("Selección pendiente (archinstall): development", text)
        self.assertIn("no se instala automáticamente", text)

        # Selección inválida: Welcome muestra error sin romperse ni ocultar catálogo.
        self.fixture.write_selection("{roto")
        data = self._collect()
        self.assertIn("PENDING_SELECTION_INVALID", data["pending_selection_error"])
        self.assertEqual(data["profiles_error"], "")
        self.assertIn("development", [p["id"] for p in data["profiles_available"]])
        text = welcome.render(data)
        self.assertIn("Selección pendiente inválida", text)
        self.assertIn("PENDING_SELECTION_INVALID", text)
        self.assertIn("development (Development)", text)

    def test_welcome_no_false_partial_from_shared_packages(self):
        data = self._collect(installed={"base", "zankouria-base", "python", "git"})
        by_id = {item["id"]: item for item in data["profiles_available"]}
        self.assertEqual(by_id["base"]["status"], "installed")
        self.assertEqual(by_id["development"]["status"], "not_installed")
        self.assertEqual(data["profiles_installed"][0]["id"], "base")
        self.assertEqual(data["profiles_attention"], [])
        text = welcome.render(data)
        self.assertNotIn("Partially installed", text)
        self.assertIn("development (Development) [opcional] — estado: Not installed", text)

    def test_cli_welcome_json_and_text(self):
        data = self._collect()
        with mock.patch.object(cli.welcome, "collect", return_value=data):
            code, out, err, _ = run_cli_main(
                ["welcome", "--json", "--profiles-root", self.root],
                installed={"base", "zankouria-base"},
            )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["distro"], "Zankouria Linux 0.1 (Alpha)")
        self.assertIn("profiles_available", payload)
        with mock.patch.object(cli.welcome, "collect", return_value=data):
            code, out, err, _ = run_cli_main(
                ["welcome", "--profiles-root", self.root],
                installed={"base", "zankouria-base"},
            )
        self.assertEqual(code, 0, err)
        self.assertIn("Bienvenida", out)
        # Welcome nunca necesita root ni modifica estado.
        self.assertFalse((self.fixture.state_dir / "state.json").exists())


class TestWelcomeAutostart(unittest.TestCase):
    PACKAGE_DIR = ROOT / "packages" / "tools" / "zankouria-cli"
    SCRIPT = PACKAGE_DIR / "zankouria-welcome-autostart"
    DESKTOP = PACKAGE_DIR / "autostart" / "zankouria-welcome.desktop"

    def test_desktop_entry_only_user_kde_order(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(self.DESKTOP, encoding="utf-8")
        entry = parser["Desktop Entry"]
        self.assertEqual(entry["Type"], "Application")
        self.assertEqual(entry["OnlyShowIn"], "KDE;")
        self.assertEqual(entry["X-KDE-autostart-after"], "panel")
        self.assertEqual(entry["Exec"], "/usr/lib/zankouria/zankouria-welcome-autostart")
        self.assertEqual(entry["Terminal"], "false")
        self.assertNotIn("sudo", self.DESKTOP.read_text(encoding="utf-8").lower())
        self.assertTrue(self.SCRIPT.is_file())
        self.assertTrue(os.access(self.SCRIPT, os.X_OK))
        script = self.SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("sudo", script.lower())
        # Orden correcto: --title antes de --msgbox; el orden inverso hace que
        # KDialog consuma --title como texto del mensaje (bug F2.4).
        self.assertIn('kdialog --title "Zankouria Welcome" --msgbox "$text"', script)
        self.assertNotIn("kdialog --msgbox --title", script)
        self.assertNotIn("--textbox", script)
        self.assertIn("welcome-seen NO se marca", script)
        self.assertIn("autostart.log", script)
        self.assertIn("X-KDE-autostart-after=panel", self.DESKTOP.read_text(encoding="utf-8"))

    def test_plasma_welcomerc_system_config_suppresses_kde_welcome(self):
        config_path = self.PACKAGE_DIR / "plasma-welcomerc"
        self.assertTrue(config_path.is_file())
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(config_path, encoding="utf-8")
        general = parser["General"]
        self.assertEqual(general["LastSeenVersion"], "99.0.0")
        self.assertEqual(general["ShowUpdatePage"].lower(), "false")
        pkgbuild = (self.PACKAGE_DIR / "PKGBUILD").read_text(encoding="utf-8")
        self.assertIn(
            'install -Dm644 "$src/plasma-welcomerc" "$pkgdir/etc/xdg/plasma-welcomerc"',
            pkgbuild,
        )
        readme = (self.PACKAGE_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("/etc/xdg/plasma-welcomerc", readme)
        self.assertIn("LastSeenVersion=99.0.0", readme)
        self.assertIn("ShowUpdatePage=false", readme)
        self.assertIn('kdialog --title "Zankouria Welcome" --msgbox', readme)
        self.assertNotIn("kdialog --msgbox --title", readme)

    def _fake_bin(
        self,
        tmp,
        *,
        fake_id=None,
        kdialog_log=None,
        kdialog_rc=0,
        zenity_log=None,
        zenity_rc=0,
        konsole_log=None,
        notify_log=None,
        sleep_log=None,
    ):
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir(exist_ok=True)
        # PATH aislado del host: utilidades mínimas reales + fakes de tools.
        for name in ("date", "mktemp", "mkdir", "cat", "rm", "id"):
            if name == "id" and fake_id is not None:
                continue
            target = Path("/usr/bin") / name
            if target.exists() and not (bin_dir / name).exists():
                os.symlink(target, bin_dir / name)
        if fake_id is not None:
            (bin_dir / "id").write_text(f"#!/bin/sh\necho {fake_id}\n", encoding="utf-8")
            (bin_dir / "id").chmod(0o755)
        if sleep_log is not None:
            (bin_dir / "sleep").write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {sleep_log}\n"
                "exit 0\n",
                encoding="utf-8",
            )
        else:
            (bin_dir / "sleep").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (bin_dir / "sleep").chmod(0o755)
        if kdialog_log is not None:
            (bin_dir / "kdialog").write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {kdialog_log}\n"
                f"exit {kdialog_rc}\n",
                encoding="utf-8",
            )
            (bin_dir / "kdialog").chmod(0o755)
        if zenity_log is not None:
            (bin_dir / "zenity").write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {zenity_log}\n"
                f"exit {zenity_rc}\n",
                encoding="utf-8",
            )
            (bin_dir / "zenity").chmod(0o755)
        if konsole_log is not None:
            (bin_dir / "konsole").write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {konsole_log}\n"
                "exit 0\n",
                encoding="utf-8",
            )
            (bin_dir / "konsole").chmod(0o755)
        if notify_log is not None:
            (bin_dir / "notify-send").write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {notify_log}\n"
                "exit 0\n",
                encoding="utf-8",
            )
            (bin_dir / "notify-send").chmod(0o755)
        (bin_dir / "zankouria").write_text(
            "#!/bin/sh\necho 'WELCOME-TEXT-FAKE'\n", encoding="utf-8"
        )
        (bin_dir / "zankouria").chmod(0o755)
        return bin_dir

    def _run_script(self, tmp, *, extra_env=None, args=()):
        env = os.environ.copy()
        env.update(
            {
                "HOME": str(Path(tmp) / "home"),
                "XDG_STATE_HOME": str(Path(tmp) / "state"),
                "XDG_CURRENT_DESKTOP": "KDE",
                "DISPLAY": ":99",
                "PATH": str(Path(tmp) / "bin"),
            }
        )
        env.pop("WAYLAND_DISPLAY", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [shutil.which("bash") or "/bin/bash", str(self.SCRIPT), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
            check=False,
        )

    def test_autostart_root_guard_does_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "kdialog.log"
            self._fake_bin(tmp, fake_id=0, kdialog_log=log)
            result = self._run_script(tmp)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(log.exists())
        self.assertFalse((Path(tmp) / "state").exists())
        self.assertFalse((Path(tmp) / "home").exists())

    def test_autostart_sddm_greeter_guard_does_nothing(self):
        if os.geteuid() == 0:
            self.skipTest("requiere usuario no-root para el guard de greeter")
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "kdialog.log"
            self._fake_bin(tmp, kdialog_log=log)
            result = self._run_script(
                tmp, extra_env={"XDG_SESSION_CLASS": "greeter", "USER": "sddm"}
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(log.exists())
        self.assertFalse((Path(tmp) / "state").exists())

    def test_autostart_kdialog_once_sentinel_force_and_log(self):
        if os.geteuid() == 0:
            self.skipTest("el script está pensado para sesión de usuario no-root")
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "kdialog.log"
            sleep_log = Path(tmp) / "sleep.log"
            self._fake_bin(tmp, kdialog_log=log, kdialog_rc=0, sleep_log=sleep_log)
            result = self._run_script(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            kd_calls = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(kd_calls), 1)
            call = kd_calls[0]
            self.assertIn("--title Zankouria Welcome", call)
            self.assertIn("--msgbox WELCOME-TEXT-FAKE", call)
            # El orden es semántico en KDialog: --title debe preceder a --msgbox.
            self.assertLess(call.index("--title"), call.index("--msgbox"))
            self.assertIn("--msgbox WELCOME-TEXT-FAKE", call)
            self.assertNotIn("--textbox", call)
            self.assertEqual(sleep_log.read_text(encoding="utf-8").strip(), "2")
            sentinel = Path(tmp) / "state" / "zankouria" / "welcome-seen"
            self.assertTrue(sentinel.is_file())
            self.assertIn("closed_at=", sentinel.read_text(encoding="utf-8"))
            start_log = (Path(tmp) / "state" / "zankouria" / "autostart.log").read_text(
                encoding="utf-8"
            )
            self.assertIn('kdialog --title "Zankouria Welcome" --msgbox mostrado y confirmado', start_log)
            self.assertIn("welcome-seen actualizado", start_log)
            # Segundo login: no reaparece.
            result = self._run_script(tmp)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)
            # Reinicio manual --force: vuelve a mostrarse (con delay configurable).
            result = self._run_script(
                tmp, args=("--force",), extra_env={"ZANKOURIA_WELCOME_DELAY": "0"}
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 2)
            # Borrar sentinel (documentado) permite mostrarla de nuevo.
            sentinel.unlink()
            result = self._run_script(tmp)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 3)

    def test_autostart_no_sentinel_without_confirmed_gui(self):
        if os.geteuid() == 0:
            self.skipTest("requiere usuario no-root para la sesión")
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "kdialog.log"
            self._fake_bin(tmp, kdialog_log=log, kdialog_rc=1)
            result = self._run_script(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)
            self.assertFalse((Path(tmp) / "state" / "zankouria" / "welcome-seen").exists())
            text = (Path(tmp) / "state" / "zankouria" / "autostart.log").read_text(
                encoding="utf-8"
            )
            self.assertIn('kdialog --title "Zankouria Welcome" --msgbox no confirmado (rc=1)', text)
            self.assertIn("welcome-seen NO se marca", text)

    def test_autostart_zenity_confirmed_marks_sentinel(self):
        if os.geteuid() == 0:
            self.skipTest("requiere usuario no-root para la sesión")
        with tempfile.TemporaryDirectory() as tmp:
            zlog = Path(tmp) / "zenity.log"
            self._fake_bin(tmp, zenity_log=zlog, zenity_rc=0)
            result = self._run_script(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--title=Zankouria Welcome", zlog.read_text(encoding="utf-8"))
            self.assertTrue((Path(tmp) / "state" / "zankouria" / "welcome-seen").is_file())
        with tempfile.TemporaryDirectory() as tmp:
            zlog = Path(tmp) / "zenity.log"
            self._fake_bin(tmp, zenity_log=zlog, zenity_rc=1)
            result = self._run_script(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((Path(tmp) / "state" / "zankouria" / "welcome-seen").exists())

    def test_autostart_notify_only_and_no_gui_never_mark_sentinel(self):
        if os.geteuid() == 0:
            self.skipTest("requiere usuario no-root para la sesión")
        with tempfile.TemporaryDirectory() as tmp:
            nlog = Path(tmp) / "notify.log"
            self._fake_bin(tmp, notify_log=nlog)
            result = self._run_script(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Bienvenida disponible", nlog.read_text(encoding="utf-8"))
            self.assertFalse((Path(tmp) / "state" / "zankouria" / "welcome-seen").exists())
            text = (Path(tmp) / "state" / "zankouria" / "autostart.log").read_text(
                encoding="utf-8"
            )
            self.assertIn("solo notify-send (notificación transitoria)", text)
            self.assertIn("welcome-seen NO se marca", text)
        with tempfile.TemporaryDirectory() as tmp:
            self._fake_bin(tmp)
            result = self._run_script(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((Path(tmp) / "state" / "zankouria" / "welcome-seen").exists())
            text = (Path(tmp) / "state" / "zankouria" / "autostart.log").read_text(
                encoding="utf-8"
            )
            self.assertIn("sin GUI disponible", text)
            self.assertIn("welcome-seen NO se marca", text)

    def test_autostart_non_kde_and_non_graphical(self):
        if os.geteuid() == 0:
            self.skipTest("requiere usuario no-root para la sesión")
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "kdialog.log"
            self._fake_bin(tmp, kdialog_log=log)
            result = self._run_script(tmp, extra_env={"XDG_CURRENT_DESKTOP": "GNOME"})
            self.assertEqual(result.returncode, 0)
            self.assertFalse(log.exists())
            self.assertFalse((Path(tmp) / "state").exists())
            result = self._run_script(tmp, extra_env={"DISPLAY": "", "WAYLAND_DISPLAY": ""})
            self.assertEqual(result.returncode, 0)
            self.assertIn("WELCOME-TEXT-FAKE", result.stdout)
            self.assertFalse((Path(tmp) / "state" / "zankouria" / "welcome-seen").exists())
            self.assertFalse(log.exists())


if __name__ == "__main__":
    unittest.main()
