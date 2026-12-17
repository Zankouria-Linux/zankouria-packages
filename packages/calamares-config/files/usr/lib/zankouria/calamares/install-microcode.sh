#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Contrato shellprocess@zankouria-microcode: se ejecuta como root dentro del
# chroot destino. Consume el helper de Agente 6
# /usr/lib/zankouria/hardware/ucode-select si existe; si no, replica su
# semántica: intel-ucode (GenuineIntel), amd-ucode (AuthenticAMD), none en VM
# o vendor desconocido. Deja como máximo un paquete (ninguno en VM).
# Si el paquete deseado no está instalado, solo lo instala desde el ISO store
# /opt/zankouria/iso-repo/x86_64/ con firma .sig verificada (fail-closed).
set -euo pipefail

die() {
    echo "ERROR[zankouria-microcode]: $*" >&2
    exit 1
}

detect_vm() {
    local root="${1:-/}"
    local f
    if [ "$root" = "/" ] && command -v systemd-detect-virt >/dev/null 2>&1; then
        local virt
        virt="$(systemd-detect-virt 2>/dev/null || true)"
        if [ -n "$virt" ] && [ "$virt" != "none" ]; then
            return 0
        fi
    fi
    if [ -r "$root/proc/cpuinfo" ] && \
       grep -Eq '(^|[[:space:]])hypervisor([[:space:]]|$)' "$root/proc/cpuinfo"; then
        return 0
    fi
    for f in sys_vendor product_name bios_vendor board_vendor board_name; do
        if [ -r "$root/sys/class/dmi/id/$f" ] && \
           grep -Eqi '(QEMU|KVM|VirtualBox|VMware|Xen|Hyper-V|Parallels|Bochs|OpenStack|Google Compute|Amazon EC2|Virtual Machine|KubeVirt|oVirt|VirtIO)' \
               "$root/sys/class/dmi/id/$f"; then
            return 0
        fi
        if [ -r "$root/sys/devices/virtual/dmi/id/$f" ] && \
           grep -Eqi '(QEMU|KVM|VirtualBox|VMware|Xen|Hyper-V|Parallels|Bochs|OpenStack|Google Compute|Amazon EC2|Virtual Machine|KubeVirt|oVirt|VirtIO)' \
               "$root/sys/devices/virtual/dmi/id/$f"; then
            return 0
        fi
    done
    return 1
}

detect_vendor() {
    local root="${1:-/}"
    local file="$root/proc/cpuinfo"
    local vendor
    if [ ! -r "$file" ]; then
        echo "unknown"
        return 0
    fi
    vendor="$(awk -F: '/^vendor_id[[:space:]]*:/ { gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit }' "$file")"
    case "$vendor" in
        GenuineIntel) echo "intel" ;;
        AuthenticAMD) echo "amd" ;;
        *) echo "unknown" ;;
    esac
}

select_microcode_package() {
    local root="${1:-/}"
    if [ -r "$root/proc/cpuinfo" ] && [ -n "$(awk '/^vendor_id[[:space:]]*:/ { print; exit }' "$root/proc/cpuinfo")" ]; then
        :
    elif [ ! -r "$root/proc/cpuinfo" ]; then
        return 2
    fi
    if detect_vm "$root"; then
        echo "none"
        return 0
    fi
    case "$(detect_vendor "$root")" in
        intel) echo "intel-ucode" ;;
        amd) echo "amd-ucode" ;;
        *) echo "none" ;;
    esac
}

select_via_agent6_helper() {
    local helper="/usr/lib/zankouria/hardware/ucode-select"
    [ -x "$helper" ] && [ ! -L "$helper" ] || return 1
    local out
    out="$("$helper")" || return 1
    case "$out" in
        intel-ucode|amd-ucode|none)
            echo "$out"
            return 0
            ;;
        *)
            die "helper $helper devolvio valor invalido: $out"
            ;;
    esac
}

remove_package() {
    local pkg="$1"
    pacman -R --noconfirm "$pkg" >/dev/null || die "no se pudo eliminar $pkg del destino"
}

install_from_iso_store() {
    local pkg="$1"
    local -a matches=()
    shopt -s nullglob
    matches=(/opt/zankouria/iso-repo/x86_64/"${pkg}"-*.pkg.tar.zst)
    shopt -u nullglob
    [ "${#matches[@]}" -eq 1 ] || \
        die "falta paquete firmado unico $pkg en /opt/zankouria/iso-repo/x86_64 (encontrados: ${#matches[@]})"
    local pkgfile="${matches[0]}"
    local sig="${pkgfile}.sig"
    [ -f "$pkgfile" ] && [ ! -L "$pkgfile" ] || die "paquete no regular: $pkgfile"
    [ -f "$sig" ] && [ ! -L "$sig" ] || die "falta firma .sig para $pkgfile"
    pacman-key --verify "$sig" "$pkgfile" >/dev/null || die "firma invalida para $pkgfile"
    pacman -U --noconfirm --noprogressbar "$pkgfile" >/dev/null || \
        die "fallo pacman -U para $pkgfile"
}

main() {
    [ "$#" -eq 0 ] || die "uso: $0 (sin argumentos; se ejecuta en el chroot destino)"
    [ "$(id -u)" -eq 0 ] || die "debe ejecutarse como root en el chroot destino"
    [ -f /etc/pacman.conf ] || die "no parece el chroot destino (falta /etc/pacman.conf)"

    local desired rc=0
    if desired="$(select_via_agent6_helper)"; then
        :
    else
        desired="$(select_microcode_package /)" || rc=$?
        [ "$rc" -eq 0 ] || die "no se pudo leer /proc/cpuinfo para seleccionar microcodigo"
    fi

    if [ "$desired" = "none" ]; then
        local pkg
        for pkg in intel-ucode amd-ucode; do
            if pacman -Qq "$pkg" >/dev/null 2>&1; then
                remove_package "$pkg"
            fi
        done
        echo "Sin microcodigo de destino (VM o vendor no aplicable): microcodigo gestionado por el host/CPU."
        return 0
    fi

    local other
    if [ "$desired" = "intel-ucode" ]; then
        other="amd-ucode"
    else
        other="intel-ucode"
    fi

    if pacman -Qq "$other" >/dev/null 2>&1; then
        remove_package "$other"
    fi
    if ! pacman -Qq "$desired" >/dev/null 2>&1; then
        install_from_iso_store "$desired"
    fi

    pacman -Qq "$desired" >/dev/null 2>&1 || die "$desired no quedo instalado"
    if pacman -Qq "$other" >/dev/null 2>&1; then
        die "microcodigo incorrecto $other presente en destino"
    fi
    echo "Microcodigo de destino: $desired"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
