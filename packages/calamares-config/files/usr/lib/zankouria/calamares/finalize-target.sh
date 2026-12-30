#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Contrato shellprocess@zankouria-finalize: se ejecuta en el host live con la
# raíz de instalación como argumento. Sanea pacman destino, escribe la
# selección vacía de perfiles (contrato Agente 1 §5), elimina autologin SDDM y
# máscaras systemd live heredadas (solo symlinks exactos a /dev/null), retira
# paquetes/archivos live-only, reinicia el keyring a Arch oficial y fija
# graphical.target. Falla cerrado ante cualquier desvío.
set -euo pipefail

die() {
    echo "ERROR[zankouria-finalize]: $*" >&2
    exit 1
}

# Unidades que customize_airootfs.sh.in enmascara en el live con symlink a
# /dev/null (hardening live). El destino Calamares las hereda por unpackfs;
# solo se retiran si son exactamente ese symlink.
LIVE_MASKED_UNITS=(
    sshd.service
    sshd.socket
    getty@tty1.service
    serial-getty@ttyS0.service
)

validate_target_root() {
    local root="${1:-}"
    [ -n "$root" ] || die "falta la raiz destino"
    case "$root" in
        /*) ;;
        *) die "la raiz destino debe ser absoluta: $root" ;;
    esac
    [ "$root" != "/" ] || die "se rechaza finalizar la raiz live /"
    [ -d "$root" ] && [ ! -L "$root" ] || die "raiz destino inexistente o symlink: $root"
    local resolved
    resolved="$(realpath -e -- "$root")" || die "no se pudo resolver la raiz: $root"
    [ "$resolved" != "/" ] || die "se rechaza finalizar la raiz live /"
    [ ! -L "$resolved/etc" ] && [ -d "$resolved/etc" ] || die "raiz sin /etc regular: $resolved"
    [ -f "$resolved/etc/pacman.conf" ] || die "raiz sin /etc/pacman.conf: $resolved"
    [ -d "$resolved/usr/bin" ] || die "raiz sin /usr/bin: $resolved"
    echo "$resolved"
}

active_lines() {
    local file="$1"
    awk '
        /^[[:space:]]*#/ { next }
        {
            line = $0
            sub(/[[:space:]]+#.*$/, "", line)
            if (line ~ /^[[:space:]]*$/) next
            print line
        }
    ' "$file"
}

match_active() {
    local active="$1"
    local pattern="$2"
    grep -Eq -- "$pattern" <<< "$active"
}

verify_pacman_conf() {
    local conf="$1"
    local mirror="$2"
    local status="$3"
    [ -f "$conf" ] && [ -r "$conf" ] && [ ! -L "$conf" ] || \
        die "pacman.conf ausente, ilegible o symlink"
    local active
    active="$(active_lines "$conf")" || die "no se pudo leer pacman.conf"
    match_active "$active" '^[[:space:]]*\[options\][[:space:]]*$' || die "pacman.conf sin [options]"
    match_active "$active" '^[[:space:]]*\[core\][[:space:]]*$' || die "pacman.conf sin [core]"
    match_active "$active" '^[[:space:]]*\[extra\][[:space:]]*$' || die "pacman.conf sin [extra]"
    if match_active "$active" '^[[:space:]]*\[zankouria\][[:space:]]*$'; then
        die "pacman.conf conserva seccion [zankouria] activa"
    fi
    if match_active "$active" 'file:///opt/zankouria'; then
        die "pacman.conf conserva file:///opt/zankouria activo"
    fi
    if match_active "$active" '^[[:space:]]*SigLevel[[:space:]]*=.*(TrustAll|Never|\bOptional\b)'; then
        die "pacman.conf debilita SigLevel"
    fi
    match_active "$active" '^[[:space:]]*SigLevel[[:space:]]*=[[:space:]]*Required DatabaseOptional[[:space:]]*$' || \
        die "pacman.conf sin SigLevel = Required DatabaseOptional"
    match_active "$active" '^[[:space:]]*LocalFileSigLevel[[:space:]]*=[[:space:]]*Required[[:space:]]*$' || \
        die "pacman.conf sin LocalFileSigLevel = Required"
    match_active "$active" '^[[:space:]]*RemoteFileSigLevel[[:space:]]*=[[:space:]]*Required[[:space:]]*$' || \
        die "pacman.conf sin RemoteFileSigLevel = Required"
    match_active "$active" '^[[:space:]]*Include[[:space:]]*=[[:space:]]*/etc/pacman\.d/mirrorlist[[:space:]]*$' || \
        die "pacman.conf sin Include = /etc/pacman.d/mirrorlist"
    [ -f "$mirror" ] && [ -r "$mirror" ] && [ ! -L "$mirror" ] || \
        die "falta /etc/pacman.d/mirrorlist regular"
    local mirror_active
    mirror_active="$(active_lines "$mirror")" || die "no se pudo leer /etc/pacman.d/mirrorlist"
    if match_active "$mirror_active" 'file:///opt/zankouria'; then
        die "mirrorlist conserva file:///opt/zankouria activo"
    fi
    match_active "$mirror_active" '^[[:space:]]*Server[[:space:]]*=[[:space:]]*https?://[^[:space:]]+' || \
        die "mirrorlist sin Server https valido"
    [ -s "$status" ] || die "falta /etc/zankouria/repo-status.txt"
}

