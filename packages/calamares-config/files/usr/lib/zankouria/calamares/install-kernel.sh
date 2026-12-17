#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Contrato shellprocess@zankouria-kernel: se ejecuta en el host live con la
# raiz destino como argumento. Copia atomicamente vmlinuz-linux desde el medio
# archiso a $ROOT/boot/vmlinuz-linux (0644) antes de initcpiocfg/initcpio,
# porque airootfs.sfs no incluye /boot/vmlinuz-linux (archiso deja el kernel en
# /run/archiso/bootmnt/zankouria/boot/x86_64/vmlinuz-linux). No usa montajes
# del host, no descarga y falla cerrado ante raiz invalida, symlinks, fuente
# ausente o kernel sin cabecera valida (ELF o MZ+HdrS de bzImage). Retira el
# drop-in live /etc/mkinitcpio.conf.d/archiso.conf heredado por unpackfs antes
# de initcpiocfg/initcpio/bootloader para que los initramfs no usen archiso.
set -euo pipefail

die() {
    echo "ERROR[zankouria-kernel]: $*" >&2
    exit 1
}

validate_target_root() {
    local root="${1:-}"
    [ -n "$root" ] || die "falta la raiz destino"
    case "$root" in
        /*) ;;
        *) die "la raiz destino debe ser absoluta: $root" ;;
    esac
    [ "$root" != "/" ] || die "se rechaza copiar kernel en la raiz live /"
    [ -d "$root" ] && [ ! -L "$root" ] || die "raiz destino inexistente o symlink: $root"
    local resolved
    resolved="$(realpath -e -- "$root")" || die "no se pudo resolver la raiz: $root"
    [ "$resolved" != "/" ] || die "se rechaza copiar kernel en la raiz live /"
    [ ! -L "$resolved/etc" ] && [ -d "$resolved/etc" ] || die "raiz sin /etc regular: $resolved"
    [ -f "$resolved/etc/pacman.conf" ] || die "raiz sin /etc/pacman.conf: $resolved"
    [ ! -L "$resolved/etc/mkinitcpio.d" ] && [ -d "$resolved/etc/mkinitcpio.d" ] || \
        die "raiz sin /etc/mkinitcpio.d regular: $resolved"
    [ -f "$resolved/etc/mkinitcpio.d/linux.preset" ] && \
       [ ! -L "$resolved/etc/mkinitcpio.d/linux.preset" ] || \
        die "raiz sin /etc/mkinitcpio.d/linux.preset regular: $resolved"
    [ -d "$resolved/usr/bin" ] || die "raiz sin /usr/bin: $resolved"
    echo "$resolved"
}

kernel_magic_ok() {
    local file="$1"
    local magic mz hdrs
    magic="$(od -An -tx1 -N4 -- "$file" 2>/dev/null | tr -d ' \n')" || return 1
    [ "$magic" = "7f454c46" ] && return 0
    mz="$(od -An -tx1 -N2 -- "$file" 2>/dev/null | tr -d ' \n')" || return 1
    [ "$mz" = "4d5a" ] || return 1
    hdrs="$(od -An -tx1 -j 514 -N4 -- "$file" 2>/dev/null | tr -d ' \n')" || return 1
    [ "$hdrs" = "48647253" ]
}

path_has_no_symlinks() {
    local base="${1%/}" path="$2"
    [ -d "$base" ] && [ ! -L "$base" ] || return 1
    case "$path" in
        "$base"/*) ;;
        *) return 1 ;;
    esac
    [ ! -L "$path" ] || return 1
    local rel="${path#"$base"/}"
    local cur="$base" part
    local -a parts=()
    IFS='/' read -r -a parts <<< "$rel"
    for part in "${parts[@]}"; do
        [ -n "$part" ] || continue
        [ "$part" != "." ] && [ "$part" != ".." ] || return 1
        cur="$cur/$part"
        [ ! -L "$cur" ] || return 1
    done
    return 0
}

validate_live_kernel() {
    local path="$1"
    local bootmnt="$2"
    [ -f "$path" ] && [ -r "$path" ] && [ ! -L "$path" ] && [ -s "$path" ] || return 1
    path_has_no_symlinks "$bootmnt" "$path" || return 1
    kernel_magic_ok "$path"
}

find_live_kernel() {
    local bootmnt="${1:-/run/archiso/bootmnt}"
    bootmnt="${bootmnt%/}"
    [ -d "$bootmnt" ] && [ ! -L "$bootmnt" ] || \
        die "bootmnt ausente o symlink: $bootmnt"
    local primary="$bootmnt/zankouria/boot/x86_64/vmlinuz-linux"
    if [ -e "$primary" ] || [ -L "$primary" ]; then
        validate_live_kernel "$primary" "$bootmnt" || \
            die "kernel primario invalido (regular/legible/sin symlink/cabecera MZ+HdrS o ELF): $primary"
        echo "$primary"
        return 0
    fi

    local -a candidates=()
    shopt -s nullglob
    candidates=("$bootmnt"/*/boot/*/vmlinuz-linux)
    shopt -u nullglob
    local candidate
    local -a valid=()
    for candidate in "${candidates[@]}"; do
        validate_live_kernel "$candidate" "$bootmnt" || \
            die "candidato de kernel invalido o symlink: $candidate"
        valid+=("$candidate")
    done
    [ "${#valid[@]}" -eq 1 ] || \
        die "se esperaba exactamente un vmlinuz-linux valido en $bootmnt (encontrados: ${#valid[@]})"
    echo "${valid[0]}"
}

remove_live_mkinitcpio_dropin() {
    local root="$1"
    local dir="$root/etc/mkinitcpio.conf.d"
    local dropin="$dir/archiso.conf"
    if [ ! -e "$dropin" ] && [ ! -L "$dropin" ]; then
        return 0
    fi
    [ -d "$dir" ] && [ ! -L "$dir" ] || \
        die "directorio de drop-ins mkinitcpio invalido: $dir"
    [ -f "$dropin" ] && [ ! -L "$dropin" ] || \
        die "drop-in archiso live invalido o symlink: $dropin"
    rm -f -- "$dropin" || die "no se pudo retirar drop-in archiso live: $dropin"
    rmdir -- "$dir" 2>/dev/null || true
    echo "Drop-in live retirado del destino: $dropin"
}

install_kernel() {
    local root="$1"
    local bootmnt="${2:-/run/archiso/bootmnt}"
    local source
    source="$(find_live_kernel "$bootmnt")"

    local boot_dir="$root/boot"
    [ ! -L "$boot_dir" ] || die "boot destino no puede ser symlink: $boot_dir"
    if [ -e "$boot_dir" ]; then
        [ -d "$boot_dir" ] || die "boot destino no es directorio: $boot_dir"
    else
        install -d -m 0755 -- "$boot_dir" || die "no se pudo crear $boot_dir"
    fi
    [ ! -L "$boot_dir" ] && [ -d "$boot_dir" ] || die "boot destino invalido: $boot_dir"

    local dest="$boot_dir/vmlinuz-linux"
    [ ! -L "$dest" ] || die "destino vmlinuz-linux no puede ser symlink: $dest"
    if [ -e "$dest" ]; then
        [ -f "$dest" ] || die "destino vmlinuz-linux no es archivo regular: $dest"
    fi

    local tmp
    tmp="$(mktemp -p "$boot_dir" .vmlinuz-linux.XXXXXX)" || \
        die "no se pudo crear temporal en $boot_dir"
    if ! cp -- "$source" "$tmp"; then
        rm -f -- "$tmp"
        die "fallo al copiar kernel $source -> $dest"
    fi
    if ! chmod 0644 -- "$tmp"; then
        rm -f -- "$tmp"
        die "fallo chmod 0644 $tmp"
    fi
    if [ ! -f "$tmp" ] || [ -L "$tmp" ] || [ ! -r "$tmp" ] || [ ! -s "$tmp" ]; then
        rm -f -- "$tmp"
        die "copia temporal invalida: $tmp"
    fi
    if ! kernel_magic_ok "$tmp"; then
        rm -f -- "$tmp"
        die "copia del kernel sin cabecera valida: $tmp"
    fi
    if [ "$(stat -c %s -- "$tmp")" != "$(stat -c %s -- "$source")" ]; then
        rm -f -- "$tmp"
        die "tamano de copia no coincide con $source"
    fi
    if ! mv -f -- "$tmp" "$dest"; then
        rm -f -- "$tmp"
        die "no se pudo instalar $dest atomicamente"
    fi
    [ -f "$dest" ] && [ ! -L "$dest" ] && [ -r "$dest" ] && [ -s "$dest" ] || \
        die "destino final invalido: $dest"
    kernel_magic_ok "$dest" || die "destino final sin cabecera valida: $dest"
    remove_live_mkinitcpio_dropin "$root"
    echo "Kernel live instalado en destino: $dest ($(stat -c %s -- "$dest") bytes)"
}

main() {
    [ "$#" -eq 1 ] || die "uso: $0 <raiz_destino>"
    local root
    root="$(validate_target_root "$1")"
    install_kernel "$root" "/run/archiso/bootmnt"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
