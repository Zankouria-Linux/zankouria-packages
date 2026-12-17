#!/usr/bin/env python3
"""Pruebas unitarias de los helpers de hardware base de zankouria-base."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "packages" / "core" / "zankouria-base"
UCODE_SELECT = PKG / "ucode-select"
MKINITCPIO_CHECK = PKG / "mkinitcpio-check"

INTEL_CPUINFO = """processor\t: 0
vendor_id\t: GenuineIntel
cpu family\t: 6
model\t\t: 158
model name\t: Intel(R) Core(TM) i7-8700 CPU @ 3.20GHz
stepping\t: 10
flags\t\t: fpu vme de pse tsc msr pae mce cx8 apic sep
"""
AMD_CPUINFO = """processor\t: 0
vendor_id\t: AuthenticAMD
cpu family\t: 25
model\t\t: 33
model name\t: AMD Ryzen 7 5800X 8-Core Processor
stepping\t: 0
flags\t\t: fpu vme de pse tsc msr pae mce cx8 apic sep
"""
HYPERVISOR_FLAGS_CPUINFO = INTEL_CPUINFO.replace(
    "flags\t\t: fpu", "flags\t\t: fpu hypervisor"
)


class HardwareHelperTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-hw-helper-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write_cpuinfo(self, content):
        path = self.tmp / "cpuinfo"
        path.write_text(content, encoding="utf-8")
        return path

    def make_fake_bin(self, detect_script):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        script = bin_dir / "systemd-detect-virt"
        script.write_text(detect_script, encoding="utf-8")
        script.chmod(0o755)
        return bin_dir

    def run_ucode(self, cpuinfo, *, virt=None, dmi_dir=None, fake_detect=None, args=()):
        env = os.environ.copy()
        env["ZANKOURIA_HW_CPUINFO"] = str(cpuinfo)
        env.pop("ZANKOURIA_HW_VIRT", None)
        env.pop("ZANKOURIA_HW_DMI_DIR", None)
        if virt is not None:
            env["ZANKOURIA_HW_VIRT"] = virt
        if dmi_dir is not None:
            env["ZANKOURIA_HW_DMI_DIR"] = str(dmi_dir)
        if fake_detect is not None:
            bin_dir = self.make_fake_bin(fake_detect)
            env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
        return subprocess.run(
            [str(UCODE_SELECT), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )


class TestUcodeSelect(HardwareHelperTestBase):
    def test_intel_bare_metal(self):
        proc = self.run_ucode(self.write_cpuinfo(INTEL_CPUINFO), virt="none")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "intel-ucode")

    def test_amd_bare_metal(self):
        proc = self.run_ucode(self.write_cpuinfo(AMD_CPUINFO), virt="none")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "amd-ucode")

    def test_virtual_machine_gets_no_ucode(self):
        for override in ("kvm", "qemu", "vmware", "docker"):
            proc = self.run_ucode(self.write_cpuinfo(INTEL_CPUINFO), virt=override)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), "none", override)

    def test_systemd_detect_virt_guest_and_none(self):
        cpu = self.write_cpuinfo(INTEL_CPUINFO)
        guest = self.run_ucode(
            cpu, fake_detect="#!/bin/sh\necho kvm\nexit 0\n"
        )
        self.assertEqual(guest.stdout.strip(), "none")
        bare = self.run_ucode(
            cpu, fake_detect="#!/bin/sh\necho none\nexit 1\n"
        )
        self.assertEqual(bare.stdout.strip(), "intel-ucode")

    def test_hypervisor_flag_fallback(self):
        cpu = self.write_cpuinfo(HYPERVISOR_FLAGS_CPUINFO)
        empty_dmi = self.tmp / "dmi-empty"
        empty_dmi.mkdir()
        proc = self.run_ucode(
            cpu,
            dmi_dir=empty_dmi,
            fake_detect="#!/bin/sh\nexit 1\n",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "none")

    def test_dmi_qemu_fallback(self):
        cpu = self.write_cpuinfo(INTEL_CPUINFO)
        dmi = self.tmp / "dmi-qemu"
        dmi.mkdir()
        (dmi / "sys_vendor").write_text("QEMU\n", encoding="utf-8")
        (dmi / "product_name").write_text("Standard PC (Q35 + ICH9, 2009)\n", encoding="utf-8")
        proc = self.run_ucode(cpu, dmi_dir=dmi, fake_detect="#!/bin/sh\nexit 1\n")
        self.assertEqual(proc.stdout.strip(), "none")

    def test_dmi_bare_metal_fallback(self):
        cpu = self.write_cpuinfo(AMD_CPUINFO)
        dmi = self.tmp / "dmi-lenovo"
        dmi.mkdir()
        (dmi / "sys_vendor").write_text("LENOVO\n", encoding="utf-8")
        (dmi / "product_name").write_text("ThinkPad T14 Gen 4\n", encoding="utf-8")
        proc = self.run_ucode(cpu, dmi_dir=dmi, fake_detect="#!/bin/sh\nexit 1\n")
        self.assertEqual(proc.stdout.strip(), "amd-ucode")

    def test_unknown_vendor_returns_none(self):
        cpu = self.write_cpuinfo("processor\t: 0\nvendor_id\t: HygonGenuine\n")
        proc = self.run_ucode(cpu, virt="none")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "none")

    def test_missing_cpuinfo_fails_closed(self):
        proc = self.run_ucode(self.tmp / "missing-cpuinfo", virt="none")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout.strip(), "")
        self.assertIn("no se puede leer", proc.stderr)

    def test_explain_keeps_stdout_contract(self):
        proc = self.run_ucode(self.write_cpuinfo(AMD_CPUINFO), virt="none", args=("--explain",))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "amd-ucode")
        self.assertIn("cpu_vendor=AuthenticAMD", proc.stderr)
        self.assertIn("package=amd-ucode", proc.stderr)

    def test_unknown_option_fails(self):
        proc = self.run_ucode(self.write_cpuinfo(INTEL_CPUINFO), virt="none", args=("--bad",))
        self.assertEqual(proc.returncode, 2)


class TestMkinitcpioCheck(HardwareHelperTestBase):
    def run_check(self, content=None, path=None):
        if path is None:
            path = self.tmp / "mkinitcpio.conf"
            path.write_text(content, encoding="utf-8")
        return subprocess.run(
            [str(MKINITCPIO_CHECK), str(path)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_default_arch_hooks_with_microcode_pass(self):
        conf = (
            "# comentario\n"
            "HOOKS=(base systemd autodetect microcode modconf kms keyboard "
            "sd-vconsole block filesystems fsck)\n"
        )
        self.assertEqual(self.run_check(conf).returncode, 0)

    def test_missing_microcode_fails(self):
        proc = self.run_check("HOOKS=(base udev autodetect modconf block filesystems fsck)\n")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("microcode", proc.stderr)

    def test_commented_hooks_is_not_enough(self):
        proc = self.run_check("#HOOKS=(base udev autodetect microcode modconf block filesystems fsck)\n")
        self.assertEqual(proc.returncode, 1)

    def test_substring_is_not_microcode_hook(self):
        proc = self.run_check("HOOKS=(base udev autodetect microcode_fake modconf block filesystems fsck)\n")
        self.assertEqual(proc.returncode, 1)

    def test_missing_file_errors(self):
        proc = self.run_check(path=self.tmp / "missing.conf")
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
