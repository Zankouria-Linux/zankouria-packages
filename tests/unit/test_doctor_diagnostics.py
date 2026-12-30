#!/usr/bin/env python3
"""Pruebas de diagnóstico real del doctor, sondas de sistema y composición."""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_support import ROOT, make_info, repo_data  # noqa: E402

from zankourialib import doctor, system  # noqa: E402
from zankourialib.doctor import Check  # noqa: E402

REQUIRED_CHECK_IDS = {
    "distribution",
    "kernel",
    "arch",
    "cpu",
    "memory",
    "storage",
    "pacman",
    "desktop",
    "session",
    "repos",
    "zankouria_repo",
    "pacman_signatures",
    "dev_key",
    "firmware",
    "microcode",
    "wifi",
    "bluetooth",
    "networkmanager",
    "gpu",
    "gpu_driver",
    "vulkan",
    "plasma",
    "sddm",
    "services",
    "packages",
    "config",
    "profiles",
    "composition",
}


def make_probes(**overrides):
    probes = {
        "virtualization": {
            "virtualized": False,
            "hardware": "physical",
            "type": "none",
            "source": "dmi",
            "detail": "hardware físico según DMI (ASUS / Test Box)",
        },
        "cpu": {
            "model_name": "CPU X",
            "vendor_id": "GenuineIntel",
            "vendor": "Intel",
            "microcode": "0x2",
            "hypervisor_flag": False,
            "source": "/proc/cpuinfo",
        },
        "microcode": {
            "vendor_id": "GenuineIntel",
            "vendor": "Intel",
            "revision": "0x2",
            "expected_package": "intel-ucode",
            "source": "/proc/cpuinfo",
            "hypervisor_flag": False,
        },
        "rfkill": [],
        "wifi": {
            "hardware_present": True,
            "interfaces": [
                {
                    "name": "wlan0",
                    "state": "up",
                    "address": "aa:bb:cc:dd:ee:ff",
                    "phy": "phy0",
                    "driver": "iwlwifi",
                }
            ],
            "rfkill": [
                {
                    "name": "phy0",
                    "type": "wlan",
                    "soft_blocked": False,
                    "hard_blocked": False,
                    "blocked": False,
                }
            ],
            "blocked": False,
        },
        "bluetooth": {
            "hardware_present": True,
            "adapters": [{"name": "hci0", "address": "11:22:33:44:55:66"}],
            "rfkill": [
                {
                    "name": "hci0",
                    "type": "bluetooth",
                    "soft_blocked": False,
                    "hard_blocked": False,
                    "blocked": False,
                }
            ],
            "blocked": False,
        },
        "services": {
            "NetworkManager": {
                "service": "NetworkManager",
                "state": "active",
                "active": True,
                "unit_present": True,
                "detail": "",
            },
            "bluetooth": {
                "service": "bluetooth",
                "state": "active",
                "active": True,
                "unit_present": True,
                "detail": "",
            },
            "sddm": {
                "service": "sddm",
                "state": "active",
                "active": True,
                "unit_present": True,
                "detail": "",
            },
        },
        "networkmanager": {
            "service": {
                "service": "NetworkManager",
                "state": "active",
                "active": True,
                "unit_present": True,
                "detail": "",
            },
            "config_dir": "/etc/NetworkManager",
            "config_present": True,
            "config_files": ["/etc/NetworkManager/NetworkManager.conf"],
        },
        "sddm": {
            "service": {
                "service": "sddm",
                "state": "active",
                "active": True,
                "unit_present": True,
                "detail": "",
            },
            "display_manager": {
                "path": "/etc/systemd/system/display-manager.service",
                "link": True,
                "target": "sddm.service",
                "present": True,
            },
            "config_files": ["/etc/sddm.conf"],
            "configured": True,
        },
        "vulkan": {
            "icds": [
                {
                    "manifest": "/usr/share/vulkan/icd.d/radeon_icd.json",
                    "name": "radeon_icd",
                    "api_version": "1.4.363",
                    "library": "libvulkan_radeon.so",
                    "library_present": True,
                }
            ],
            "errors": [],
            "present": True,
            "all_libraries_present": True,
        },
    }
    probes.update(overrides)
    return probes