sanitize_pacman() {
    local root="$1"
    local helper="/usr/local/bin/zankouria-sanitize-installed-pacman"
    if [ ! -x "$helper" ] || [ -L "$helper" ]; then
        helper="$root/usr/local/bin/zankouria-sanitize-installed-pacman"
    fi
    [ -x "$helper" ] && [ ! -L "$helper" ] || \
        die "falta helper /usr/local/bin/zankouria-sanitize-installed-pacman (contrato Agente 5)"
    "$helper" "$root" || die "zankouria-sanitize-installed-pacman fallo"
    verify_pacman_conf \
        "$root/etc/pacman.conf" \
        "$root/etc/pacman.d/mirrorlist" \
        "$root/etc/zankouria/repo-status.txt"
}

strip_autologin_user() {
    local file="$1"
    [ -e "$file" ] || [ -L "$file" ] || return 0
    [ -f "$file" ] && [ ! -L "$file" ] || die "config SDDM no regular o symlink: $file"
    local tmp="${file}.zankouria.tmp"
    awk '
        /^[[:space:]]*\[/ { section=$0 }
        section ~ /^[[:space:]]*\[Autologin\][[:space:]]*$/ && /^[[:space:]]*User[[:space:]]*=/ { next }
        { print }
    ' "$file" > "$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$file"
}

sanitize_sddm() {
    local root="$1"
    local f
    for f in "$root/etc/sddm.conf" "$root"/etc/sddm.conf.d/*.conf; do
        if [ -e "$f" ] || [ -L "$f" ]; then
            strip_autologin_user "$f"
        fi
    done
    for f in \
        "$root/etc/systemd/system/serial-getty@ttyS0.service.d/autologin.conf" \
        "$root/etc/systemd/system/getty@tty1.service.d/autologin.conf"; do
        if [ -e "$f" ] || [ -L "$f" ]; then
            rm -f -- "$f" || die "no se pudo retirar autologin live: $f"
        fi
    done
}

unmask_live_units() {
    local root="$1"
    local dir="$root/etc/systemd/system"
    local unit path target
    if [ -L "$dir" ]; then
        die "etc/systemd/system no puede ser symlink en destino: $dir"
    fi
    [ -d "$dir" ] || return 0
    for unit in "${LIVE_MASKED_UNITS[@]}"; do
        path="$dir/$unit"
        if [ -L "$path" ]; then
            target="$(readlink -- "$path")" || die "no se pudo leer symlink de unidad: $path"
            if [ "$target" = "/dev/null" ]; then
                rm -f -- "$path" || die "no se pudo retirar mascara live: $unit"
                echo "Mascara live retirada del destino: $unit"
            fi
            # Symlink a otro destino: override legitimo; no se toca.
        elif [ -e "$path" ]; then
            [ -f "$path" ] || die "ruta de unidad inesperada en destino: $unit"
            # Archivo de unidad regular: configuracion legitima; no se toca.
        fi
    done
}

verify_live_units_clean() {
    local root="$1"
    local dir="$root/etc/systemd/system"
    local unit path target rel
    for unit in "${LIVE_MASKED_UNITS[@]}"; do
        path="$dir/$unit"
        if [ -L "$path" ]; then
            target="$(readlink -- "$path")" || die "no se pudo leer symlink de unidad: $path"
            [ "$target" != "/dev/null" ] || die "mascara live quedo en destino: $unit"
        fi
    done
    for rel in \
        etc/systemd/system/serial-getty@ttyS0.service.d/autologin.conf \
        etc/systemd/system/getty@tty1.service.d/autologin.conf; do
        if [ -e "$root/$rel" ] || [ -L "$root/$rel" ]; then
            die "drop-in autologin live quedo en destino: $rel"
        fi
    done
}

remove_live_only_packages() {
    local root="$1"
    # Orden: primero instaladores/herramientas live y despues sus dependencias
    # exclusivas (pacman -R sin -Rs; si algo inesperado depende, falla cerrado).
    local -a packages=(
        archiso
        mkinitcpio-archiso
        mkinitcpio-nfs-utils
        nbd
        archinstall
        python-textual
        python-rich
        python-pydantic
        python-pydantic-core
        python-typing-inspection
        python-pip
        python-cryptography
        python-cffi
        python-wheel
        python-mdit_py_plugins
        python-markdown-it-py
        python-mdurl
        python-pygments
        python-annotated-types
        python-typing_extensions
        python-linkify-it-py
        python-platformdirs
        python-attrs
        python-filelock
        python-pycparser
        python-packaging
        git
        perl-error
        perl-mailtools
        perl-timedate
        zlib-ng
        uv
        jemalloc
        grim
        squashfs-tools
        rsync
        arch-install-scripts
        zankouria-calamares-config
        zankouria-calamares
        calamares
        kpmcore
        yaml-cpp
        libpwquality
        cracklib
        python-pyparted
        syslinux
        zankouria-keyring
    )
    local pkg progress=1
    local -a pending=()
    while [ "${#packages[@]}" -gt 0 ] && [ "$progress" -eq 1 ]; do
        progress=0
        pending=()
        for pkg in "${packages[@]}"; do
            if ! chroot "$root" /usr/bin/pacman -Qq "$pkg" >/dev/null 2>&1; then
                continue
            fi
            if chroot "$root" /usr/bin/pacman -R --noconfirm "$pkg" >/dev/null 2>&1; then
                progress=1
            else
                pending+=("$pkg")
            fi
        done
        packages=("${pending[@]}")
    done
    [ "${#packages[@]}" -eq 0 ] || \
        die "no se pudieron retirar paquetes live-only del destino: ${packages[*]}"
}

remove_live_files() {
    local root="$1"
    local rel path
    for rel in \
        usr/local/bin/zankouria-sanitize-installed-pacman \
        usr/local/bin/zankouria-install-calamares \
        usr/local/bin/zankouria-archinstall \
        usr/share/applications/zankouria-install-calamares.desktop \
        usr/share/applications/zankouria-archinstall.desktop \
        etc/skel/Desktop/zankouria-install-calamares.desktop \
        etc/skel/Desktop/zankouria-archinstall.desktop \
        etc/sudoers.d/10-zankouria-live \
        etc/mkinitcpio.conf.d/archiso.conf \
        etc/systemd/system/zankouria-dev-key.service \
        etc/systemd/system/multi-user.target.wants/zankouria-dev-key.service \
        usr/share/zankouria/keys/zankouria-dev.gpg; do
        path="$root/$rel"
        if [ -e "$path" ] || [ -L "$path" ]; then
            rm -f -- "$path" || die "no se pudo retirar archivo live-only: $rel"
        fi
    done
}

remove_live_user_launchers() {
    local root="$1"
    local home path name
    for home in "$root"/home/*; do
        [ -d "$home" ] && [ ! -L "$home" ] || continue
        for name in zankouria-install-calamares.desktop zankouria-archinstall.desktop; do
            path="$home/Desktop/$name"
            if [ -L "$path" ] || [ -e "$path" ]; then
                [ -f "$path" ] && [ ! -L "$path" ] || \
                    die "lanzador live inesperado en home del destino: $path"
                rm -f -- "$path" || die "no se pudo retirar lanzador live del home: $path"
            fi
        done
    done
}

verify_live_launchers_clean() {
    local root="$1"
    local home path name
    for name in zankouria-install-calamares.desktop zankouria-archinstall.desktop; do
        path="$root/etc/skel/Desktop/$name"
        if [ -e "$path" ] || [ -L "$path" ]; then
            die "lanzador live quedo en /etc/skel/Desktop: $name"
        fi
    done
    for home in "$root"/home/*; do
        [ -d "$home" ] && [ ! -L "$home" ] || continue
        for name in zankouria-install-calamares.desktop zankouria-archinstall.desktop; do
            path="$home/Desktop/$name"
            if [ -e "$path" ] || [ -L "$path" ]; then
                die "lanzador live quedo en home del destino: $path"
            fi
        done
    done
}

cleanup_iso_dirs() {
    local root="$1"
    local rel path
    for rel in opt/zankouria/repo opt/zankouria/buildrepo opt/zankouria/iso-repo; do
        path="$root/$rel"
        if [ -L "$path" ]; then
            rm -f -- "$path" || die "no se pudo retirar symlink live: $rel"
        elif [ -d "$path" ]; then
            rm -rf -- "$path" || die "no se pudo retirar directorio live: $rel"
        elif [ -e "$path" ]; then
            die "ruta live inesperada en destino: $rel"
        fi
    done
    rmdir "$root/opt/zankouria" 2>/dev/null || true
}

reset_keyring() {
    local root="$1"
    [ ! -L "$root/etc/pacman.d" ] && [ -d "$root/etc/pacman.d" ] || \
        die "etc/pacman.d ausente o symlink en destino"
    rm -rf -- "$root/etc/pacman.d/gnupg"
    chroot "$root" /usr/bin/pacman-key --init >/dev/null || die "pacman-key --init fallo"
    chroot "$root" /usr/bin/pacman-key --populate archlinux >/dev/null || \
        die "pacman-key --populate archlinux fallo"
}

set_default_target() {
    local root="$1"
    chroot "$root" /usr/bin/systemctl set-default graphical.target >/dev/null || \
        die "systemctl set-default graphical.target fallo"
}

verify_default_browser() {
    local root="$1"
    local desktop="$root/usr/share/applications/firefox.desktop"
    [ -f "$desktop" ] && [ ! -L "$desktop" ] && [ -s "$desktop" ] || \
        die "falta /usr/share/applications/firefox.desktop regular en destino"
    local rel path active entry
    for rel in etc/xdg/mimeapps.list etc/skel/.config/mimeapps.list; do
        path="$root/$rel"
        [ -f "$path" ] && [ ! -L "$path" ] || \
            die "falta asociacion de navegador por defecto en destino: $rel"
        active="$(active_lines "$path")" || die "no se pudo leer $rel en destino"
        for entry in text/html application/xhtml+xml x-scheme-handler/http x-scheme-handler/https; do
            grep -Fqx "${entry}=firefox.desktop" <<< "$active" || \
                die "asociacion $entry -> firefox.desktop ausente en $rel"
        done
    done
    local kde="$root/etc/xdg/kdeglobals"
    [ -f "$kde" ] && [ ! -L "$kde" ] || \
        die "falta /etc/xdg/kdeglobals regular en destino"
    active="$(active_lines "$kde")" || die "no se pudo leer /etc/xdg/kdeglobals en destino"
    grep -Fqx "BrowserApplication=firefox.desktop" <<< "$active" || \
        die "BrowserApplication=firefox.desktop ausente en /etc/xdg/kdeglobals"
}

verify_target() {
    local root="$1"
    [ -s "$root/etc/fstab" ] || die "destino sin /etc/fstab"
    [ -s "$root/etc/machine-id" ] || die "destino sin /etc/machine-id"
    [ -f "$root/boot/vmlinuz-linux" ] && [ ! -L "$root/boot/vmlinuz-linux" ] && \
       [ -r "$root/boot/vmlinuz-linux" ] && [ -s "$root/boot/vmlinuz-linux" ] || \
        die "destino sin /boot/vmlinuz-linux regular legible"
    [ -f "$root/boot/initramfs-linux.img" ] && [ ! -L "$root/boot/initramfs-linux.img" ] && \
       [ -r "$root/boot/initramfs-linux.img" ] && [ -s "$root/boot/initramfs-linux.img" ] || \
        die "destino sin /boot/initramfs-linux.img generado por initcpio"
    [ -f "$root/etc/zankouria/profile-selection.json" ] || \
        die "destino sin /etc/zankouria/profile-selection.json (shellprocess@zankouria-profiles no se ejecuto)"
    [ -s "$root/etc/zankouria/perfiles-pendientes.txt" ] || \
        die "destino sin /etc/zankouria/perfiles-pendientes.txt"
    if [ -f "$root/usr/lib/zankouria/hardware/mkinitcpio-check" ] && \
       [ -x "$root/usr/lib/zankouria/hardware/mkinitcpio-check" ]; then
        chroot "$root" /usr/lib/zankouria/hardware/mkinitcpio-check >/dev/null || \
            die "hook microcode ausente en /etc/mkinitcpio.conf (mkinitcpio-check)"
    else
        local mk_active
        mk_active="$(active_lines "$root/etc/mkinitcpio.conf")" || \
            die "no se pudo leer /etc/mkinitcpio.conf"
        match_active "$mk_active" '^[[:space:]]*HOOKS=\(.*microcode([[:space:]]|\))' || \
            die "hook microcode ausente en /etc/mkinitcpio.conf"
    fi
    verify_pacman_conf \
        "$root/etc/pacman.conf" \
        "$root/etc/pacman.d/mirrorlist" \
        "$root/etc/zankouria/repo-status.txt"
    [ ! -e "$root/usr/bin/calamares" ] || die "binario calamares quedo en el destino"
    [ ! -e "$root/etc/calamares/settings.conf" ] || die "config Calamares quedo en el destino"
    [ ! -e "$root/usr/share/zankouria/keys/zankouria-dev.gpg" ] || die "clave dev quedo en el destino"
    if [ -e "$root/etc/mkinitcpio.conf.d/archiso.conf" ] || \
       [ -L "$root/etc/mkinitcpio.conf.d/archiso.conf" ]; then
        die "drop-in archiso live quedo en el destino"
    fi
    verify_live_units_clean "$root"
    verify_live_launchers_clean "$root"
    verify_default_browser "$root"

    local -a required=(
        zankouria-base
        zankouria-cli
        zankouria-profiles
        zankouria-branding
        zankouria-wallpapers
        zankouria-kde-theme
        networkmanager
        wpa_supplicant
        plasma-nm
        bluez
        bluez-utils
        bluedevil
        firefox
        sddm
        sudo
        linux
        mkinitcpio
        linux-firmware
        kdialog
    )
    local pkg
    for pkg in "${required[@]}"; do
        chroot "$root" /usr/bin/pacman -Qq "$pkg" >/dev/null 2>&1 || \
            die "falta paquete Base en destino: $pkg"
    done
    if ! chroot "$root" /usr/bin/pacman -Qq plasma-desktop >/dev/null 2>&1 && \
       ! chroot "$root" /usr/bin/pacman -Qq plasma-meta >/dev/null 2>&1; then
        die "falta KDE Plasma (plasma-desktop o plasma-meta) en destino"
    fi
    if chroot "$root" /usr/bin/pacman -Qq intel-ucode >/dev/null 2>&1 && \
       chroot "$root" /usr/bin/pacman -Qq amd-ucode >/dev/null 2>&1; then
        die "ambos microcodigos instalados en destino"
    fi
}

main() {
    [ "$#" -eq 1 ] || die "uso: $0 <raiz_destino>"
    local root
    root="$(validate_target_root "$1")"
    sanitize_pacman "$root"
    sanitize_sddm "$root"
    unmask_live_units "$root"
    remove_live_only_packages "$root"
    remove_live_files "$root"
    remove_live_user_launchers "$root"
    cleanup_iso_dirs "$root"
    reset_keyring "$root"
    set_default_target "$root"
    verify_target "$root"
    echo "Destino finalizado: pacman saneado, keyring Arch, seleccion vacia de perfiles, Firefox predeterminado y graphical.target."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
