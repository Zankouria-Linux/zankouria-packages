"""Información de GPU. Solo detección; no valida drivers ni cómputo."""

from __future__ import annotations

from . import system

NOTES = {
    "NVIDIA": "Integración oficial no incluida en Zankouria 0.1. Sin CUDA ni driver propietario.",
    "AMD": "Driver amdgpu y Mesa gestionados por Arch. Cómputo ROCm no incluido en 0.1.",
    "Intel": "Driver i915/xe y Mesa gestionados por Arch. Cómputo oneAPI no incluido en 0.1.",
}


def summary() -> str:
    devices = system.gpu_devices()
    if not devices:
        return "No se detectaron GPU en /sys/class/drm."
    lines = ["GPU detectadas (solo identificación de hardware):"]
    for device in devices:
        lines.append(
            f"- {device['vendor']} dispositivo {device['device_id']} "
            f"(vendor {device['vendor_id']}, {device['path']})"
        )
        note = NOTES.get(device["vendor"])
        if note:
            lines.append(f"  {note}")
    lines.append("Los estados de soporte están en docs/PLATFORM_MATRIX.md.")
    return "\n".join(lines)
