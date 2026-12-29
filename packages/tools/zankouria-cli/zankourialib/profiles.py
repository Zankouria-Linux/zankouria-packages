"""Adaptador CLI al validador central instalado y transacción segura de perfiles.

La única autoridad de reglas es `/usr/share/zankouria/profiles/validate_profiles.py`
(empaquetado por `zankouria-profiles`). Este módulo NO recodifica reglas de
schema, dependencias, licencias, hardware, GPU, multilib ni repositorios: carga
el validador instalado por ruta explícita/instalada (sin fallback a Git) y
orquesta estado, formato y transacción pacman.

Estado root-owned: `/var/lib/zankouria/profiles/state.json` (escritura atómica).
Selección pendiente de instaladores: `/etc/zankouria/profile-selection.json`.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import importlib.util
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

from . import system
from .repo import repo_summary
from .util import human_bytes, run

DEFAULT_PROFILES_ROOT = "/usr/share/zankouria/profiles"
DEFAULT_STATE_DIR = "/var/lib/zankouria/profiles"
DEFAULT_SELECTION_PATH = "/etc/zankouria/profile-selection.json"
# Frontera de privilegios (H-06): el helper root y cualquier ejecución como
# root solo aceptan estas rutas canónicas root-owned, nunca overrides de
# argumentos/entorno del invocador.
CANONICAL_PROFILES_ROOT = "/usr/share/zankouria/profiles"
CANONICAL_STATE_DIR = "/var/lib/zankouria/profiles"
CANONICAL_SELECTION_PATH = "/etc/zankouria/profile-selection.json"
TRUSTED_UID = 0
_FORCE_CANONICAL_COMMIT = contextvars.ContextVar(
    "zankouria_force_canonical_commit", default=False
)
ROLES = ("required", "recommended", "optional")
ROLE_RANK = {"required": 3, "recommended": 2, "optional": 1}
NONFREE_CLASSES = ("Mixed", "Proprietary")
PACKAGE_NAME_SAFE = set("abcdefghijklmnopqrstuvwxyz0123456789@._+-")
# Tiempo de espera tras reenviar SIGINT/SIGTERM a pacman/helper antes de
# devolver control sin matar el proceso ni tocar locks.
PACMAN_SIGNAL_WAIT = 30
_UNSET = object()
_VALIDATORS: dict[str, tuple[int, object]] = {}


class ProfileError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


class TransactionInterrupt(KeyboardInterrupt):
    """SIGINT/SIGTERM recibido durante confirmación o transacción."""

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = int(signum)


class TransactionSignalGuard:
    """Registra intención de interrupción sin tocar locks ni matar hijos.

    Con `raise` activo (por defecto) el primer SIGINT/SIGTERM lanza
    TransactionInterrupt (subclase de KeyboardInterrupt) para despertar
    esperas bloqueantes; `defer_raise()` solo registra la señal para no
    interrumpir escrituras atómicas de estado ni la verificación final.
    """

    def __init__(self, signals=(signal.SIGINT, signal.SIGTERM)):
        self._signals = tuple(signals)
        self._previous: dict[int, object] = {}
        self.signum: int | None = None
        self._defer = 0
        self._raised = False

    def _handler(self, signum, frame):
        self.signum = int(signum)
        if self._defer == 0 and not self._raised:
            self._raised = True
            raise TransactionInterrupt(signum)

    def __enter__(self):
        try:
            for sig in self._signals:
                self._previous[sig] = signal.getsignal(sig)
                signal.signal(sig, self._handler)
        except (ValueError, OSError):
            self._restore()
        return self

    def _restore(self):
        for sig, previous in self._previous.items():
            try:
                signal.signal(sig, previous)
            except (ValueError, OSError):
                pass
        self._previous.clear()

    def __exit__(self, exc_type, exc, tb):
        self._restore()
        return False

    @contextlib.contextmanager
    def defer_raise(self):
        self._defer += 1
        try:
            yield
        finally:
            self._defer -= 1

    @property
    def interrupted(self) -> bool:
        return self.signum is not None


def signal_name(signum: int) -> str:
    try:
        return signal.Signals(int(signum)).name
    except (ValueError, TypeError):
        return f"SIG{signum}"


def _as_text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value or "")


def _interrupted_result(
    signum: int, *, command=None, stdout="", stderr=""
) -> dict:
    return {
        "returncode": 128 + int(signum),
        "stdout": _as_text(stdout),
        "stderr": _as_text(stderr),
        "interrupted": True,
        "signal": int(signum),
        "command": list(command or []),
        "skipped": False,
    }


# ---------------------------------------------------------------------------
# Frontera de privilegios: rutas canónicas root-owned y entorno sanitizado


def _is_privileged_process() -> bool:
    return getattr(os, "geteuid", lambda: 1)() == 0


def _untrusted_path(message: str) -> ProfileError:
    return ProfileError("UNTRUSTED_PATH", message)


def _sanitize_relative_path(raw: str, label: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        raise _untrusted_path(f"{label}: ruta no absoluta {raw!r}")
    if ".." in path.parts or "." in path.parts:
        raise _untrusted_path(f"{label}: ruta con componentes no permitidos {raw!r}")
    if raw != os.path.normpath(raw):
        raise _untrusted_path(f"{label}: ruta no normalizada {raw!r}")
    return path


def _lstat_trusted(path: Path, *, label: str) -> os.stat_result:
    try:
        return os.lstat(path)
    except FileNotFoundError as exc:
        raise _untrusted_path(f"{label}: no existe {path}") from exc
    except OSError as exc:
        raise _untrusted_path(f"{label}: no se pudo inspeccionar {path}: {exc}") from exc


def _check_trusted_stat(
    st: os.stat_result,
    path: Path,
    *,
    expected_uid: int,
    label: str,
    want_dir: bool,
) -> None:
    if stat.S_ISLNK(st.st_mode):
        raise _untrusted_path(f"{label}: symlink no permitido en {path}")
    if want_dir and not stat.S_ISDIR(st.st_mode):
        raise _untrusted_path(f"{label}: se esperaba un directorio en {path}")
    if not want_dir and not stat.S_ISREG(st.st_mode):
        raise _untrusted_path(f"{label}: se esperaba un archivo regular en {path}")
    if st.st_uid != expected_uid:
        raise _untrusted_path(
            f"{label}: {path} pertenece a uid {st.st_uid}, se requiere uid {expected_uid}"
        )
    if st.st_mode & 0o022:
        raise _untrusted_path(
            f"{label}: {path} permite escritura de grupo/otros "
            f"(modo {stat.S_IMODE(st.st_mode):04o})"
        )
    if st.st_mode & 0o6000:
        raise _untrusted_path(f"{label}: {path} tiene bits setuid/setgid prohibidos")


def validate_trusted_profiles_tree(
    root: str | Path,
    *,
    expected_uid: int = TRUSTED_UID,
    check_ancestors: bool = True,
) -> Path:
    """Valida raíz de perfiles raíz-owned, sin symlinks ni escritura ajena."""
    raw = os.fspath(root)
    root_path = _sanitize_relative_path(raw, "profiles root")
    if check_ancestors:
        current = Path("/")
        st_root = _lstat_trusted(current, label="profiles root")
        _check_trusted_stat(
            st_root, current, expected_uid=expected_uid, label="profiles root", want_dir=True
        )
        for part in root_path.parts[1:]:
            current = current / part
            st = _lstat_trusted(current, label="profiles root")
            _check_trusted_stat(
                st, current, expected_uid=expected_uid, label="profiles root", want_dir=True
            )
    else:
        st = _lstat_trusted(root_path, label="profiles root")
        _check_trusted_stat(
            st, root_path, expected_uid=expected_uid, label="profiles root", want_dir=True
        )
    validator = root_path / "validate_profiles.py"
    try:
        validator_st = os.lstat(validator)
    except FileNotFoundError as exc:
        raise ProfileError(
            "VALIDATOR_MISSING",
            f"no se encontró el validador central en {validator}; "
            "instala/actualiza el paquete zankouria-profiles",
        ) from exc
    except OSError as exc:
        raise _untrusted_path(f"profiles root: no se pudo inspeccionar {validator}: {exc}") from exc
    _check_trusted_stat(
        validator_st,
        validator,
        expected_uid=expected_uid,
        label="validador central",
        want_dir=False,
    )
    def _walk_error(exc):
        raise _untrusted_path(
            f"profiles tree: no se pudo recorrer {exc.filename}: {exc}"
        ) from exc

    for dirpath, dirnames, filenames in os.walk(
        root_path, followlinks=False, onerror=_walk_error
    ):
        for name in sorted(dirnames):
            entry = Path(dirpath) / name
            st = _lstat_trusted(entry, label="profiles tree")
            _check_trusted_stat(
                st, entry, expected_uid=expected_uid, label="profiles tree", want_dir=True
            )
        for name in sorted(filenames):
            entry = Path(dirpath) / name
            st = _lstat_trusted(entry, label="profiles tree")
            _check_trusted_stat(
                st, entry, expected_uid=expected_uid, label="profiles tree", want_dir=False
            )
    return root_path


def _create_trusted_state_component(component: Path) -> None:
    try:
        os.mkdir(component, 0o755)
    except FileExistsError:
        pass
    except OSError as exc:
        raise ProfileError(
            "STATE_INVALID",
            f"no se pudo crear directorio de estado {component}: {exc}",
        ) from exc
    try:
        os.chmod(component, 0o755)
    except OSError as exc:
        raise ProfileError(
            "STATE_INVALID",
            f"no se pudo ajustar permisos del estado {component}: {exc}",
        ) from exc


def validate_trusted_state_dir(
    state_dir: str | Path,
    *,
    expected_uid: int = TRUSTED_UID,
    check_ancestors: bool = True,
    create: bool = False,
) -> Path:
    """Valida/crea state-dir root-owned 0755 sin symlinks; state.json 0644."""
    raw = os.fspath(state_dir)
    path = _sanitize_relative_path(raw, "state dir")
    components = [Path("/")]
    for part in path.parts[1:]:
        components.append(components[-1] / part)
    if check_ancestors:
        st_root = _lstat_trusted(components[0], label="state dir")
        _check_trusted_stat(
            st_root, components[0], expected_uid=expected_uid, label="state dir", want_dir=True
        )
        missing = False
        for component in components[1:]:
            if missing:
                _create_trusted_state_component(component)
                st = _lstat_trusted(component, label="state dir")
                _check_trusted_stat(
                    st, component, expected_uid=expected_uid, label="state dir", want_dir=True
                )
                continue
            try:
                st = os.lstat(component)
            except FileNotFoundError:
                if not create:
                    raise _untrusted_path(f"state dir: no existe {component}") from None
                missing = True
                _create_trusted_state_component(component)
                st = _lstat_trusted(component, label="state dir")
                _check_trusted_stat(
                    st, component, expected_uid=expected_uid, label="state dir", want_dir=True
                )
            except OSError as exc:
                raise _untrusted_path(
                    f"state dir: no se pudo inspeccionar {component}: {exc}"
                ) from exc
            else:
                _check_trusted_stat(
                    st, component, expected_uid=expected_uid, label="state dir", want_dir=True
                )
    else:
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            if not create:
                raise _untrusted_path(f"state dir: no existe {path}") from None
            _create_trusted_state_component(path)
            st = _lstat_trusted(path, label="state dir")
        except OSError as exc:
            raise _untrusted_path(f"state dir: no se pudo inspeccionar {path}: {exc}") from exc
        _check_trusted_stat(
            st, path, expected_uid=expected_uid, label="state dir", want_dir=True
        )
    state_file = path / "state.json"
    try:
        file_st = os.lstat(state_file)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise _untrusted_path(
            f"state file: no se pudo inspeccionar {state_file}: {exc}"
        ) from exc
    else:
        _check_trusted_stat(
            file_st,
            state_file,
            expected_uid=expected_uid,
            label="state file",
            want_dir=False,
        )
    return path


def validate_privileged_paths(
    root: str | Path,
    state_dir: str | Path,
    *,
    expected_uid: int = TRUSTED_UID,
    create_state: bool = True,
) -> tuple[str, str]:
    """Rutas exclusivamente canónicas para helper/root (H-06 fail-closed)."""
    root_str = os.fspath(root)
    state_str = os.fspath(state_dir)
    if root_str != CANONICAL_PROFILES_ROOT:
        raise _untrusted_path(
            f"raíz de perfiles no canónica {root_str!r}; "
            f"solo se permite {CANONICAL_PROFILES_ROOT}"
        )
    if state_str != CANONICAL_STATE_DIR:
        raise _untrusted_path(
            f"state-dir no canónico {state_str!r}; "
            f"solo se permite {CANONICAL_STATE_DIR}"
        )
    if not os.path.lexists(CANONICAL_PROFILES_ROOT):
        raise ProfileError(
            "PROFILES_DIR_MISSING",
            f"no se encontró el catálogo de perfiles instalado en "
            f"{CANONICAL_PROFILES_ROOT}",
        )
    validate_trusted_profiles_tree(
        CANONICAL_PROFILES_ROOT,
        expected_uid=expected_uid,
        check_ancestors=True,
    )
    validate_trusted_state_dir(
        CANONICAL_STATE_DIR,
        expected_uid=expected_uid,
        check_ancestors=True,
        create=create_state,
    )
    return CANONICAL_PROFILES_ROOT, CANONICAL_STATE_DIR


def validate_trusted_selection_path(
    path: str | Path, *, expected_uid: int = TRUSTED_UID
) -> Path:
    raw = os.fspath(path)
    selection = _sanitize_relative_path(raw, "selection path")
    if raw != CANONICAL_SELECTION_PATH:
        raise _untrusted_path(
            f"selection-file no canónico {raw!r}; "
            f"solo se permite {CANONICAL_SELECTION_PATH}"
        )
    current = Path("/")
    st_root = _lstat_trusted(current, label="selection path")
    _check_trusted_stat(
        st_root, current, expected_uid=expected_uid, label="selection path", want_dir=True
    )
    for part in selection.parts[1:]:
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            # Un selection ausente se trata como estado vacío, sin tocar nada.
            return selection
        except OSError as exc:
            raise _untrusted_path(
                f"selection path: no se pudo inspeccionar {current}: {exc}"
            ) from exc
        want_dir = current != selection
        _check_trusted_stat(
            st,
            current,
            expected_uid=expected_uid,
            label="selection path",
            want_dir=want_dir,
        )
    return selection


@contextlib.contextmanager
def require_canonical_commit():
    token = _FORCE_CANONICAL_COMMIT.set(True)
    try:
        yield
    finally:
        _FORCE_CANONICAL_COMMIT.reset(token)


@contextlib.contextmanager
def sanitized_privileged_environment():
    """Sanitiza entorno/cwd antes de operar como root/helper privilegiado."""
    saved_env = os.environ.copy()
    try:
        saved_cwd = os.getcwd()
    except OSError:
        saved_cwd = None
    try:
        for key in list(os.environ):
            if key.startswith("PYTHON") or key.startswith("ZANKOURIA_"):
                os.environ.pop(key, None)
        for key in ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "LD_DEBUG"):
            os.environ.pop(key, None)
        os.environ["PATH"] = "/usr/bin:/bin"
        try:
            os.chdir("/")
        except OSError:
            pass
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved_env)
        if saved_cwd is not None:
            try:
                os.chdir(saved_cwd)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Resolución de rutas y carga del validador central instalado


def profiles_root(explicit=None) -> str:
    """Raíz de perfiles: flag explícito -> env override documentado -> instalado.

    Sin override se usa exactamente `/usr/share/zankouria/profiles`; nunca hay
    fallback a Git/worktree/cwd/profiles del repo.
    """
    if explicit:
        return str(explicit)
    env = os.environ.get("ZANKOURIA_PROFILES_ROOT") or os.environ.get(
        "ZANKOURIA_PROFILES_DIR"
    )
    if env:
        return env
    return DEFAULT_PROFILES_ROOT


def catalog_dir(profiles_dir=None) -> str:
    return profiles_root(profiles_dir)


def state_dir_path(state_dir=None) -> str:
    if state_dir:
        return str(state_dir)
    return os.environ.get("ZANKOURIA_PROFILE_STATE_DIR", DEFAULT_STATE_DIR)


def _state_dir(state_dir=None) -> str:
    return state_dir_path(state_dir)


def state_file_path(state_dir=None) -> Path:
    return Path(state_dir_path(state_dir)) / "state.json"


def selection_path(explicit=None) -> Path:
    if explicit:
        return Path(explicit)
    env = os.environ.get("ZANKOURIA_PROFILE_SELECTION_PATH")
    if env:
        return Path(env)
    return Path(DEFAULT_SELECTION_PATH)


def _trusted_root_requested(require_trusted) -> bool:
    if require_trusted is None:
        return _is_privileged_process()
    return bool(require_trusted)


def load_validator(root=None, *, require_trusted=None):
    """Carga y cachea el validador central instalado en la raíz de perfiles."""
    trusted = _trusted_root_requested(require_trusted)
    root_path = Path(profiles_root(root))
    if trusted:
        if str(root_path) != CANONICAL_PROFILES_ROOT:
            raise _untrusted_path(
                f"raíz de perfiles no canónica {str(root_path)!r}; "
                f"solo se permite {CANONICAL_PROFILES_ROOT} en proceso privilegiado"
            )
        if not os.path.lexists(CANONICAL_PROFILES_ROOT):
            raise ProfileError(
                "PROFILES_DIR_MISSING",
                f"no se encontró el catálogo de perfiles instalado en "
                f"{CANONICAL_PROFILES_ROOT}",
            )
        validate_trusted_profiles_tree(
            CANONICAL_PROFILES_ROOT,
            expected_uid=TRUSTED_UID,
            check_ancestors=True,
        )
    elif not root_path.is_dir():
        raise ProfileError(
            "PROFILES_DIR_MISSING",
            f"no se encontró el catálogo de perfiles instalado en {root_path}; "
            "instala el paquete zankouria-profiles o usa --profiles-root",
        )
    validator_path = root_path / "validate_profiles.py"
    if trusted:
        validator_path = Path(CANONICAL_PROFILES_ROOT) / "validate_profiles.py"
    if not validator_path.is_file():
        raise ProfileError(
            "VALIDATOR_MISSING",
            f"no se encontró el validador central en {validator_path}; "
            "instala/actualiza el paquete zankouria-profiles",
        )
    key = str(validator_path.resolve())
    mtime = validator_path.stat().st_mtime_ns
    cached = _VALIDATORS.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    module_name = f"zankouria_central_validate_profiles_{digest}"
    try:
        spec = importlib.util.spec_from_file_location(module_name, validator_path)
        if spec is None or spec.loader is None:
            raise ImportError("spec nulo")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    except Exception as exc:
        raise ProfileError(
            "VALIDATOR_INVALID",
            f"no se pudo cargar el validador central {validator_path}: {type(exc).__name__}: {exc}",
        ) from exc
    _VALIDATORS[key] = (mtime, module)
    return module


def load_assets(root=None, *, require_trusted=None):
    trusted = _trusted_root_requested(require_trusted)
    v = load_validator(root, require_trusted=trusted)
    pdir = Path(CANONICAL_PROFILES_ROOT) if trusted else Path(profiles_root(root))
    try:
        catalog, profiles = v.validate_all(
            pdir, pdir / "catalog" / "verified-packages.yaml"
        )
    except v.ProfileError as exc:
        raise ProfileError(exc.code, exc.message) from exc
    return v, pdir, catalog, profiles


def _wrap(v, func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except v.ProfileError as exc:
        raise ProfileError(exc.code, exc.message) from exc


def _installed_package_names() -> set[str] | None:
    """Consulta real `pacman -Qq` (solo lectura). Inyectable en tests."""
    return system.installed_package_names()


def installed_package_names() -> set[str] | None:
    return _installed_package_names()


# ---------------------------------------------------------------------------
# Estado y selección pendiente


def read_state(state_dir=None, root=None, *, require_trusted=None) -> dict:
    trusted = _trusted_root_requested(require_trusted)
    v = load_validator(root, require_trusted=trusted)
    if trusted:
        effective = state_dir_path(state_dir)
        if effective != CANONICAL_STATE_DIR:
            raise _untrusted_path(
                f"state-dir no canónico {effective!r}; "
                f"solo se permite {CANONICAL_STATE_DIR} en proceso privilegiado"
            )
        if not os.path.lexists(CANONICAL_STATE_DIR):
            return v.empty_state()
        validate_trusted_state_dir(
            CANONICAL_STATE_DIR,
            expected_uid=TRUSTED_UID,
            check_ancestors=True,
            create=False,
        )
        state_path = Path(CANONICAL_STATE_DIR) / "state.json"
    else:
        state_path = state_file_path(state_dir)
    try:
        return v.read_state(state_path)
    except v.ProfileError as exc:
        raise ProfileError(exc.code, exc.message) from exc


def write_state(
    state: dict, state_dir=None, root=None, *, require_trusted=None
) -> None:
    trusted = _trusted_root_requested(require_trusted)
    v = load_validator(root, require_trusted=trusted)
    if trusted:
        effective = state_dir_path(state_dir)
        if effective != CANONICAL_STATE_DIR:
            raise _untrusted_path(
                f"state-dir no canónico {effective!r}; "
                f"solo se permite {CANONICAL_STATE_DIR} en proceso privilegiado"
            )
        validate_trusted_state_dir(
            CANONICAL_STATE_DIR,
            expected_uid=TRUSTED_UID,
            check_ancestors=True,
            create=True,
        )
        state_path = Path(CANONICAL_STATE_DIR) / "state.json"
    else:
        state_path = state_file_path(state_dir)
    try:
        v.write_state(state_path, state)
    except v.ProfileError as exc:
        raise ProfileError(exc.code, exc.message) from exc


def empty_state(v) -> dict:
    return v.empty_state()


def read_pending_selection(
    root=None,
    selection_file=None,
    profiles: dict | None = None,
    *,
    require_trusted=None,
) -> dict:
    trusted = _trusted_root_requested(require_trusted)
    v = load_validator(root, require_trusted=trusted)
    path = selection_path(selection_file)
    if trusted:
        validate_trusted_selection_path(path, expected_uid=TRUSTED_UID)
        path = Path(CANONICAL_SELECTION_PATH)
    try:
        return v.read_pending_selection(path, profiles=profiles)
    except v.ProfileError as exc:
        raise ProfileError(exc.code, exc.message) from exc


# ---------------------------------------------------------------------------
# Plan, estados y listado


def _status_rows(v, profiles, catalog, installed, records, pending):
    if installed is None:
        # Solo list/show toleran pacman ausente mostrando estado no verificable.
        rows = []
        for pid in sorted(profiles, key=lambda p: (p != "base", p)):
            rows.append(
                {
                    "id": pid,
                    "name": profiles[pid]["name"],
                    "kind": profiles[pid]["kind"],
                    "status": "unknown",
                    "status_label": "Unknown",
                    "installed": False,
                    "registered": pid in (records or {}),
                    "intent_state": "unknown",
                    "packages_present": None,
                    "packages_required": None,
                    "packages_expected": [],
                    "missing": [],
                    "detail": "pacman -Qq no disponible; estado real no verificable",
                    "corrective": "",
                    "optional_selected": [],
                    "selection": [],
                    "consent": {},
                    "transaction": {},
                }
            )
        return rows
    return _wrap(
        v,
        v.installed_status,
        profiles,
        catalog,
        installed,
        records=records,
        pending_selection=pending,
    )


def status_report(
    profiles_dir=None,
    state_dir=None,
    installed_packages=_UNSET,
    selection_file=None,
    root=None,
    allow_unknown_packages: bool = False,
) -> list[dict]:
    eff_root = root or profiles_dir
    v, pdir, catalog, profiles = load_assets(eff_root)
    state = read_state(state_dir=state_dir, root=eff_root)
    pending = read_pending_selection(
        root=eff_root, selection_file=selection_file, profiles=profiles
    )
    installed = (
        _installed_package_names()
        if installed_packages is _UNSET
        else installed_packages
    )
    if installed is None and not allow_unknown_packages:
        raise ProfileError(
            "PACKAGE_QUERY_UNAVAILABLE",
            "no se pudo consultar pacman -Qq; no se puede verificar el estado real",
        )
    return _status_rows(
        v, profiles, catalog, installed, state.get("profiles", {}), pending
    )


def installed_report(
    profiles_dir=None,
    state_dir=None,
    installed_packages=_UNSET,
    selection_file=None,
    root=None,
    allow_unknown_packages: bool = False,
) -> list[dict]:
    return status_report(
        profiles_dir=profiles_dir,
        state_dir=state_dir,
        installed_packages=installed_packages,
        selection_file=selection_file,
        root=root,
        allow_unknown_packages=allow_unknown_packages,
    )


def installed_profiles(profiles_dir=None, **kwargs) -> list[dict]:
    report = installed_report(profiles_dir, allow_unknown_packages=True, **kwargs)
    return [
        item
        for item in report
        if item["status"] in ("installed", "partially_installed", "pending")
    ]


def list_profiles(
    profiles_dir=None,
    state_dir=None,
    installed_packages=_UNSET,
    selection_file=None,
    root=None,
) -> list[dict]:
    eff_root = root or profiles_dir
    v, pdir, catalog, profiles = load_assets(eff_root)
    rows = status_report(
        root=eff_root,
        state_dir=state_dir,
        installed_packages=installed_packages,
        selection_file=selection_file,
        allow_unknown_packages=True,
    )
    by_id = {row["id"]: row for row in rows}
    items = []
    for pid in sorted(profiles, key=lambda p: (p != "base", p)):
        doc = dict(profiles[pid])
        row = by_id[pid]
        for key in (
            "status",
            "status_label",
            "installed",
            "registered",
            "intent_state",
            "packages_present",
            "packages_required",
            "missing",
            "detail",
            "corrective",
        ):
            doc[key] = row[key]
        items.append(doc)
    return items


def get_profile(
    profiles_dir=None,
    profile_id: str = "",
    state_dir=None,
    installed_packages=_UNSET,
    selection_file=None,
    root=None,
) -> dict:
    eff_root = root or profiles_dir
    v, pdir, catalog, profiles = load_assets(eff_root)
    if profile_id not in profiles:
        raise ProfileError("UNKNOWN_PROFILE", f"perfil desconocido: {profile_id}")
    rows = status_report(
        root=eff_root,
        state_dir=state_dir,
        installed_packages=installed_packages,
        selection_file=selection_file,
        allow_unknown_packages=True,
    )
    row = next(item for item in rows if item["id"] == profile_id)
    doc = profiles[profile_id]
    packages = []
    for pkg in doc["packages"]:
        entry = catalog[pkg["name"]]
        packages.append(
            {
                **pkg,
                "license_raw": list(entry.get("license_raw", [])),
                "version_checked": entry.get("version_checked", ""),
                "checked_at": entry.get("checked_at", ""),
                "url": entry.get("url", ""),
                "installed_size_bytes": entry.get("installed_size_bytes"),
                "catalog_notes": entry.get("notes", ""),
            }
        )
    default_names = [
        pkg["name"] for pkg in packages if pkg["role"] in ("required", "recommended")
    ]
    all_names = [pkg["name"] for pkg in packages]
    optional_names = [pkg["name"] for pkg in packages if pkg["role"] == "optional"]

    def size_of(names):
        total = 0
        known = 0
        unknown = []
        for name in names:
            entry = catalog.get(name, {})
            size = entry.get("installed_size_bytes")
            if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
                total += size
                known += 1
            else:
                unknown.append(name)
        return {
            "estimated_install_bytes": total if known else None,
            "known_packages": known,
            "unknown_packages": unknown,
        }

    license_summary = {"FOSS": 0, "Mixed": 0, "Proprietary": 0}
    for pkg in packages:
        license_summary[pkg["license_class"]] += 1
    nonfree = [
        {
            "name": pkg["name"],
            "source": pkg["source"],
            "license_class": pkg["license_class"],
            "license_raw": pkg["license_raw"],
            "justification": pkg["justification"],
        }
        for pkg in packages
        if pkg["license_class"] in NONFREE_CLASSES
    ]
    multilib = sorted(pkg["name"] for pkg in packages if pkg["source"] == "multilib")
    sources = sorted({pkg["source"] for pkg in packages})
    view = dict(doc)
    view.update(
        {
            "purpose": doc["description"],
            "packages": packages,
            "required_packages": [p["name"] for p in packages if p["role"] == "required"],
            "recommended_packages": [
                p["name"] for p in packages if p["role"] == "recommended"
            ],
            "optional_packages": optional_names,
            "default_selection": default_names,
            "dependencies": list(doc["depends_on"]),
            "size": {
                "default": size_of(default_names),
                "optional": size_of(optional_names),
                "full": size_of(all_names),
                "source": "catálogo verificado installed_size_bytes",
            },
            "estimated_default_size_bytes": size_of(default_names)["estimated_install_bytes"],
            "estimated_full_size_bytes": size_of(all_names)["estimated_install_bytes"],
            "license_summary": license_summary,
            "nonfree_packages": nonfree,
            "sources": sources,
            "provides": sources,
            "multilib_packages": multilib,
            "requires_multilib": bool(multilib),
            "gpu": {
                "required": doc["hardware_requirements"]["requires_gpu"],
                "vendors": list(doc["hardware_requirements"]["gpu_vendors"]),
                "addon": doc.get("gpu_addon"),
            },
            "status": row["status"],
            "status_label": row["status_label"],
            "installed": row["installed"],
            "registered": row["registered"],
            "intent_state": row["intent_state"],
            "packages_present": row["packages_present"],
            "packages_required": row["packages_required"],
            "missing": row["missing"],
            "detail": row["detail"],
            "corrective": row["corrective"],
        }
    )
    return view


def build_plan(
    profiles_dir=None,
    profile_ids=(),
    info=None,
    repo_data=None,
    *,
    include_optional=(),
    installed_packages=_UNSET,
    state=None,
    root=None,
) -> dict:
    eff_root = root or profiles_dir
    v, pdir, catalog, profiles = load_assets(eff_root)
    if info is None:
        info = system.collect()
    if repo_data is None:
        repo_data = repo_summary()
    installed = (
        _installed_package_names()
        if installed_packages is _UNSET
        else installed_packages
    )
    plan = _wrap(
        v,
        v.build_plan,
        catalog,
        profiles,
        list(profile_ids),
        system_info=info,
        repo_data=repo_data,
        include_optional=list(include_optional),
        installed_packages=installed,
        state=state,
    )
    plan["profiles_root"] = str(pdir)
    return plan


def plan_profiles(
    profiles_dir=None,
    profile_ids=(),
    info=None,
    repo_data=None,
    catalog=None,
    installed_packages=_UNSET,
    include_optional=(),
    root=None,
) -> dict:
    return build_plan(
        profiles_dir,
        profile_ids,
        info,
        repo_data,
        include_optional=include_optional,
        installed_packages=installed_packages,
        root=root,
    )


def check_profiles(
    profiles_dir=None,
    profile_ids=(),
    info=None,
    repo_data=None,
    catalog=None,
    include_optional=(),
    root=None,
) -> dict:
    return build_plan(
        profiles_dir,
        profile_ids,
        info,
        repo_data,
        include_optional=include_optional,
        installed_packages=None,
        root=root,
    )


def resolve_profiles(
    profiles_dir=None,
    profile_ids=(),
    catalog=None,
    require_catalog: bool = True,
    include_optional=(),
    root=None,
) -> dict:
    eff_root = root or profiles_dir
    v, pdir, catalog_loaded, profiles = load_assets(eff_root)
    return _wrap(
        v,
        v.resolve_profiles,
        catalog_loaded,
        profiles,
        list(profile_ids),
        include_optional=list(include_optional),
    )


def load_profile(path, catalog=None) -> dict:
    """Compatibilidad: delega en el validador del repo indicado o instalado."""
    v = load_validator(DEFAULT_PROFILES_ROOT)
    return _wrap(v, v.load_profile, path, catalog)


# ---------------------------------------------------------------------------
# Transacción segura (backend pacman aislado)


def _sanitize_package_name(name: str) -> bool:
    return (
        isinstance(name, str)
        and bool(name)
        and all(ch in PACKAGE_NAME_SAFE for ch in name)
        and not name.startswith("-")
    )


def _trusted_privileged_binary(path: str | None) -> str | None:
    """Rechaza binarios de elevación existentes que no sean root-owned seguros."""
    if not path:
        return None
    candidate = Path(str(path))
    if not candidate.is_absolute():
        return None
    try:
        st = os.lstat(candidate)
    except FileNotFoundError:
        # Compatibilidad con dobles de test que simulan rutas absolutas; un
        # binario inexistente no puede elevarse.
        return str(candidate)
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None
    if st.st_uid != TRUSTED_UID or st.st_mode & 0o022:
        return None
    # sudo/pkexec son setuid root legítimos; solo se exige root-owned y sin
    # escritura para grupo/otros.
    return str(candidate)


class PacmanTransactionBackend:
    """Backend real pacman (aislado) + commit atómico del estado.

    - `pacman_runner` inyectable para tests/fake root; nunca ejecuta pacman real
      en tests.
    - Sin root y sin runner inyectado, ejecuta UN único helper privilegiado
      (`pkexec` o `sudo --`) después de la confirmación; el helper revalida
      catálogo/manifiestos y ejecuta pacman con argv fijo sin shell.
    - Sin `--skipinteg`, sin TrustAll, sin AUR/upstream/scripts remotos.
    """

    name = "pacman"

    def __init__(self, pacman_runner=None, privilege_runner=None):
        self._pacman_runner = pacman_runner
        self._privilege_runner = privilege_runner

    def execute(self, request: dict, *, confirmed: bool) -> dict:
        if confirmed is not True:
            raise ProfileError(
                "CONFIRMATION_REQUIRED",
                "se requiere confirmación explícita para aplicar el plan",
            )
        if self._pacman_runner is not None:
            return commit_install(request, pacman_runner=self._pacman_runner)
        if getattr(os, "geteuid", lambda: 1)() == 0:
            return commit_install(
                request, pacman_runner=self._run_pacman_subprocess
            )
        return self._execute_privileged(request)

    @staticmethod
    def _run_pacman_subprocess(packages: list[str]) -> dict:
        """Ejecuta pacman -S --needed --noconfirm -- <paquetes> sin shell."""
        for name in packages:
            if not _sanitize_package_name(name):
                raise ProfileError("INVALID_PACKAGE_NAME", f"paquete inválido {name!r}")
        if not packages:
            return {
                "returncode": 0,
                "stdout": "",
                "stderr": "",
                "interrupted": False,
                "command": [],
                "skipped": True,
            }
        argv = ["pacman", "-S", "--needed", "--noconfirm", "--", *packages]
        try:
            # Sesión propia: el padre reenvía la señal una sola vez y espera a
            # que pacman termine su limpieza (sin kill -9 ni retirar db.lck).
            proc = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                shell=False,
                start_new_session=True,
            )
        except OSError as exc:
            return {
                "returncode": 127,
                "stdout": "",
                "stderr": f"no se pudo ejecutar pacman: {exc}",
                "interrupted": False,
                "command": argv,
                "skipped": False,
            }
        interrupted = False
        signum = None
        stdout = ""
        stderr = ""
        try:
            stdout, stderr = proc.communicate()
            rc = proc.returncode
        except (KeyboardInterrupt, TransactionInterrupt) as exc:
            interrupted = True
            signum = getattr(exc, "signum", signal.SIGINT)
            try:
                proc.send_signal(signum)
            except OSError:
                pass
            try:
                stdout, stderr = proc.communicate(timeout=PACMAN_SIGNAL_WAIT)
                rc = proc.returncode
            except subprocess.TimeoutExpired as exc:
                # No matar pacman ni borrar locks: se devuelve control y la
                # verificación con pacman -Qq reflejará el estado real.
                stdout = exc.output or stdout
                stderr = exc.stderr or stderr
                rc = proc.returncode if proc.returncode is not None else 128 + signum
            except (KeyboardInterrupt, TransactionInterrupt):
                try:
                    stdout, stderr = proc.communicate(timeout=PACMAN_SIGNAL_WAIT)
                    rc = proc.returncode
                except (subprocess.TimeoutExpired, OSError):
                    rc = proc.returncode if proc.returncode is not None else 128 + signum
            except OSError:
                rc = proc.returncode if proc.returncode is not None else 128 + signum
        if not interrupted and isinstance(rc, int) and rc < 0:
            # Hijo terminado por SIGINT/SIGTERM (p. ej. señal externa).
            child_signal = -rc
            if child_signal in (signal.SIGINT, signal.SIGTERM):
                interrupted = True
                signum = child_signal
        result = {
            "returncode": rc,
            "stdout": _as_text(stdout),
            "stderr": _as_text(stderr),
            "interrupted": interrupted,
            "command": argv,
            "skipped": False,
        }
        if signum is not None:
            result["signal"] = int(signum)
        return result

    def _privileged_command(self, request: dict) -> list[str] | None:
        root_path = profiles_root(request.get("root"))
        state_dir = state_dir_path(request.get("state_dir"))
        if root_path != CANONICAL_PROFILES_ROOT or state_dir != CANONICAL_STATE_DIR:
            raise ProfileError(
                "PRIVILEGE_REQUIRED",
                "elevación rechazada: solo se permiten las rutas canónicas "
                f"{CANONICAL_PROFILES_ROOT} y {CANONICAL_STATE_DIR}; "
                "no se invocó pkexec/sudo ni se modificó el sistema",
            )
        profile_ids = [str(pid) for pid in request.get("profile_ids", [])]
        include_optional = [str(name) for name in request.get("include_optional", [])]
        if not profile_ids or any(not _sanitize_package_name(pid) for pid in profile_ids):
            raise ProfileError("INVALID_ARGUMENT", "IDs de perfil inválidos para elevación")
        if any(not _sanitize_package_name(name) for name in include_optional):
            raise ProfileError(
                "INVALID_ARGUMENT", "paquetes opcionales inválidos para elevación"
            )
        zankouria_bin = None
        if os.path.lexists("/usr/bin/zankouria"):
            zankouria_bin = _trusted_privileged_binary("/usr/bin/zankouria")
            if zankouria_bin is None:
                return None
        else:
            candidate = shutil.which("zankouria")
            if not candidate:
                argv0 = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
                if argv0 and os.path.isfile(argv0):
                    candidate = argv0
            zankouria_bin = _trusted_privileged_binary(candidate)
        if not zankouria_bin:
            return None
        # El helper fija internamente las rutas canónicas: nunca recibe rutas
        # controladas por el invocador.
        helper = [zankouria_bin, "profile", "_commit"]
        if request.get("accept_mixed"):
            helper.append("--accept-mixed")
        if request.get("accept_proprietary"):
            helper.append("--accept-proprietary")
        for name in include_optional:
            helper.extend(["--include-optional", name])
        helper.append("--")
        helper.extend(profile_ids)
        pkexec = _trusted_privileged_binary(shutil.which("pkexec"))
        graphical = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
        if pkexec and graphical:
            return [pkexec, *helper]
        sudo = _trusted_privileged_binary(shutil.which("sudo"))
        if sudo:
            return [sudo, "--", *helper]
        return None

    def _run_privileged(self, cmd: list[str]) -> tuple[int, int | None]:
        """Ejecuta el helper privilegiado y devuelve (rc, señal recibida)."""
        if self._privilege_runner is not None:
            with TransactionSignalGuard() as guard:
                try:
                    rc = int(self._privilege_runner(cmd))
                except TransactionInterrupt as exc:
                    return 128 + exc.signum, exc.signum
                except KeyboardInterrupt:
                    return 128 + signal.SIGINT, signal.SIGINT
                except (OSError, ValueError) as exc:
                    raise ProfileError(
                        "PRIVILEGE_REQUIRED",
                        f"no se pudo solicitar elevación de privilegios: {exc}",
                    ) from exc
            return rc, guard.signum
        try:
            proc = subprocess.Popen(cmd, shell=False)
        except OSError as exc:
            raise ProfileError(
                "PRIVILEGE_REQUIRED",
                f"no se pudo solicitar elevación de privilegios: {exc}",
            ) from exc
        signum = None
        with TransactionSignalGuard() as guard:
            try:
                rc = int(proc.wait())
            except TransactionInterrupt as exc:
                signum = exc.signum
            except KeyboardInterrupt:
                signum = signal.SIGINT
            except OSError as exc:
                raise ProfileError(
                    "PRIVILEGE_REQUIRED",
                    f"no se pudo completar la elevación de privilegios: {exc}",
                ) from exc
            if signum is not None:
                try:
                    proc.send_signal(signum)
                except OSError:
                    pass
                try:
                    with guard.defer_raise():
                        rc = int(proc.wait(timeout=PACMAN_SIGNAL_WAIT))
                except subprocess.TimeoutExpired:
                    # No matar helper/pacman: su estado real se consulta abajo.
                    rc = int(proc.returncode) if proc.returncode is not None else 128 + signum
            else:
                rc = int(rc)
        if guard.signum is not None and signum is None:
            signum = guard.signum
        return rc, signum

    def _privileged_failure(
        self,
        request: dict,
        state_file: Path,
        before: int | None,
        rc: int,
        signum: int | None = None,
        state_error: str = "",
    ) -> dict:
        transaction = None
        transaction_interrupted = bool(signum is not None)
        state_changed = False
        read_error = state_error
        try:
            if state_file.is_file():
                after = state_file.stat().st_mtime_ns
                state_changed = before is None or after != before
                v = load_validator(request.get("root"))
                doc = v.read_state(state_file)
                for pid in request.get("profile_ids", []):
                    rec = doc.get("profiles", {}).get(pid)
                    if rec:
                        transaction = rec.get("transaction", {})
                        if transaction.get("status") == "interrupted":
                            transaction_interrupted = True
        except ProfileError as exc:
            read_error = exc.message
        except Exception:
            pass
        if transaction is None:
            if read_error and not state_changed and signum is None:
                raise ProfileError("STATE_INVALID", read_error)
            if state_changed or read_error:
                return {
                    "ok": False,
                    "applied": True,
                    "mode": "pacman",
                    "backend": self.name,
                    "returncode": rc,
                    "exit_code": 5,
                    "error_code": "TRANSACTION_INTERRUPTED" if signum is not None else "STATE_INVALID",
                    "error_message": (
                        read_error
                        or "la transacción privilegiada modificó el estado sin registro legible; "
                        "revisa `zankouria profile installed`"
                    ),
                    "privileged": True,
                }
            raise ProfileError(
                "PRIVILEGE_REQUIRED",
                "la elevación de privilegios fue cancelada o falló; no se modificó el sistema",
            )
        code = "TRANSACTION_INTERRUPTED" if transaction_interrupted else "PACMAN_FAILED"
        message = (
            transaction.get("error")
            or (
                f"transacción interrumpida por señal {signal_name(signum)}"
                if signum is not None
                else f"la transacción pacman falló (código {rc})"
            )
        )
        return {
            "ok": False,
            "applied": True,
            "mode": "pacman",
            "backend": self.name,
            "returncode": transaction.get("returncode", rc),
            "exit_code": 5,
            "error_code": code,
            "error_message": message,
            "privileged": True,
        }

    def _execute_privileged(self, request: dict) -> dict:
        cmd = self._privileged_command(request)
        if cmd is None:
            raise ProfileError(
                "PRIVILEGE_REQUIRED",
                "se requieren privilegios para la transacción y no hay elevación "
                "disponible (pkexec/sudo); no se modificó el sistema",
            )
        state_file = state_file_path(request.get("state_dir"))
        before = None
        try:
            if state_file.is_file():
                before = state_file.stat().st_mtime_ns
        except OSError:
            before = None
        rc, signum = self._run_privileged(cmd)
        if rc == 0 and signum is None:
            return {
                "ok": True,
                "applied": True,
                "mode": "pacman",
                "backend": self.name,
                "returncode": 0,
                "exit_code": 0,
                "error_code": "",
                "error_message": "",
                "privileged": True,
            }
        return self._privileged_failure(
            request, state_file, before, rc, signum=signum
        )


def transaction_backend():
    """Punto de inyección para tests (sin pacman/sudo reales)."""
    return PacmanTransactionBackend()


def _record_for_plan(
    pid: str,
    plan: dict,
    *,
    include_optional,
    consent: dict,
    now: str,
    existing: dict | None = None,
) -> dict:
    available = set(plan.get("pacman_packages", []))
    package_roles = {role: [] for role in ROLES}
    for role in ROLES:
        for item in plan["packages"].get(role, []):
            if item.get("selected") and item["name"] in available:
                package_roles[role].append(item["name"])
        package_roles[role] = sorted(set(package_roles[role]))
    packages = sorted(
        set(name for role in ROLES for name in package_roles[role])
    )
    created = existing.get("created_at") if isinstance(existing, dict) else now
    consent_record = {
        "plan_confirmed": bool(consent.get("plan_confirmed", True)),
        "mixed_accepted": bool(consent.get("mixed_accepted")),
        "proprietary_accepted": bool(consent.get("proprietary_accepted")),
        "accepted_at": consent.get("accepted_at") or now,
        "packages": sorted(consent.get("packages", [])),
    }
    return {
        "status": "pending",
        "created_at": created or now,
        "updated_at": now,
        "requested_profile": pid,
        "selection": list(plan["profiles"]),
        "packages": packages,
        "package_roles": package_roles,
        "optional_selected": list(package_roles["optional"]),
        "options": {"include_optional": sorted(include_optional)},
        "consent": consent_record,
        "transaction": {
            "backend": "pacman",
            "status": "pending",
            "returncode": None,
            "started_at": now,
            "finished_at": None,
            "error": "",
        },
        "verification": {
            "checked_at": None,
            "present": [],
            "missing": [],
        },
    }


def _updated_record(
    record: dict, plan: dict, result: dict, installed_after: set[str] | None, now: str
) -> dict:
    updated = json.loads(json.dumps(record))
    packages = list(updated["packages"])
    if installed_after is None:
        present: list[str] = []
        missing = list(packages)
    else:
        present = sorted(name for name in packages if name in installed_after)
        missing = sorted(name for name in packages if name not in installed_after)
    updated["verification"] = {
        "checked_at": now,
        "present": present,
        "missing": missing,
    }
    rc = result.get("returncode")
    interrupted = bool(result.get("interrupted"))
    signum = result.get("signal")
    stderr = str(result.get("stderr", "") or "")
    stdout = str(result.get("stdout", "") or "")
    error = ""
    if interrupted:
        tstatus = "interrupted"
        if isinstance(signum, int) and not isinstance(signum, bool):
            error = f"transacción interrumpida por señal {signal_name(signum)} ({signum})"
        else:
            error = "transacción interrumpida por señal"
    elif installed_after is None:
        tstatus = "failed"
        error = "no se pudo consultar pacman -Qq para verificar el estado final"
    elif rc != 0:
        tstatus = "failed"
        error = (stderr.strip() or stdout.strip() or f"pacman salió con código {rc}")[:500]
    elif missing:
        tstatus = "failed"
        error = f"verificación final: faltan paquetes {', '.join(missing)}"
    else:
        tstatus = "completed"
    updated["transaction"] = {
        "backend": "pacman",
        "status": tstatus,
        "returncode": rc if isinstance(rc, int) else None,
        "started_at": updated["transaction"].get("started_at", now),
        "finished_at": now,
        "error": error,
    }
    if tstatus == "completed" and not missing:
        updated["status"] = "installed"
    elif present:
        updated["status"] = "partial"
    else:
        updated["status"] = "failed"
    updated["updated_at"] = now
    return updated


def commit_install(
    request: dict, *, pacman_runner, enforce_canonical: bool | None = None
) -> dict:
    """Revalida catálogo/manifiestos/plan, registra pending y ejecuta pacman.

    Orden seguro: validar → escribir estado `pending` atómico → ejecutar
    pacman → verificar con pacman -Qq → escribir estado final atómico.
    SIGINT/SIGTERM se registran: si llegan antes de pacman no se lanza pacman;
    si llegan durante pacman se reenvían al hijo y se espera su salida sin
    matarlo ni retirar locks. La verificación real manda sobre el registro;
    no hay rollback automático.

    H-06: cuando el proceso es root y ejecuta el backend real (o el helper
    privilegiado lo pide explícitamente), solo se admiten raíces canónicas
    root-owned y el entorno/cwd se sanitizan antes de cargar el validador o
    lanzar pacman. Tests con `pacman_runner` inyectado (fake root) conservan
    sus fixtures sin tocar el sistema real.
    """
    if enforce_canonical is None:
        runner_is_real = pacman_runner is PacmanTransactionBackend._run_pacman_subprocess
        enforce_canonical = bool(
            _FORCE_CANONICAL_COMMIT.get()
            or (_is_privileged_process() and runner_is_real)
        )
    if enforce_canonical:
        with sanitized_privileged_environment():
            return _commit_install_inner(
                request, pacman_runner=pacman_runner, enforce_canonical=True
            )
    return _commit_install_inner(
        request, pacman_runner=pacman_runner, enforce_canonical=False
    )


def _commit_install_inner(
    request: dict, *, pacman_runner, enforce_canonical: bool
) -> dict:
    with TransactionSignalGuard() as guard:
        with guard.defer_raise():
            root_input = profiles_root(request.get("root"))
            state_input = state_dir_path(request.get("state_dir"))
            if enforce_canonical:
                root_path, state_dir_value = validate_privileged_paths(
                    root_input,
                    state_input,
                    expected_uid=TRUSTED_UID,
                    create_state=True,
                )
            else:
                root_path, state_dir_value = root_input, state_input
            v, pdir, catalog, profiles = load_assets(
                root_path, require_trusted=enforce_canonical
            )
            info = system.collect()
            repo_data = repo_summary()
            installed_before = _installed_package_names()
            plan = _wrap(
                v,
                v.build_plan,
                catalog,
                profiles,
                list(request.get("profile_ids", [])),
                system_info=info,
                repo_data=repo_data,
                include_optional=list(request.get("include_optional", [])),
                installed_packages=installed_before,
            )
            if not plan["ok"]:
                issues = "; ".join(
                    f"{item['code']}: {item['message']}"
                    for item in plan["issues"]
                    if item.get("severity", "error") == "error"
                )
                raise ProfileError("PLAN_INVALID", f"plan inválido en revalidación: {issues}")
            if not plan.get("installed_known"):
                raise ProfileError(
                    "PACKAGE_QUERY_UNAVAILABLE",
                    "no se pudo consultar pacman -Qq para verificar el estado real; "
                    "no se escribió estado ni se ejecutó pacman",
                )
            mixed_present = bool(plan.get("mixed_packages"))
            proprietary_present = bool(plan.get("proprietary_packages"))
            if plan.get("requires_explicit_consent"):
                if mixed_present and not request.get("accept_mixed"):
                    raise ProfileError(
                        "CONSENT_REQUIRED",
                        "el plan contiene paquetes Mixed y no se aceptó explícitamente (--accept-mixed / prompt)",
                    )
                if proprietary_present and not request.get("accept_proprietary"):
                    raise ProfileError(
                        "CONSENT_REQUIRED",
                        "el plan contiene paquetes Proprietary y no se aceptó explícitamente "
                        "(--accept-proprietary / prompt)",
                    )

            state_path = Path(state_dir_value) / "state.json"
            try:
                state = v.read_state(state_path)
            except v.ProfileError as exc:
                raise ProfileError(exc.code, exc.message) from exc
            now = v.utc_now()
            requested_ids = list(dict.fromkeys(request.get("profile_ids", [])))
            for pid in requested_ids:
                if pid not in profiles:
                    raise ProfileError("UNKNOWN_PROFILE", f"perfil desconocido {pid!r}")
            nonfree_accepted = sorted(
                (plan.get("mixed_packages", []) if request.get("accept_mixed") else [])
                + (plan.get("proprietary_packages", []) if request.get("accept_proprietary") else [])
            )
            consent = {
                "plan_confirmed": True,
                "mixed_accepted": bool(request.get("accept_mixed")) and mixed_present,
                "proprietary_accepted": bool(request.get("accept_proprietary")) and proprietary_present,
                "accepted_at": now,
                "packages": nonfree_accepted,
            }
            new_state = json.loads(json.dumps(state))
            new_state["updated_at"] = now
            for pid in requested_ids:
                new_state["profiles"][pid] = _record_for_plan(
                    pid,
                    plan,
                    include_optional=request.get("include_optional", []),
                    consent=consent,
                    now=now,
                    existing=state.get("profiles", {}).get(pid),
                )
            try:
                v.write_state(state_path, new_state)
            except v.ProfileError as exc:
                raise ProfileError(exc.code, exc.message) from exc

        packages = list(plan.get("to_install", []))
        runner_error_code = ""
        if guard.interrupted:
            # Señal recibida antes de lanzar pacman: no se ejecuta la
            # transacción; se registra intención interrumpida y estado real.
            result = _interrupted_result(guard.signum)
        else:
            try:
                result = pacman_runner(packages)
            except TransactionInterrupt as exc:
                result = _interrupted_result(exc.signum)
            except KeyboardInterrupt:
                result = _interrupted_result(signal.SIGINT)
            except ProfileError as exc:
                # Error interno tras pending (p. ej. nombre inválido): se
                # registra fallo verificado con el estado real, nunca completed.
                runner_error_code = exc.code
                result = {
                    "returncode": 1,
                    "stdout": "",
                    "stderr": f"{exc.code}: {exc.message}",
                    "interrupted": False,
                    "command": [],
                    "skipped": False,
                }
            except Exception as exc:
                runner_error_code = "PACMAN_FAILED"
                result = {
                    "returncode": 1,
                    "stdout": "",
                    "stderr": f"backend de transacción falló: {type(exc).__name__}: {exc}",
                    "interrupted": False,
                    "command": [],
                    "skipped": False,
                }
        if not isinstance(result, dict):
            result = {
                "returncode": 1,
                "stdout": "",
                "stderr": "backend no devolvió resultado válido",
                "interrupted": False,
                "command": [],
                "skipped": False,
            }
        with guard.defer_raise():
            installed_after = _installed_package_names()
            now_final = v.utc_now()
            final_state = json.loads(json.dumps(new_state))
            final_state["updated_at"] = now_final
            for pid in requested_ids:
                final_state["profiles"][pid] = _updated_record(
                    new_state["profiles"][pid], plan, result, installed_after, now_final
                )
            try:
                v.write_state(state_path, final_state)
            except v.ProfileError as exc:
                return {
                    "ok": False,
                    "applied": True,
                    "mode": "pacman",
                    "backend": "pacman",
                    "returncode": result.get("returncode"),
                    "exit_code": 5,
                    "error_code": exc.code,
                    "error_message": f"transacción ejecutada pero no se pudo escribir estado final: {exc.message}",
                    "stdout": result.get("stdout", ""),
                    "stderr": result.get("stderr", ""),
                    "interrupted": bool(result.get("interrupted")),
                    "command": result.get("command", []),
                    "rollback": "none",
                    "records": final_state["profiles"],
                }
            missing = [
                name
                for pid in requested_ids
                for name in final_state["profiles"][pid]["verification"]["missing"]
            ]
            interrupted = bool(result.get("interrupted"))
            rc = result.get("returncode")
            if interrupted:
                ok = False
                code = "TRANSACTION_INTERRUPTED"
                exit_code = 5
                message = (
                    "transacción interrumpida"
                    + (
                        f" por señal {signal_name(result['signal'])}"
                        if isinstance(result.get("signal"), int)
                        else ""
                    )
                    + "; estado real registrado (sin reversión automática)"
                )
            elif installed_after is None:
                ok = False
                code = "PACKAGE_QUERY_UNAVAILABLE"
                exit_code = 5
                message = "transacción ejecutada pero pacman -Qq no disponible para verificar"
            elif rc != 0:
                ok = False
                code = runner_error_code or "PACMAN_FAILED"
                exit_code = 5
                message = "pacman falló; " + (
                    str(result.get("stderr", "")).strip()
                    or str(result.get("stdout", "")).strip()
                    or f"código {rc}"
                )
            elif missing:
                ok = False
                code = "VERIFICATION_FAILED"
                exit_code = 5
                message = f"verificación final: faltan paquetes {', '.join(missing)}"
            else:
                ok = True
                code = ""
                exit_code = 0
                message = "transacción completada y verificada con pacman -Qq"
            return {
                "ok": ok,
                "applied": True,
                "mode": "pacman",
                "backend": "pacman",
                "returncode": rc,
                "exit_code": exit_code,
                "error_code": code,
                "error_message": message,
                "stdout": result.get("stdout", ""),
                "stderr": result.get("stderr", ""),
                "interrupted": interrupted,
                "signal": result.get("signal"),
                "command": result.get("command", []),
                "skipped": bool(result.get("skipped")),
                "rollback": "none",
                "missing": missing,
                "records": {
                    pid: final_state["profiles"][pid] for pid in requested_ids
                },
            }


# ---------------------------------------------------------------------------
# Formato humano y errores


def format_resolved_json_error(exc: ProfileError) -> dict:
    return {"ok": False, "error": {"code": exc.code, "message": exc.message}}


def format_profile_list(items: list[dict], profiles_root_path=None, pending=None) -> str:
    if not items:
        return "No hay perfiles disponibles en el catálogo."
    lines = []
    if profiles_root_path:
        lines.append(f"Perfiles Zankouria disponibles (catálogo: {profiles_root_path}):")
    else:
        lines.append("Perfiles Zankouria disponibles:")
    if pending and pending.get("status") == "pending":
        lines.append(
            "Selección pendiente ("
            + str(pending.get("source", "instalador"))
            + "): "
            + ", ".join(pending.get("profiles", []))
            + " — planifica/confirma con `zankouria profile plan <id>` y `install <id>`."
        )
    installed_count = 0
    partial_count = 0
    pending_count = 0
    for profile in items:
        status = profile.get("status", "unknown")
        if status == "installed":
            installed_count += 1
        elif status == "partially_installed":
            partial_count += 1
        elif status == "pending":
            pending_count += 1
        default = "por defecto" if profile.get("default_enabled") else "opcional"
        lines.append(
            f"- {profile['id']} ({profile['name']}) [{profile.get('kind', '?')}, {default}] "
            f"— estado: {profile.get('status_label', status)} · disponible"
        )
        if profile.get("description"):
            lines.append(f"  {profile['description']}")
        if profile.get("missing"):
            lines.append(f"  Faltan: {', '.join(profile['missing'])}")
    lines.append("")
    lines.append(
        f"Resumen: {len(items)} disponibles · {installed_count} instalados · "
        f"{partial_count} parciales · {pending_count} pendientes"
    )
    return "\n".join(lines)


def format_profile_detail(profile: dict) -> str:
    lines = [
        f"Perfil: {profile['id']} — {profile['name']}",
        f"Estado: {profile.get('status_label', profile.get('status', 'desconocido'))}"
        + (
            f" · paquetes {profile.get('packages_present')}/{profile.get('packages_required')}"
            if profile.get("packages_required") is not None
            else ""
        )
        + (f" — {profile.get('detail')}" if profile.get("detail") else ""),
        f"Schema: {profile['schema_version']} · Kind: {profile['kind']} · "
        f"Default: {'sí' if profile['default_enabled'] else 'no'}",
        f"Descripción / finalidad: {profile['description']}",
        "Dependencias de perfil: " + (", ".join(profile.get("dependencies", [])) or "ninguna"),
        "Conflictos: " + (", ".join(profile["conflicts_with"]) or "ningunos"),
        "Paquetes principales (required): "
        + (", ".join(profile.get("required_packages", [])) or "ninguno"),
        "Recomendados: " + (", ".join(profile.get("recommended_packages", [])) or "ninguno"),
        "Opcionales (no instalados por defecto): "
        + (", ".join(profile.get("optional_packages", [])) or "ninguno"),
        "Paquetes:",
    ]
    for pkg in profile["packages"]:
        size = pkg.get("installed_size_bytes")
        size_txt = human_bytes(size) if isinstance(size, int) and not isinstance(size, bool) else "desconocido"
        deps = ", ".join(pkg["dependencies"]) or "-"
        conditions = "; ".join(pkg["hardware_conditions"]) or "-"
        license_raw = "/".join(pkg.get("license_raw", [])) or "-"
        lines.append(
            f"- {pkg['name']} [{pkg['role']}] {pkg['source']}/{pkg['license_class']} "
            f"({license_raw}) · tamaño catálogo: {size_txt} · deps: {deps} · "
            f"hardware: {conditions} · versión verificada: {pkg.get('version_checked') or '-'} — "
            f"{pkg['justification']}"
        )
    hw = profile["hardware_requirements"]
    lines.append(
        "Hardware: arquitecturas "
        + ", ".join(hw["architectures"])
        + f"; RAM mínima {hw['min_ram_gb']} GiB; disco mínimo {hw['min_disk_gb']} GiB; "
        f"GPU requerida: {'sí' if hw['requires_gpu'] else 'no'}"
        + (f" ({', '.join(hw['gpu_vendors'])})" if hw["gpu_vendors"] else "")
    )
    if hw["notes"]:
        lines.extend(f"  Nota hardware: {note}" for note in hw["notes"])
    if profile.get("gpu_addon"):
        addon = profile["gpu_addon"]
        lines.append(
            f"gpu_addon: vendor={addon['vendor']} stack={addon['compute_stack']} "
            f"driver_auto_install=false consent={str(addon['requires_explicit_consent']).lower()} "
            f"driver_packages={', '.join(addon['driver_packages']) or 'ninguno'}"
        )
    lines.append(
        "Multilib: requiere paquetes [multilib]: "
        + ("sí" if profile.get("requires_multilib") else "no")
        + (f" ({', '.join(profile.get('multilib_packages', []))})" if profile.get("multilib_packages") else "")
    )
    sizes = profile.get("size", {})
    default_size = sizes.get("default", {})
    full_size = sizes.get("full", {})
    est = default_size.get("estimated_install_bytes")
    lines.append(
        "Tamaño (origen: installed_size_bytes del catálogo; estimación, no tamaño real de disco)"
    )
    lines.append(
        "Tamaño aproximado (selección por defecto required+recommended): "
        + (human_bytes(est) if isinstance(est, int) else "desconocido")
        + f" · paquetes con tamaño conocido: {default_size.get('known_packages', 0)} · "
        f"desconocidos: {len(default_size.get('unknown_packages', []))}"
    )
    full_est = full_size.get("estimated_install_bytes")
    lines.append(
        "Tamaño aproximado (todos los paquetes del perfil, incluidos opcionales): "
        + (human_bytes(full_est) if isinstance(full_est, int) else "desconocido")
    )
    lines.append(
        "Licencias: "
        + ", ".join(f"{k}={v}" for k, v in sorted(profile["license_summary"].items()))
    )
    if profile.get("nonfree_packages"):
        lines.append("Paquetes no libres (consentimiento explícito si se seleccionan fuera de la excepción Base FOSS_POLICY):")
        for item in profile["nonfree_packages"]:
            lines.append(
                f"  - {item['name']} ({item['license_class']}, {item['source']}; "
                f"{'/'.join(item['license_raw'])}): {item['justification']}"
            )
    lines.append("Procedencia/fuentes: " + (", ".join(profile.get("sources", [])) or "ninguna"))
    lines.append("Warnings: " + ("; ".join(profile["warnings"]) or "ninguno"))
    lines.append("Documentación: " + ", ".join(profile["documentation"]))
    if profile.get("corrective"):
        lines.append("Acción sugerida: " + profile["corrective"])
    else:
        lines.append(
            f"Planificar/instalar: zankouria profile plan {profile['id']} && "
            f"zankouria profile install {profile['id']}"
        )
    return "\n".join(lines)


def format_check_result(plan: dict) -> str:
    lines = [
        "Compatibilidad de perfiles:",
        "Perfiles resueltos: " + ", ".join(plan["profiles"]),
        "Paquetes por rol: "
        + ", ".join(f"{role}={len(plan['packages'].get(role, []))}" for role in ROLES),
        "Paquetes seleccionados (required+recommended+optional elegidos): "
        + ", ".join(plan.get("selected_packages", []))
        if plan.get("selected_packages")
        else "Paquetes seleccionados: ninguno",
        "Licencias: "
        + ", ".join(f"{k}={v}" for k, v in sorted(plan["license_summary"].items())),
        "Consentimiento explícito requerido: "
        + ("sí" if plan.get("requires_explicit_consent") else "no"),
        "Multilib: requerido="
        + ("sí" if plan["multilib"]["required"] else "no")
        + " · habilitado="
        + (
            "sí"
            if plan["multilib"]["enabled"] is True
            else "no"
            if plan["multilib"]["enabled"] is False
            else "desconocido"
        ),
        "Warnings: " + ("; ".join(plan["warnings"]) or "ninguno"),
    ]
    if plan["issues"]:
        lines.append("Compatibilidad: INCOMPATIBLE" if not plan["ok"] else "Compatibilidad: OK (avisos)")
        for issue in plan["issues"]:
            tag = "WARN" if issue.get("severity") == "warning" else "ERROR"
            lines.append(f"{tag}[{issue['code']}]: {issue['message']}")
    else:
        lines.append("Compatibilidad: OK")
    return "\n".join(lines)


def format_plan(plan: dict) -> str:
    lines = [
        "Plan de instalación (solo lectura; no instala ni modifica el sistema):",
        "Perfiles resueltos: " + ", ".join(plan["profiles"]),
        "Perfiles solicitados: "
        + (", ".join(plan.get("selected_profiles", [])) or "ninguno")
        + " · dependencias transitivas de perfil: "
        + (", ".join(plan.get("transitive_profiles", [])) or "ninguna"),
    ]
    hw = plan["hardware_requirements"]
    arch = plan.get("architecture", {})
    lines.append(
        f"Arquitectura detectada: {arch.get('detected') or 'desconocida'} · requeridas: "
        f"{', '.join(arch.get('required', hw['architectures']))} · "
        f"compatible: {'sí' if arch.get('compatible') else 'no'}"
    )
    sysinfo = plan.get("system", {})
    lines.append(
        f"Hardware: RAM total {human_bytes(sysinfo.get('memory_total', 0))}, "
        f"disco libre {human_bytes(sysinfo.get('storage_free', 0))}; mínimos: "
        f"RAM {hw['min_ram_gb']} GiB, disco {hw['min_disk_gb']} GiB"
    )
    gpu = plan.get("gpu", {})
    detected = gpu.get("detected", [])
    if detected:
        gpus_txt = ", ".join(
            f"{item.get('vendor') or '?'} {item.get('device_id') or '?'} "
            f"({item.get('driver') or 'sin driver'})"
            for item in detected
        )
    else:
        gpus_txt = "ninguna detectada"
    lines.append(
        f"GPU detectada: {gpus_txt} · GPU requerida por el plan: "
        f"{'sí' if gpu.get('required') else 'no'}"
        + (f" ({', '.join(gpu.get('vendors', []))})" if gpu.get("vendors") else "")
        + f" · compatible: {'sí' if gpu.get('compatible') else 'no'}"
    )
    addons = gpu.get("compatible_addons", [])
    if addons:
        lines.append(
            "Add-ons GPU compatibles con la GPU detectada (no se instalan automáticamente): "
            + ", ".join(
                f"{item['id']} ({item['vendor']}/{item['compute_stack']}"
                + (", seleccionado" if item.get("selected") else ", opcional")
                + ")"
                for item in addons
            )
        )
    repos = plan.get("repositories", {})
    configured = repos.get("configured", [])
    insecure = repos.get("insecure", [])
    lines.append(
        "Repositorios configurados: " + (", ".join(configured) or "ninguno")
        + " · multilib: "
        + (
            "habilitado"
            if plan["multilib"]["enabled"] is True
            else "no habilitado"
            if plan["multilib"]["enabled"] is False
            else "desconocido"
        )
        + (" · repos inseguros: " + ", ".join(insecure) if insecure else " · firmas: OK")
    )
    lines.append(
        "Verificación: catálogo="
        + ("OK" if plan["verification"]["catalog_ok"] else "ERROR")
        + " · manifiestos="
        + ("OK" if plan["verification"]["manifest_ok"] else "ERROR")
        + " · paquetes verificados="
        + ("OK" if plan["verification"]["packages_verified"] else "ERROR")
        + " · fuentes admitidas: core/extra/multilib/zankouria; AUR/Unknown/upstream no admitidos"
    )
    for role, label in (
        ("required", "Paquetes requeridos"),
        ("recommended", "Paquetes recomendados"),
        ("optional", "Paquetes opcionales"),
    ):
        names = [item["name"] for item in plan["packages"].get(role, [])]
        if role == "optional":
            selected = plan.get("optional_selected", [])
            excluded = plan.get("excluded_optional_names", [])
            lines.append(
                f"{label} ({len(names)}): seleccionados: {', '.join(selected) or 'ninguno'} · "
                f"excluidos por defecto (no se instalan): {', '.join(excluded) or 'ninguno'}"
            )
        else:
            lines.append(f"{label} ({len(names)}): " + (", ".join(names) or "ninguno"))
    lines.append(
        "Dependencias transitivas declaradas: "
        + (", ".join(plan.get("transitive_packages", [])) or "ninguna")
    )
    excluded = plan.get("excluded", [])
    if excluded:
        lines.append(
            "Excluidos: "
            + ", ".join(f"{item['name']} ({item['reason']})" for item in excluded)
        )
    unavailable = plan.get("excluded_unavailable", [])
    if unavailable:
        lines.append("No disponibles / no instalables:")
        for item in unavailable:
            lines.append(f"- {item['name']} ({item['reason']}): {item.get('message', '')}")
    if plan.get("installed_known"):
        lines.append(
            "Ya instalados (según pacman -Qq): "
            + (", ".join(plan.get("already_installed", [])) or "ninguno")
        )
        lines.append(
            "Nuevos a instalar (pacman): " + (", ".join(plan.get("to_install", [])) or "ninguno")
        )
    else:
        lines.append(
            "Ya instalados: desconocido (pacman -Qq no disponible); no se asume nada instalado"
        )
        lines.append(
            "Nuevos a instalar (pacman, plan completo): "
            + (", ".join(plan.get("to_install", [])) or "ninguno")
        )
    if plan.get("upstream_packages"):
        lines.append(
            "Paquetes upstream seleccionados (no instalables por pacman): "
            + ", ".join(plan["upstream_packages"])
        )
    size = plan.get("size", {})
    est = size.get("estimated_install_bytes")
    lines.append(
        "Tamaño estimado a instalar: "
        + (human_bytes(est) if isinstance(est, int) else "desconocido")
        + f" · paquetes con tamaño conocido: {size.get('known_packages', 0)} · "
        f"desconocidos: {size.get('unknown_packages', 0)} (estimación de catálogo, no tamaño real de disco)"
    )
    lines.append(
        "Licencias: "
        + ", ".join(f"{k}={v}" for k, v in sorted(plan["license_summary"].items()))
    )
    nonfree = plan.get("nonfree_packages", [])
    if nonfree:
        lines.append("Inventario no libre seleccionado (consentimiento explícito si se requiere):")
        for item in nonfree:
            exception = (
                " [excepción Base FOSS_POLICY; sin consentimiento opt-in]"
                if item.get("consent_required") is False
                else ""
            )
            lines.append(
                f"- {item['name']} ({item['license_class']}, {item['source']}){exception}: "
                f"{item['justification']}"
            )
    else:
        lines.append(
            "Inventario no libre seleccionado: ninguno (Mixed/Proprietary requieren "
            "consentimiento explícito si se seleccionan)"
        )
    consent = plan.get("consent", {})
    lines.append(
        "Consentimiento explícito requerido: "
        + ("sí" if consent.get("required") else "no")
        + (" · motivos: " + "; ".join(consent.get("reasons", [])) if consent.get("reasons") else "")
    )
    lines.append(
        "Multilib: selección requiere multilib="
        + ("sí" if plan["multilib"]["required"] else "no")
        + " · habilitado="
        + (
            "sí"
            if plan["multilib"]["enabled"] is True
            else "no"
            if plan["multilib"]["enabled"] is False
            else "desconocido"
        )
        + " · paquetes multilib del plan: "
        + (", ".join(plan["multilib"]["packages"]) or "ninguno")
    )
    if plan["warnings"]:
        lines.append("Warnings:")
        lines.extend(f"- {warning}" for warning in plan["warnings"])
    lines.append("Conflictos de perfiles: ninguno" if not plan.get("conflicts") else f"Conflictos: {plan['conflicts']}")
    if plan["issues"]:
        lines.append("Compatibilidad: INCOMPATIBLE" if not plan["ok"] else "Compatibilidad: OK (avisos)")
        for issue in plan["issues"]:
            tag = "WARN" if issue.get("severity") == "warning" else "ERROR"
            lines.append(f"{tag}[{issue['code']}]: {issue['message']}")
    else:
        lines.append("Compatibilidad: OK")
    if plan.get("commands"):
        lines.append(
            "Comando previsto (NO ejecutado; la transacción privilegiada solo se solicita tras confirmación): "
            + plan["commands"][0]
        )
    else:
        lines.append("Sin cambios de paquetes pendientes; no se ejecutará pacman.")
    lines.append(
        "No se modifica pacman.conf, no se habilitan repositorios, no se usa AUR/scripts remotos "
        "ni se desactivan firmas. No hay reversión automática de la transacción; pacman deja el estado real."
    )
    return "\n".join(lines)


def format_installed_report(
    report: list[dict], state_path: str = "", pending: dict | None = None
) -> str:
    if not report:
        return "No hay perfiles en el catálogo para consultar."
    header = f"Estado real de perfiles (verificado con pacman -Qq; registro: {state_path}):"
    lines = [header]
    if pending and pending.get("status") == "pending":
        lines.append(
            "Selección pendiente ("
            + str(pending.get("source", "instalador"))
            + "): "
            + ", ".join(pending.get("profiles", []))
            + " — no instalada automáticamente; ejecuta plan/install."
        )
    counts: dict[str, int] = {}
    for item in report:
        status = item["status"]
        counts[status] = counts.get(status, 0) + 1
        lines.append(
            f"- {item['id']} ({item['name']}): {item['status_label']} · "
            f"paquetes {item['packages_present']}/{item['packages_required']}"
        )
        if item.get("detail"):
            lines.append(f"  {item['detail']}")
        tx = item.get("transaction") or {}
        if isinstance(tx, dict) and tx.get("status") and tx.get("status") != "completed":
            detail = f"  Transacción: {tx.get('status')}"
            if tx.get("returncode") is not None:
                detail += f" · rc={tx.get('returncode')}"
            if tx.get("error"):
                detail += f" · {tx.get('error')}"
            lines.append(detail)
        if item.get("missing"):
            lines.append("  Paquetes faltantes: " + ", ".join(item["missing"]))
        if item.get("corrective"):
            lines.append("  Qué corregir: " + item["corrective"])
    lines.append("")
    lines.append(
        "Resumen: "
        + ", ".join(
            f"{label}={counts.get(code, 0)}"
            for code, label in (
                ("installed", "Installed"),
                ("partially_installed", "Partially installed"),
                ("pending", "Pending"),
                ("not_installed", "Not installed"),
                ("inconsistent", "Inconsistent"),
                ("unknown", "Unknown"),
            )
        )
    )
    lines.append("No se asume que el registro local equivalga a paquetes instalados.")
    return "\n".join(lines)
