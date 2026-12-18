#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Contrato shellprocess@zankouria-profiles: se ejecuta en el host live con la
# raiz de instalacion como argumento. Escribe la seleccion vacia de perfiles
# (contrato Agente 1 §5) y el aviso legado, sin tocar el registro de estado
# instalado real (/var/lib/zankouria/profiles/).
set -euo pipefail

die() {
    echo "ERROR[zankouria-profiles]: $*" >&2
    exit 1
}

validate_target_root() {
    local root="${1:-}"
    [ -n "$root" ] || die "falta la raiz destino"
    case "$root" in
        /*) ;;
        *) die "la raiz destino debe ser absoluta: $root" ;;
    esac
    [ "$root" != "/" ] || die "se rechaza escribir seleccion en la raiz live /"
    [ -d "$root" ] && [ ! -L "$root" ] || die "raiz destino inexistente o symlink: $root"
    local resolved
    resolved="$(realpath -e -- "$root")" || die "no se pudo resolver la raiz: $root"
    [ "$resolved" != "/" ] || die "se rechaza escribir seleccion en la raiz live /"
    [ ! -L "$resolved/etc" ] && [ -d "$resolved/etc" ] || die "raiz sin /etc regular: $resolved"
    echo "$resolved"
}

write_profile_selection() {
    local root="$1"
    local dir="$root/etc/zankouria"
    [ ! -L "$dir" ] || die "etc/zankouria no puede ser symlink"
    install -d -m 0755 "$dir"
    local created_at
    created_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    local tmp="$dir/.profile-selection.json.tmp.$$"
    local dest="$dir/profile-selection.json"
    cat > "$tmp" <<EOF
{
  "schema_version": "1.0",
  "kind": "zankouria.profile-selection",
  "status": "empty",
  "source": "calamares",
  "created_at": "${created_at}",
  "profiles": [],
  "options": {"include_optional": false},
  "notes": "Instalacion Base Calamares; sin perfiles especializados seleccionados. Ejecuta zankouria profile list/show/plan/install."
}
EOF
    chmod 0644 "$tmp"
    if [ "$(id -u)" -eq 0 ]; then
        chown 0:0 "$tmp"
    fi
    mv -f "$tmp" "$dest"

    local legacy="$dir/perfiles-pendientes.txt"
    local legacy_tmp="$dir/.perfiles-pendientes.txt.tmp.$$"
    cat > "$legacy_tmp" <<'EOF'
Zankouria Linux: instalacion base Calamares completada.
Perfiles opcionales (Development, AI/ML, Data Engineering, Local LLM, Gaming, GPU) NO se instalan automaticamente.
Tras el primer arranque ejecuta: zankouria profile list
Previsualiza antes de aplicar: zankouria profile show <id>
No se instalan modelos de IA ni componentes Mixed/Proprietary sin confirmacion explicita.
EOF
    chmod 0644 "$legacy_tmp"
    if [ "$(id -u)" -eq 0 ]; then
        chown 0:0 "$legacy_tmp"
    fi
    mv -f "$legacy_tmp" "$legacy"
}

main() {
    [ "$#" -eq 1 ] || die "uso: $0 <raiz_destino>"
    local root
    root="$(validate_target_root "$1")"
    write_profile_selection "$root"
    echo "Seleccion pendiente de perfiles escrita (status empty, source calamares)."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