def make_profiles_state(**overrides):
    state = {
        "available": True,
        "ok": True,
        "error": "",
        "status_error": "",
        "root": "/usr/share/zankouria/profiles",
        "catalog_packages": 4,
        "profile_count": 3,
        "profiles": [
            {
                "id": "base",
                "name": "Base",
                "kind": "base",
                "status": "installed",
                "status_label": "Installed",
                "registered": False,
                "composition": {"FOSS": 15, "Mixed": 1, "Proprietary": 2, "Unknown": 0},
                "default_composition": {"FOSS": 15, "Mixed": 1, "Proprietary": 0, "Unknown": 0},
                "manifest_foss_only": False,
                "foss_only": False,
                "has_nonfree": True,
                "classification": "Mixed/Proprietary",
                "includes_system_dependencies": True,
                "includes_firmware_microcode": True,
                "caveats": [doctor._BASE_COMPOSITION_CAVEAT],
                "nonfree_packages": [
                    {"name": "linux-firmware", "license_class": "Mixed", "role": "required"},
                    {"name": "intel-ucode", "license_class": "Proprietary", "role": "optional"},
                    {"name": "amd-ucode", "license_class": "Proprietary", "role": "optional"},
                ],
                "unknown_packages": [],
            },
            {
                "id": "nvidia-gpu-compute",
                "name": "NVIDIA GPU Compute",
                "kind": "gpu-compute",
                "status": "not_installed",
                "status_label": "Not installed",
                "registered": False,
                "composition": {"FOSS": 1, "Mixed": 1, "Proprietary": 1, "Unknown": 0},
                "default_composition": {"FOSS": 1, "Mixed": 1, "Proprietary": 1, "Unknown": 0},
                "foss_only": False,
                "has_nonfree": True,
                "classification": "Mixed/Proprietary",
                "nonfree_packages": [
                    {"name": "nvidia-open-dkms", "license_class": "Mixed", "role": "required"},
                    {"name": "cuda", "license_class": "Proprietary", "role": "required"},
                ],
                "unknown_packages": [],
            },
            {
                "id": "unknown-profile",
                "name": "Unknown",
                "kind": "development",
                "status": "not_installed",
                "status_label": "Not installed",
                "registered": False,
                "composition": {"FOSS": 0, "Mixed": 0, "Proprietary": 0, "Unknown": 1},
                "default_composition": {"FOSS": 0, "Mixed": 0, "Proprietary": 0, "Unknown": 1},
                "foss_only": False,
                "has_nonfree": False,
                "classification": "Unknown",
                "nonfree_packages": [],
                "unknown_packages": ["raro"],
            },
        ],
        "catalog_composition": {"FOSS": 2, "Mixed": 1, "Proprietary": 1, "Unknown": 0},
        "installed_composition": {
            "FOSS": 2,
            "Mixed": 1,
            "Proprietary": 0,
            "Unknown": 3,
            "unmapped": 2,
        },
        "statuses": {"installed": 1, "not_installed": 2},
        "foss_only_profiles": [],
        "manifest_foss_only_profiles": [],
        "caveat_profiles": [
            {
                "id": "base",
                "classification": "Mixed/Proprietary",
                "caveats": [doctor._BASE_COMPOSITION_CAVEAT],
            }
        ],
        "composition_scope_note": doctor._COMPOSITION_SCOPE_NOTE,
        "nonfree_profiles": [
            {
                "id": "base",
                "Mixed": 1,
                "Proprietary": 2,
                "classification": "Mixed/Proprietary",
            },
            {
                "id": "nvidia-gpu-compute",
                "Mixed": 1,
                "Proprietary": 1,
                "classification": "Mixed/Proprietary",
            },
        ],
        "unknown_profiles": [{"id": "unknown-profile", "Unknown": 1}],
    }
    state.update(overrides)
    return state


def good_context():
    info = make_info(
        distro="Zankouria Linux 0.1 (Alpha)",
        desktop="KDE",
        plasma="plasmashell 6.5",
        gpus=[
            {
                "vendor": "AMD",
                "vendor_id": "0x1002",
                "device_id": "0x7550",
                "driver": "amdgpu",
                "path": "card0",
            }
        ],
    )
    repo = repo_data(names=["core", "extra", "zankouria", "multilib"])
    repo["multilib"] = {
        "configured": True,
        "secure": True,
        "effective_siglevel": "Required DatabaseOptional",
        "siglevel_source": "global",
    }
    packages = {"installed": 100, "upgradable": 2, "sync_dbs": 3, "detail": ""}
    config = {
        "path": "/etc/zankouria",
        "present": True,
        "version": "0.1.0",
        "channel": "alpha",
        "release": "Zankouria Linux 0.1 (Alpha)",
    }
    installed = {
        "base",
        "linux",
        "linux-firmware",
        "intel-ucode",
        "networkmanager",
        "sddm",
        "plasma-desktop",
        "plasma-workspace",
        "kwin",
    }
    profiles = make_profiles_state(
        unknown_profiles=[],
        statuses={"installed": 1, "not_installed": 1},
        catalog_composition={"FOSS": 2, "Mixed": 1, "Proprietary": 1, "Unknown": 0},
    )
    # Dejar solo base y nvidia para un caso limpio sin Unknown.
    profiles["profiles"] = profiles["profiles"][:2]
    profiles["profile_count"] = 2
    return {
        "info": info,
        "repo": repo,
        "packages": packages,
        "config": config,
        "installed_packages": installed,
        "probes": make_probes(),
        "profiles_state": profiles,
        "firmware_present": True,
    }


class TestDoctorDiagnostics(unittest.TestCase):
    def _report(self, **overrides):
        ctx = good_context()
        ctx.update(overrides)
        return doctor.build_report(**ctx)

    def test_build_report_contract_ids_summary_and_ok(self):
        report = self._report()
        self.assertEqual(
            set(report),
            {"schema_version", "status", "code", "summary", "checks"},
        )
        self.assertEqual(report["schema_version"], "1.0")
        self.assertEqual(report["status"], "OK", [
            (item["id"], item["status"], item["detail"])
            for item in report["checks"]
            if item["status"] not in ("OK", "INFO")
        ])
        self.assertEqual(report["code"], 0)
        self.assertEqual(set(report["summary"]), {"OK", "INFO", "WARN", "ERROR"})
        self.assertEqual(report["summary"]["WARN"], 0)
        self.assertEqual(report["summary"]["ERROR"], 0)
        self.assertEqual(
            sum(report["summary"].values()), len(report["checks"])
        )
        ids = [item["id"] for item in report["checks"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(REQUIRED_CHECK_IDS <= set(ids), REQUIRED_CHECK_IDS - set(ids))
        for item in report["checks"]:
            self.assertEqual(set(item), {"id", "name", "status", "detail"})
            self.assertIn(item["status"], {"OK", "INFO", "WARN", "ERROR"})
            self.assertTrue(item["name"] and item["detail"])
        by_id = {item["id"]: item for item in report["checks"]}
        self.assertIn("Zankouria", by_id["distribution"]["detail"])
        self.assertIn("7.3.0", by_id["kernel"]["detail"])
        self.assertIn("CPU X", by_id["cpu"]["detail"])
        self.assertIn("AMD 0x7550", by_id["gpu"]["detail"])
        self.assertIn("amdgpu", by_id["gpu_driver"]["detail"])
        self.assertIn("hardware físico", by_id["virtualization"]["detail"])
        self.assertIn("/usr/lib/firmware", by_id["firmware"]["detail"])
        self.assertIn("intel-ucode", by_id["microcode"]["detail"])
        self.assertIn("wlan0", by_id["wifi"]["detail"])
        self.assertIn("hci0", by_id["bluetooth"]["detail"])
        self.assertIn("active", by_id["networkmanager"]["detail"])
        self.assertIn("plasma", by_id["plasma"]["detail"])
        self.assertIn("sddm", by_id["sddm"]["detail"])
        self.assertIn("radeon_icd", by_id["vulkan"]["detail"])
        self.assertIn("multilib", by_id["multilib"]["detail"].lower())
        self.assertIn("100 instalados", by_id["packages"]["detail"])
        self.assertIn("2 perfiles", by_id["profiles"]["detail"])
        self.assertIn("no certifica", by_id["gpu"]["detail"])
        self.assertIn("sin prueba", by_id["vulkan"]["detail"])

    def test_vm_microcode_wifi_blocked_and_missing_probes_are_honest(self):
        probes = make_probes()
        probes["virtualization"] = {
            "virtualized": True,
            "hardware": "vm",
            "type": "qemu",
            "source": "dmi",
            "detail": "VM detectada por DMI (QEMU / Standard PC)",
        }
        probes["microcode"]["revision"] = "0xffffffff"
        probes["wifi"]["blocked"] = True
        probes["wifi"]["rfkill"][0].update(
            {"soft_blocked": True, "blocked": True}
        )
        report = self._report(probes=probes, installed_packages={"base", "linux-firmware"})
        by_id = {item["id"]: item for item in report["checks"]}
        self.assertEqual(by_id["virtualization"]["status"], doctor.INFO)
        self.assertIn("no certifica hardware físico", by_id["virtualization"]["detail"])
        self.assertEqual(by_id["microcode"]["status"], doctor.INFO)
        self.assertIn("entorno vm", by_id["microcode"]["detail"])
        self.assertIn("no certifica microcódigo", by_id["microcode"]["detail"])
        self.assertEqual(by_id["wifi"]["status"], doctor.WARN)
        self.assertIn("bloqueado por rfkill", by_id["wifi"]["detail"])
        self.assertIn("sin prueba de asociación", by_id["wifi"]["detail"])
        # Paquete esperado ausente en hardware físico -> WARN, no OK inventado.
        probes["virtualization"] = {
            "virtualized": False,
            "hardware": "physical",
            "type": "none",
            "source": "dmi",
            "detail": "hardware físico",
        }
        report = self._report(probes=probes, installed_packages={"base"})
        micro = {item["id"]: item for item in report["checks"]}["microcode"]
        self.assertEqual(micro["status"], doctor.WARN)
        self.assertIn("intel-ucode ausente", micro["detail"])

        # Sondas ausentes/no disponibles no rompen ni afirman OK.
        report = self._report(
            probes={
                "virtualization": {"error": "sin dmi"},
                "cpu": {},
                "microcode": {"error": "sin cpuinfo"},
                "wifi": {"error": "sin sysfs"},
                "bluetooth": {"error": "sin sysfs"},
                "networkmanager": {"error": "sin systemctl"},
                "sddm": {"error": "sin systemctl"},
                "services": {},
                "vulkan": {"error": "ilegible"},
            }
        )
        by_id = {item["id"]: item for item in report["checks"]}
        for check_id in (
            "virtualization",
            "microcode",
            "wifi",
            "bluetooth",
            "networkmanager",
            "sddm",
            "services",
            "vulkan",
        ):
            self.assertIn(by_id[check_id]["status"], ("INFO", "WARN"), check_id)
            self.assertNotEqual(by_id[check_id]["status"], "OK", check_id)

    def test_foss_composition_informative_and_no_false_foss_only(self):
        report = self._report()
        by_id = {item["id"]: item for item in report["checks"]}
        composition = by_id["composition"]
        self.assertEqual(composition["status"], doctor.INFO)
        detail = composition["detail"]
        # M-11: Base no se presenta como FOSS-only; se lista con excepción y
        # nota de alcance (manifiesto vs deps sistema/firmware/microcódigo).
        self.assertNotIn("FOSS-only=base", detail)
        self.assertIn("perfiles con excepción de firmware/sistema=base", detail)
        self.assertIn("detalle de excepciones: base:", detail)
        self.assertIn("linux-firmware", detail)
        self.assertIn("zankouria-base", detail)
        self.assertIn("FOSS_POLICY", detail)
        self.assertIn("microcódigo", detail.lower())
        self.assertIn("advertencia/alcance: Alcance de la composición", detail)
        self.assertIn("solo paquetes declarados en el manifiesto", detail)
        self.assertIn("base (Mixed=1, Proprietary=2)", detail)
        self.assertIn("nvidia-gpu-compute (Mixed=1, Proprietary=1)", detail)
        self.assertIn("Unknown/no catalogados=3", detail)
        self.assertIn("no catalogados=2", detail)
        self.assertNotIn("FOSS-only=nvidia-gpu-compute", detail)
        firmware = by_id["firmware"]["detail"]
        self.assertNotIn("FOSS-only", firmware)

        # Perfil con Unknown -> composition WARN honesto, nunca FOSS-only.
        profiles = make_profiles_state(installed_composition=None)
        report = self._report(
            profiles_state=profiles,
            installed_packages=None,
        )
        by_id = {item["id"]: item for item in report["checks"]}
        comp = by_id["composition"]
        self.assertEqual(comp["status"], doctor.WARN)
        self.assertIn("unknown-profile (Unknown=1)", comp["detail"])
        self.assertIn("composición de instalados no verificable", comp["detail"])
        self.assertIn("perfiles con excepción de firmware/sistema=base", comp["detail"])
        self.assertNotIn("FOSS-only=base", comp["detail"])

        # Ausencia de catálogo -> WARN, sin inventar composición FOSS.
        missing = {
            "available": False,
            "ok": False,
            "error": "PROFILES_DIR_MISSING: falta catálogo",
            "profiles": [],
        }
        report = self._report(profiles_state=missing)
        by_id = {item["id"]: item for item in report["checks"]}
        self.assertEqual(by_id["profiles"]["status"], doctor.WARN)
        self.assertIn("PROFILES_DIR_MISSING", by_id["profiles"]["detail"])
        self.assertEqual(by_id["composition"]["status"], doctor.WARN)
        self.assertIn("no verificable", by_id["composition"]["detail"])
        self.assertNotIn("FOSS-only", by_id["composition"]["detail"])

    def test_real_profiles_composition_and_states_via_central_validator(self):
        report = doctor._profiles_report(
            profiles_root=str(ROOT / "profiles"),
            installed_packages={"base", "zankouria-base", "git", "no-catalogado"},
        )
        self.assertTrue(report["available"], report.get("error"))
        self.assertEqual(report["catalog_packages"], 261)
        self.assertGreaterEqual(report["profile_count"], 9)
        self.assertNotIn("base", report["foss_only_profiles"])
        self.assertNotIn("base", report["manifest_foss_only_profiles"])
        self.assertIn("base", [item["id"] for item in report["caveat_profiles"]])
        caveat = " ".join(
            " ".join(item.get("caveats", []))
            for item in report["caveat_profiles"]
        )
        self.assertIn("linux-firmware", caveat)
        self.assertIn("zankouria-base", caveat)
        self.assertIn("FOSS_POLICY", caveat)
        self.assertIn("15 paquetes FOSS", caveat)
        self.assertIn("firefox", caveat)
        self.assertIn("linux-firmware", report["composition_scope_note"])
        self.assertIn("solo paquetes declarados", report["composition_scope_note"])
        self.assertNotIn("nvidia-gpu-compute", report["foss_only_profiles"])
        base_report = next(item for item in report["profiles"] if item["id"] == "base")
        self.assertTrue(base_report["includes_system_dependencies"])
        self.assertTrue(base_report["includes_firmware_microcode"])
        self.assertEqual(base_report["composition"]["Mixed"], 1)
        self.assertEqual(base_report["composition"]["Proprietary"], 2)
        self.assertIn("nvidia-gpu-compute", [
            item["id"] for item in report["nonfree_profiles"]
        ])
        self.assertIn("base", [item["id"] for item in report["nonfree_profiles"]])
        for profile in report["profiles"]:
            counts = profile["composition"]
            expected_manifest_foss_only = (
                sum(counts.values()) > 0
                and counts["Mixed"] == 0
                and counts["Proprietary"] == 0
                and counts["Unknown"] == 0
            )
            self.assertEqual(
                profile["manifest_foss_only"],
                expected_manifest_foss_only,
                profile["id"],
            )
            if profile["id"] == "base":
                self.assertFalse(profile["foss_only"])
                self.assertTrue(profile["caveats"])
                self.assertNotEqual(profile["classification"], "FOSS-only")
            else:
                self.assertEqual(
                    profile["foss_only"],
                    expected_manifest_foss_only,
                    profile["id"],
                )
                self.assertEqual(
                    profile["classification"] == "FOSS-only",
                    expected_manifest_foss_only,
                    profile["id"],
                )
        installed = report["installed_composition"]
        self.assertIsNotNone(installed)
        self.assertEqual(installed["unmapped"], 1)
        self.assertGreaterEqual(installed["Unknown"], 1)
        # El estado real se contrasta con paquetes: Base parcial/sin registro.
        statuses = {item["id"]: item["status"] for item in report["profiles"]}
        self.assertIn(statuses["base"], ("partially_installed", "installed", "not_installed"))
        self.assertEqual(statuses["nvidia-gpu-compute"], "not_installed")

    def test_base_fallback_and_legacy_validator_never_report_foss_only(self):
        base_doc = {
            "id": "base",
            "kind": "base",
            "packages": [
                {"name": "base", "license_class": "FOSS", "role": "required"},
                {"name": "zankouria-base", "license_class": "FOSS", "role": "required"},
            ],
        }
        comp = doctor._fallback_composition(base_doc, {})
        self.assertTrue(comp["manifest_foss_only"])
        self.assertFalse(comp["foss_only"])
        self.assertNotEqual(comp["classification"], "FOSS-only")
        self.assertTrue(comp["caveats"])
        self.assertIn("linux-firmware", comp["scope_note"])
        self.assertIn("FOSS_POLICY", comp["scope_note"])
        self.assertFalse(comp["includes_system_dependencies"])
        self.assertFalse(comp["includes_firmware_microcode"])
        dev_doc = dict(base_doc, id="dev", kind="development")
        dev_comp = doctor._fallback_composition(dev_doc, {})
        self.assertTrue(dev_comp["foss_only"])
        self.assertEqual(dev_comp["classification"], "FOSS-only")
        self.assertEqual(dev_comp["caveats"], [])
        self.assertIn("linux-firmware", dev_comp["scope_note"])

        class LegacyValidator:
            @staticmethod
            def license_composition(profile, catalog):
                return {
                    "counts": {"FOSS": 2, "Mixed": 0, "Proprietary": 0, "Unknown": 0},
                    "default_counts": {
                        "FOSS": 2,
                        "Mixed": 0,
                        "Proprietary": 0,
                        "Unknown": 0,
                    },
                    "total": 2,
                    "foss_only": True,
                    "has_nonfree": False,
                    "classification": "FOSS-only",
                    "nonfree_packages": [],
                    "unknown_packages": [],
                }

        normalized = doctor._profile_composition(LegacyValidator, base_doc, {})
        self.assertTrue(normalized["manifest_foss_only"])
        self.assertFalse(normalized["foss_only"])
        self.assertNotEqual(normalized["classification"], "FOSS-only")
        self.assertTrue(normalized["caveats"])
        self.assertIn("linux-firmware", normalized["scope_note"])
        self.assertIn("FOSS_POLICY", normalized["scope_note"])
        # El contrato JSON del doctor conserva solo claves mínimas y checks.
        report = self._report()
        self.assertEqual(
            set(report),
            {"schema_version", "status", "code", "summary", "checks"},
        )
        comp_check = next(item for item in report["checks"] if item["id"] == "composition")
        self.assertEqual(set(comp_check), {"id", "name", "status", "detail"})
        self.assertNotIn("FOSS-only=base", comp_check["detail"])
        self.assertIn("linux-firmware", comp_check["detail"])
        self.assertIn("FOSS_POLICY", comp_check["detail"])

    def test_real_profiles_corrupt_state_degrades_without_losing_composition(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            (state_dir / "state.json").write_text("{roto", encoding="utf-8")
            report = doctor._profiles_report(
                profiles_root=str(ROOT / "profiles"),
                state_dir=str(state_dir),
                installed_packages={"base", "no-catalogado"},
            )
        self.assertTrue(report["available"])
        self.assertFalse(report["ok"])
        self.assertIn("STATE_INVALID", report["status_error"])
        self.assertTrue(report["profiles"])
        self.assertNotIn("base", report["foss_only_profiles"])
        self.assertNotIn("base", report["manifest_foss_only_profiles"])
        self.assertIn("base", [item["id"] for item in report["caveat_profiles"]])
        self.assertEqual(report["installed_composition"]["unmapped"], 1)
        profiles_state = report
        payload = self._report(profiles_state=profiles_state)
        by_id = {item["id"]: item for item in payload["checks"]}
        self.assertEqual(by_id["profiles"]["status"], doctor.WARN)
        self.assertIn("STATE_INVALID", by_id["profiles"]["detail"])
        detail = by_id["composition"]["detail"]
        self.assertIn("perfiles con excepción de firmware/sistema=base", detail)
        self.assertIn("linux-firmware", detail)
        self.assertIn("FOSS_POLICY", detail)
        self.assertNotIn("FOSS-only=base", detail)

    def test_report_json_and_text_contract(self):
        payload = self._report()
        with mock.patch.object(doctor, "build_report", return_value=payload):
            text, code = doctor.report(as_json=True)
        self.assertEqual(code, 0)
        parsed = json.loads(text)
        self.assertEqual(parsed, payload)
        with mock.patch.object(
            doctor,
            "checks",
            return_value=[Check("CPU", doctor.OK, "ok"), Check("Wi-Fi", doctor.WARN, "bloqueado")],
        ):
            text, code = doctor.report()
        self.assertEqual(code, 1)
        self.assertIn("[WARN]", text)
        self.assertIn("Wi-Fi", text)
        # Check de 3 argumentos posicionales sigue funcionando.
        item = Check("a", "OK", "")
        self.assertEqual(item.id, "")

    def test_doctor_checks_legacy_signature_with_mocks(self):
        ctx = good_context()
        with mock.patch.object(doctor.system, "collect", return_value=ctx["info"]):
            with mock.patch.object(doctor, "repo_summary", return_value=ctx["repo"]):
                with mock.patch.object(
                    doctor.system, "package_state", return_value=ctx["packages"]
                ):
                    with mock.patch.object(
                        doctor.system, "zankouria_config", return_value=ctx["config"]
                    ):
                        with mock.patch.object(
                            doctor, "_firmware_present", return_value=True
                        ):
                            with mock.patch.object(
                                doctor.system,
                                "hardware_probes",
                                return_value=ctx["probes"],
                            ):
                                with mock.patch.object(
                                    doctor.system,
                                    "installed_package_names",
                                    return_value=ctx["installed_packages"],
                                ):
                                    with mock.patch.object(
                                        doctor,
                                        "_profiles_report",
                                        return_value=ctx["profiles_state"],
                                    ):
                                        results = doctor.checks()
        by_name = {item.name: item for item in results}
        self.assertEqual(by_name["Distribución"].status, doctor.OK)
        self.assertEqual(by_name["Firmas de pacman"].status, doctor.OK)
        self.assertEqual(by_name["Microcódigo"].status, doctor.OK)
        self.assertEqual(by_name["Composición FOSS"].status, doctor.INFO)


class TestSystemProbes(unittest.TestCase):
    def test_cpu_microcode_and_virtualization_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cpuinfo = root / "cpuinfo"
            cpuinfo.write_text(
                "processor\t: 0\n"
                "vendor_id\t: GenuineIntel\n"
                "model name\t: Intel Test CPU\n"
                "microcode\t: 0x24000028\n"
                "flags\t\t: fpu vme hypervisor\n",
                encoding="utf-8",
            )
            cpu = system.cpu_details(str(cpuinfo))
            self.assertEqual(cpu["vendor"], "Intel")
            self.assertEqual(cpu["microcode"], "0x24000028")
            self.assertTrue(cpu["hypervisor_flag"])
            micro = system.microcode_info(str(cpuinfo))
            self.assertEqual(micro["expected_package"], "intel-ucode")
            self.assertEqual(micro["revision"], "0x24000028")

            dmi = root / "dmi"
            dmi.mkdir()
            (dmi / "sys_vendor").write_text("QEMU\n", encoding="utf-8")
            (dmi / "product_name").write_text("Standard PC (Q35 + ICH9)\n", encoding="utf-8")
            virt = system.virtualization_info(
                str(cpuinfo),
                str(dmi),
                use_commands=False,
                check_container=False,
            )
            self.assertEqual(virt["hardware"], "vm")
            self.assertEqual(virt["type"], "qemu")
            self.assertTrue(virt["virtualized"])

            bare_dmi = root / "bare-dmi"
            bare_dmi.mkdir()
            (bare_dmi / "sys_vendor").write_text("LENOVO\n", encoding="utf-8")
            (bare_dmi / "product_name").write_text("ThinkPad T14\n", encoding="utf-8")
            bare_cpu = root / "bare-cpu"
            bare_cpu.write_text(
                "processor : 0\nvendor_id : AuthenticAMD\nmodel name : AMD Ryzen\n"
                "microcode : 0xa201213\nflags : fpu\n",
                encoding="utf-8",
            )
            virt = system.virtualization_info(
                str(bare_cpu),
                str(bare_dmi),
                use_commands=False,
                check_container=False,
            )
            self.assertEqual(virt["hardware"], "physical")
            self.assertEqual(virt["type"], "none")
            micro = system.microcode_info(str(bare_cpu))
            self.assertEqual(micro["vendor"], "AMD")
            self.assertEqual(micro["expected_package"], "amd-ucode")

            unknown = system.virtualization_info(
                str(root / "missing-cpuinfo"),
                str(root / "missing-dmi"),
                use_commands=False,
                check_container=False,
            )
            self.assertEqual(unknown["hardware"], "unknown")
            self.assertIsNone(unknown["virtualized"])

            with mock.patch.object(system, "_container_marker", return_value="docker"):
                container = system.virtualization_info(use_commands=False)
            self.assertEqual(container["hardware"], "container")
            self.assertTrue(container["virtualized"])

    def test_rfkill_wifi_and_bluetooth_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            net = root / "net"
            wlan = net / "wlan0"
            (wlan / "wireless").mkdir(parents=True)
            (wlan / "operstate").write_text("up\n", encoding="utf-8")
            (wlan / "address").write_text("aa:bb:cc:dd:ee:ff\n", encoding="utf-8")
            eth = net / "eth0"
            eth.mkdir()
            (eth / "operstate").write_text("up\n", encoding="utf-8")
            rfkill = root / "rfkill"
            phy = rfkill / "rfkill1"
            phy.mkdir(parents=True)
            for key, value in (
                ("name", "phy0"),
                ("type", "wlan"),
                ("soft", "1"),
                ("hard", "0"),
                ("index", "1"),
            ):
                (phy / key).write_text(value + "\n", encoding="utf-8")
            bt_dir = root / "bluetooth"
            for name in ("hci0", "hci0:256"):
                path = bt_dir / name
                path.mkdir(parents=True)
                (path / "address").write_text("11:22:33:44:55:66\n", encoding="utf-8")
            bt_rfkill = rfkill / "rfkill2"
            bt_rfkill.mkdir()
            for key, value in (
                ("name", "hci0"),
                ("type", "bluetooth"),
                ("soft", "0"),
                ("hard", "0"),
                ("index", "2"),
            ):
                (bt_rfkill / key).write_text(value + "\n", encoding="utf-8")

            rf = system.rfkill_state(str(rfkill))
            self.assertEqual(len(rf), 2)
            wifi = system.wifi_state(str(net), str(rfkill))
            self.assertTrue(wifi["hardware_present"])
            self.assertEqual([item["name"] for item in wifi["interfaces"]], ["wlan0"])
            self.assertTrue(wifi["blocked"])
            self.assertTrue(wifi["rfkill"][0]["soft_blocked"])
            bluetooth = system.bluetooth_state(str(bt_dir), str(rfkill))
            self.assertEqual([item["name"] for item in bluetooth["adapters"]], ["hci0"])
            self.assertEqual(len(bluetooth["rfkill"]), 1)
            self.assertFalse(bluetooth["blocked"])
            empty = system.wifi_state(str(root / "no-net"), str(root / "no-rfkill"))
            self.assertFalse(empty["hardware_present"])

    def test_service_sddm_networkmanager_and_vulkan_probes(self):
        def active_runner(cmd, timeout=3):
            return 0, "active\n"

        with mock.patch.object(system.shutil, "which", return_value="/usr/bin/systemctl"):
            with mock.patch.object(system, "run", side_effect=active_runner):
                state = system.service_state("NetworkManager")
            self.assertEqual(state["state"], "active")
            self.assertTrue(state["active"])
            with mock.patch.object(system, "run", return_value=(3, "inactive\n")):
                state = system.service_state("sddm")
            self.assertEqual(state["state"], "inactive")
            self.assertFalse(state["active"])
            with mock.patch.object(system, "run", return_value=(1, "System has not been booted with systemd")):
                state = system.service_state("bluetooth")
            self.assertEqual(state["state"], "unknown")
            self.assertIsNone(state["active"])
        with mock.patch.object(system.shutil, "which", return_value=None):
            state = system.service_state("sddm")
        self.assertEqual(state["state"], "unknown")
        self.assertIn("no disponible", state["detail"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nm_dir = root / "NetworkManager"
            nm_dir.mkdir()
            (nm_dir / "NetworkManager.conf").write_text("[main]\n", encoding="utf-8")
            nm = system.networkmanager_state(
                service={"state": "active"}, config_dir=str(nm_dir)
            )
            self.assertTrue(nm["config_present"])
            self.assertIn(str(nm_dir / "NetworkManager.conf"), nm["config_files"])

            link = root / "display-manager.service"
            target = root / "sddm.service"
            target.write_text("unit\n", encoding="utf-8")
            os.symlink(target, link)
            dm = system.display_manager_state(str(link))
            self.assertEqual(dm["target"], "sddm.service")
            self.assertTrue(dm["present"])
            with mock.patch.object(
                system,
                "display_manager_state",
                return_value=dm,
            ):
                sddm = system.sddm_state(
                    service={"state": "active"},
                    config_paths=(str(root / "missing.conf"),),
                )
            self.assertTrue(sddm["configured"])
            self.assertEqual(sddm["service"]["state"], "active")

            icd_dir = root / "icd.d"
            icd_dir.mkdir()
            good_lib = root / "libvulkan_good.so"
            good_lib.write_text("x", encoding="utf-8")
            (icd_dir / "good_icd.json").write_text(
                json.dumps(
                    {
                        "file_format_version": "1.0.0",
                        "ICD": {
                            "api_version": "1.3.0",
                            "library_path": str(good_lib),
                        },
                    }
                ),
                encoding="utf-8",
            )
            (icd_dir / "bad_icd.json").write_text(
                json.dumps(
                    {
                        "ICD": {
                            "api_version": "1.3.0",
                            "library_path": str(root / "missing.so"),
                        }
                    }
                ),
                encoding="utf-8",
            )
            (icd_dir / "broken.json").write_text("{roto", encoding="utf-8")
            vulkan = system.vulkan_state((str(icd_dir),))
            self.assertTrue(vulkan["present"])
            self.assertEqual(len(vulkan["icds"]), 2)
            self.assertFalse(vulkan["all_libraries_present"])
            self.assertEqual(len(vulkan["errors"]), 1)

    def test_hardware_probes_aggregates_expected_keys(self):
        probes = system.hardware_probes()
        for key in (
            "virtualization",
            "cpu",
            "microcode",
            "rfkill",
            "wifi",
            "bluetooth",
            "services",
            "networkmanager",
            "sddm",
            "vulkan",
        ):
            self.assertIn(key, probes)


if __name__ == "__main__":
    unittest.main()
