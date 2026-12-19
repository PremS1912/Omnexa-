"""Trusted sandbox bootstrap: applies kernel isolation, then runs user code.

This file is never imported by the API process. ``isolation.run_isolated``
reads its source and executes it in a fresh interpreter
(``python -I -S -c <source> <config.json> <status-fd>``) so that:

- no application code, secrets, or site-packages are present in the child;
- every isolation mechanism (namespaces, chroot bind mounts, privilege
  drop, Landlock, seccomp, rlimits) is applied by trusted code *before*
  any user code runs, in the child itself — never via ``preexec_fn`` in
  the multi-threaded API process;
- the mechanisms that were actually applied are reported back to the
  parent over an inherited pipe fd before user code starts, so the API
  never claims isolation it did not achieve.

User code then runs in this same process (after ``execve`` has been
blocked by seccomp where available) with a fresh globals dict. Kernel
mechanisms — not Python-level restrictions — are the security boundary;
the socket monkeypatch installed here is defence-in-depth only and is
reported as such.

Exit codes: the user code's exit code, or 70 (setup failure),
71 (required kernel isolation unavailable), 75 (user-namespace attempt
left the process unusable; parent should retry without it — no user
code has run).
"""

import ctypes
import errno
import json
import os
import sys
import traceback
from typing import Any

# clone(2) namespace flags.
_CLONE_NEWNS = 0x00020000
_CLONE_NEWUTS = 0x04000000
_CLONE_NEWIPC = 0x08000000
_CLONE_NEWUSER = 0x10000000
_CLONE_NEWPID = 0x20000000
_CLONE_NEWNET = 0x40000000

# mount(2) flags.
_MS_RDONLY = 1
_MS_NOSUID = 2
_MS_NODEV = 4
_MS_NOEXEC = 8
_MS_REMOUNT = 32
_MS_BIND = 4096
_MS_REC = 16384
_MS_PRIVATE = 1 << 18

# prctl(2) options.
_PR_SET_DUMPABLE = 4
_PR_SET_SECCOMP = 22
_PR_CAPBSET_DROP = 24
_PR_SET_NO_NEW_PRIVS = 38
_PR_SET_PDEATHSIG = 1

_SECCOMP_MODE_FILTER = 2
_SECCOMP_RET_KILL_PROCESS = 0x80000000
_SECCOMP_RET_ERRNO = 0x00050000
_SECCOMP_RET_ALLOW = 0x7FFF0000

# Landlock syscall numbers are identical on x86_64 and aarch64.
_LANDLOCK_CREATE_RULESET = 444
_LANDLOCK_ADD_RULE = 445
_LANDLOCK_RESTRICT_SELF = 446
_LANDLOCK_RULE_PATH_BENEATH = 1
_LANDLOCK_CREATE_RULESET_VERSION = 1

_EXIT_SETUP_FAILED = 70
_EXIT_ISOLATION_REQUIRED = 71
_EXIT_RETRY_WITHOUT_USERNS = 75

Mechanisms = dict[str, dict[str, Any]]


def _mechanisms() -> Mechanisms:
    names = [
        "process_separation",
        "rlimits",
        "wall_clock_timeout",
        "output_cap",
        "env_scrub",
        "cwd_jail",
        "privilege_drop",
        "capabilities_dropped",
        "no_new_privileges",
        "user_namespace",
        "network_namespace",
        "mount_namespace_chroot",
        "pid_namespace",
        "landlock",
        "seccomp",
        "socket_wrapper",
    ]
    return {name: {"active": False, "detail": "not attempted"} for name in names}


def _set(mech: Mechanisms, name: str, active: bool, detail: str) -> None:
    mech[name] = {"active": active, "detail": detail}


class _Libc:
    """Thin ctypes wrapper; every call reports errno instead of raising."""

    def __init__(self) -> None:
        self._libc = ctypes.CDLL("libc.so.6", use_errno=True)

    def unshare(self, flags: int) -> int:
        result: int = self._libc.unshare(flags)
        return 0 if result == 0 else ctypes.get_errno()

    def mount(
        self, source: str | None, target: str, fstype: str | None, flags: int, data: str | None
    ) -> int:
        result: int = self._libc.mount(
            source.encode() if source else None,
            target.encode(),
            fstype.encode() if fstype else None,
            flags,
            data.encode() if data else None,
        )
        return 0 if result == 0 else ctypes.get_errno()

    def prctl(self, option: int, arg2: int = 0, arg3: int = 0) -> int:
        result: int = self._libc.prctl(option, arg2, arg3, 0, 0)
        return 0 if result == 0 else ctypes.get_errno()

    def syscall(self, number: int, *args: Any) -> tuple[int, int]:
        result: int = self._libc.syscall(number, *args)
        return result, ctypes.get_errno()

    def sethostname(self, name: str) -> int:
        result: int = self._libc.sethostname(name.encode(), len(name))
        return 0 if result == 0 else ctypes.get_errno()


def _drop_capability_bounding_set(libc: _Libc) -> bool:
    """Drop every capability from the bounding set (CAP_LAST_CAP is < 64)."""
    dropped_any = False
    for cap in range(64):
        if libc.prctl(_PR_CAPBSET_DROP, cap) == 0:
            dropped_any = True
    return dropped_any


def _enter_namespaces(libc: _Libc, config: dict[str, Any], mech: Mechanisms) -> tuple[bool, bool]:
    """Try to enter new namespaces. Returns (mount_ns, pid_ns) obtained.

    Root path: NET|NS|PID|UTS|IPC directly, then setuid to a per-session
    uid later. Non-root path: a user namespace first (mapping the API uid
    to fake root inside) so NET/NS/PID become available; if the mapping
    or the subsequent mount setup is refused (e.g. AppArmor-restricted
    user namespaces), exit 75 so the parent retries without user
    namespaces — continuing in an unmapped user namespace would leave
    the process with an overflow uid and no access to its own jail.
    """
    if sys.platform != "linux":
        detail = f"namespaces unavailable on {sys.platform}"
        for name in (
            "user_namespace",
            "network_namespace",
            "mount_namespace_chroot",
            "pid_namespace",
        ):
            _set(mech, name, False, detail)
        return False, False

    if os.geteuid() == 0:
        _set(mech, "user_namespace", False, "not used: API runs as root, uid drop instead")
        combined = _CLONE_NEWNET | _CLONE_NEWNS | _CLONE_NEWPID | _CLONE_NEWUTS | _CLONE_NEWIPC
        err = libc.unshare(combined)
        if err == 0:
            _set(mech, "network_namespace", True, "CLONE_NEWNET: loopback only, down")
            _set(mech, "pid_namespace", True, "CLONE_NEWPID: host processes hidden")
            libc.sethostname("sandbox")
            return True, True
        # Fall back to individual namespaces; a failed unshare changes
        # nothing, so each attempt is independent.
        mount_ns = False
        pid_ns = False
        if libc.unshare(_CLONE_NEWNET) == 0:
            _set(mech, "network_namespace", True, "CLONE_NEWNET: loopback only, down")
        else:
            _set(
                mech,
                "network_namespace",
                False,
                f"unshare(CLONE_NEWNET) failed: {os.strerror(err)}",
            )
        if libc.unshare(_CLONE_NEWNS) == 0:
            mount_ns = True
        if libc.unshare(_CLONE_NEWPID | _CLONE_NEWUTS | _CLONE_NEWIPC) == 0:
            pid_ns = True
            _set(mech, "pid_namespace", True, "CLONE_NEWPID: host processes hidden")
            libc.sethostname("sandbox")
        else:
            _set(mech, "pid_namespace", False, "unshare(CLONE_NEWPID) failed")
        return mount_ns, pid_ns

    # Non-root: only a user namespace grants the capabilities NET/NS/PID
    # need. Try it when the parent allows; failure of the unshare call
    # itself is harmless, failure after it is not (see docstring).
    if not config.get("attempt_userns", True):
        detail = "user namespace not attempted (disabled after earlier failure)"
        _set(mech, "user_namespace", False, detail)
        _set(mech, "network_namespace", False, "needs CAP_SYS_ADMIN or a user namespace")
        _set(mech, "pid_namespace", False, "needs CAP_SYS_ADMIN or a user namespace")
        return False, False
    real_uid, real_gid = os.getuid(), os.getgid()
    combined = (
        _CLONE_NEWUSER
        | _CLONE_NEWNET
        | _CLONE_NEWNS
        | _CLONE_NEWPID
        | _CLONE_NEWUTS
        | _CLONE_NEWIPC
    )
    err = libc.unshare(combined)
    if err != 0:
        detail = f"unshare(CLONE_NEWUSER|...) failed: {os.strerror(err)}"
        _set(mech, "user_namespace", False, detail)
        _set(mech, "network_namespace", False, "no user namespace, no CAP_SYS_ADMIN")
        _set(mech, "pid_namespace", False, "no user namespace, no CAP_SYS_ADMIN")
        return False, False
    try:
        with open("/proc/self/setgroups", "w", encoding="ascii") as handle:
            handle.write("deny")
        with open("/proc/self/uid_map", "w", encoding="ascii") as handle:
            handle.write(f"0 {real_uid} 1")
        with open("/proc/self/gid_map", "w", encoding="ascii") as handle:
            handle.write(f"0 {real_gid} 1")
    except OSError:
        # Inside a user namespace with no mapping: unusable. Ask the
        # parent to retry without user namespaces (no user code ran).
        os._exit(_EXIT_RETRY_WITHOUT_USERNS)
    _set(
        mech,
        "user_namespace",
        True,
        f"CLONE_NEWUSER: uid 0 inside maps to real uid {real_uid} outside",
    )
    _set(mech, "network_namespace", True, "CLONE_NEWNET: loopback only, down")
    _set(mech, "pid_namespace", True, "CLONE_NEWPID: host processes hidden")
    libc.sethostname("sandbox")
    return True, True


def _bind_mount(
    libc: _Libc, source: str, target: str, *, readonly: bool, noexec: bool, nodev: bool
) -> int:
    err = libc.mount(source, target, None, _MS_BIND, None)
    if err != 0:
        return err
    flags = _MS_REMOUNT | _MS_BIND | _MS_NOSUID
    if readonly:
        flags |= _MS_RDONLY
    if noexec:
        flags |= _MS_NOEXEC
    if nodev:
        flags |= _MS_NODEV
    return libc.mount(None, target, None, flags, None)


def _build_chroot(libc: _Libc, config: dict[str, Any], mech: Mechanisms) -> bool:
    """Assemble a minimal rootfs in the mount namespace and chroot into it.

    Read-only bind mounts for the interpreter/stdlib system paths, a
    writable noexec/nosuid/nodev bind for the per-session work dir, a
    minimal /dev (null/zero/urandom/random/full), a minimal /etc, and
    /proc with subset=pid when permitted. Returns True when chrooted.
    """
    rootfs = str(config["rootfs_dir_host"])
    work_host = str(config["work_dir_host"])
    in_userns = bool(mech["user_namespace"]["active"])

    err = libc.mount(None, "/", None, _MS_REC | _MS_PRIVATE, None)
    if err != 0 and in_userns:
        os._exit(_EXIT_RETRY_WITHOUT_USERNS)
    err = libc.mount("tmpfs", rootfs, "tmpfs", _MS_NOSUID | _MS_NODEV, "size=67108864,mode=0755")
    if err != 0:
        if in_userns:
            # AppArmor-restricted user namespaces can map uids yet still
            # refuse mounts; retry without namespaces (Landlock path).
            os._exit(_EXIT_RETRY_WITHOUT_USERNS)
        _set(
            mech,
            "mount_namespace_chroot",
            False,
            f"tmpfs mount for rootfs failed: {os.strerror(err)}",
        )
        return False

    try:
        for name in ("etc", "dev", "work", "proc"):
            os.makedirs(os.path.join(rootfs, name), exist_ok=True)
            os.chmod(os.path.join(rootfs, name), 0o755)
        bound: list[str] = []
        for bind in config.get("binds", []):
            source, dest = str(bind["src"]), str(bind["dst"])
            target = os.path.join(rootfs, dest.lstrip("/"))
            if os.path.isdir(source):
                os.makedirs(target, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if not os.path.exists(target):
                    open(target, "a", encoding="utf-8").close()
            err = _bind_mount(
                libc,
                source,
                target,
                readonly=bool(bind.get("readonly", True)),
                noexec=bool(bind.get("noexec", False)),
                nodev=bool(bind.get("nodev", True)),
            )
            if err != 0:
                raise OSError(err, f"bind {source} -> {dest}")
            bound.append(dest)
        # Writable work dir: the only writable path in the chroot.
        err = _bind_mount(
            libc,
            work_host,
            os.path.join(rootfs, "work"),
            readonly=False,
            noexec=True,
            nodev=True,
        )
        if err != 0:
            raise OSError(err, "bind work dir")
        # Minimal /dev. nodev must NOT be set here or the bound device
        # nodes cannot be opened; mknod is blocked by seccomp/Landlock
        # and the process is unprivileged by the time user code runs.
        err = libc.mount(
            "tmpfs",
            os.path.join(rootfs, "dev"),
            "tmpfs",
            _MS_NOSUID | _MS_NOEXEC,
            "size=1048576,mode=0755",
        )
        devices: list[str] = []
        if err == 0:
            for device in ("null", "zero", "urandom", "random", "full"):
                host_device = f"/dev/{device}"
                target = os.path.join(rootfs, "dev", device)
                if not os.path.exists(host_device):
                    continue
                open(target, "a", encoding="utf-8").close()
                if (
                    _bind_mount(libc, host_device, target, readonly=False, noexec=True, nodev=False)
                    == 0
                ):
                    devices.append(device)
        # /proc restricted to this pid namespace's processes only.
        proc_detail = "no /proc"
        err = libc.mount(
            "proc",
            os.path.join(rootfs, "proc"),
            "proc",
            _MS_NOSUID | _MS_NODEV | _MS_NOEXEC,
            "subset=pid",
        )
        if err == 0:
            proc_detail = "/proc subset=pid"
        for link, target in (
            ("lib", "usr/lib"),
            ("lib64", "usr/lib64"),
            ("bin", "usr/bin"),
            ("tmp", "work/tmp"),
        ):
            link_path = os.path.join(rootfs, link)
            if not os.path.lexists(link_path) and os.path.exists(os.path.join(rootfs, target)):
                os.symlink(target, link_path)
        etc_files = {
            "passwd": "sandbox:x:65534:65534:sandbox:/work:/bin/false\n",
            "group": "sandbox:x:65534:\n",
            "hosts": "127.0.0.1 localhost\n::1 localhost\n",
            "resolv.conf": "",
            "nsswitch.conf": "passwd: files\ngroup: files\nhosts: files\n",
        }
        for name, content in etc_files.items():
            path = os.path.join(rootfs, "etc", name)
            if not os.path.exists(path):
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(content)
                os.chmod(path, 0o644)
        localtime = "/usr/share/zoneinfo/UTC"
        if os.path.exists(os.path.join(rootfs, localtime.lstrip("/"))):
            link_path = os.path.join(rootfs, "etc", "localtime")
            if not os.path.lexists(link_path):
                os.symlink(localtime, link_path)
        os.chroot(rootfs)
        os.chdir("/work")
    except OSError as exc:
        if in_userns:
            os._exit(_EXIT_RETRY_WITHOUT_USERNS)
        _set(
            mech,
            "mount_namespace_chroot",
            False,
            f"chroot setup failed ({exc}); falling back to Landlock/cwd jail",
        )
        return False
    _set(
        mech,
        "mount_namespace_chroot",
        True,
        "chroot into tmpfs rootfs; read-only binds "
        + (", ".join(bound) if bound else "none")
        + f"; /work writable noexec/nosuid/nodev; /dev: {','.join(devices) or 'none'}"
        + f"; {proc_detail}",
    )
    return True


def _drop_privileges(libc: _Libc, config: dict[str, Any], mech: Mechanisms) -> None:
    if sys.platform != "linux":
        _set(mech, "privilege_drop", False, f"not applicable on {sys.platform}")
        _set(mech, "capabilities_dropped", False, "not applicable")
        return
    if mech["user_namespace"]["active"]:
        # Fake root inside the user namespace; the real uid is the API
        # uid. Dropping the bounding set still removes in-namespace
        # capabilities (mount, ptrace of other ns processes, ...).
        dropped = _drop_capability_bounding_set(libc)
        _set(
            mech,
            "privilege_drop",
            False,
            f"uid 0 inside user namespace (real uid {config['real_uid']}); "
            "chroot/Landlock/seccomp are the boundary",
        )
        _set(
            mech,
            "capabilities_dropped",
            dropped,
            "capability bounding set dropped" if dropped else "cap drop failed",
        )
        return
    if os.geteuid() == 0:
        target_uid = int(config["target_uid"])
        target_gid = int(config["target_gid"])
        dropped = _drop_capability_bounding_set(libc)
        try:
            os.setgroups([])
            os.setgid(target_gid)
            os.setuid(target_uid)
        except OSError as exc:
            _set(mech, "privilege_drop", False, f"setuid({target_uid}) failed: {exc}")
            _set(mech, "capabilities_dropped", dropped, "bounding set dropped")
            return
        if os.getuid() == 0 or os.geteuid() == 0:
            _set(mech, "privilege_drop", False, "still root after setuid")
        else:
            _set(
                mech,
                "privilege_drop",
                True,
                f"root -> per-session uid/gid {target_uid}/{target_gid}, "
                "supplementary groups cleared",
            )
        _set(
            mech,
            "capabilities_dropped",
            dropped,
            "capability bounding set dropped before setuid" if dropped else "cap drop failed",
        )
        return
    _set(
        mech,
        "privilege_drop",
        False,
        f"API already non-root (uid {os.getuid()}); sandbox shares the API uid",
    )
    _set(
        mech,
        "capabilities_dropped",
        False,
        "non-root process has no effective capabilities to drop",
    )


def _apply_landlock(libc: _Libc, grants: list[dict[str, Any]], mech: Mechanisms) -> None:
    if sys.platform != "linux":
        _set(mech, "landlock", False, f"Landlock unavailable on {sys.platform}")
        return
    abi, err = libc.syscall(_LANDLOCK_CREATE_RULESET, None, 0, _LANDLOCK_CREATE_RULESET_VERSION)
    if abi < 1:
        _set(mech, "landlock", False, f"landlock_create_ruleset probe failed: {os.strerror(err)}")
        return
    # Handled-access masks per ABI: fs bits 0-12 (v1), REFER (v2),
    # TRUNCATE (v3), net bind/connect (v4), IOCTL_DEV (v5),
    # scoped abstract-unix/signal (v6).
    fs_handled = (1 << 13) - 1
    if abi >= 2:
        fs_handled |= 1 << 13
    if abi >= 3:
        fs_handled |= 1 << 14
    if abi >= 5:
        fs_handled |= 1 << 15
    net_handled = 0b11 if abi >= 4 else 0
    scoped_handled = 0b11 if abi >= 6 else 0

    class RulesetAttr(ctypes.Structure):
        _fields_ = [("fs", ctypes.c_uint64), ("net", ctypes.c_uint64), ("scoped", ctypes.c_uint64)]

    class PathBeneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("access", ctypes.c_uint64), ("fd", ctypes.c_int32)]

    attr = RulesetAttr(fs_handled, net_handled, scoped_handled)
    size = 24 if abi >= 6 else 16 if abi >= 4 else 8
    ruleset_fd, err = libc.syscall(_LANDLOCK_CREATE_RULESET, ctypes.byref(attr), size, 0)
    if ruleset_fd < 0:
        _set(mech, "landlock", False, f"landlock_create_ruleset failed: {os.strerror(err)}")
        return
    applied: list[str] = []
    try:
        for grant in grants:
            path = str(grant["path"])
            access = int(grant["access"]) & fs_handled
            if access == 0:
                continue
            try:
                fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            except OSError:
                if grant.get("required"):
                    _set(
                        mech,
                        "landlock",
                        False,
                        f"required Landlock grant path {path} cannot be opened",
                    )
                    return
                continue
            try:
                rule = PathBeneath(access, fd)
                result, rule_err = libc.syscall(
                    _LANDLOCK_ADD_RULE,
                    ruleset_fd,
                    _LANDLOCK_RULE_PATH_BENEATH,
                    ctypes.byref(rule),
                    0,
                )
            finally:
                os.close(fd)
            if result != 0:
                if grant.get("required"):
                    _set(
                        mech,
                        "landlock",
                        False,
                        f"landlock_add_rule({path}) failed: {os.strerror(rule_err)}",
                    )
                    return
                continue
            applied.append(path)
        result, err = libc.syscall(_LANDLOCK_RESTRICT_SELF, ruleset_fd, 0)
        if result != 0:
            _set(mech, "landlock", False, f"landlock_restrict_self failed: {os.strerror(err)}")
            return
    finally:
        os.close(ruleset_fd)
    extras = []
    if net_handled:
        extras.append("TCP bind/connect denied")
    if scoped_handled:
        extras.append("abstract unix sockets + signals scoped")
    _set(
        mech,
        "landlock",
        True,
        f"Landlock ABI {abi}: filesystem confined to {', '.join(applied)}"
        + ("; " + "; ".join(extras) if extras else ""),
    )


def _apply_rlimits(config: dict[str, Any], mech: Mechanisms) -> None:
    if sys.platform == "win32":
        _set(mech, "rlimits", False, "resource limits unavailable on Windows")
        return
    import resource

    limits = config["limits"]
    memory_bytes = int(limits["memory_mb"]) * 1024 * 1024
    plan: list[tuple[str, int, tuple[int, int]]] = [
        ("RLIMIT_AS", resource.RLIMIT_AS, (memory_bytes, memory_bytes)),
        (
            "RLIMIT_CPU",
            resource.RLIMIT_CPU,
            (int(limits["cpu_seconds"]), int(limits["cpu_seconds"]) + 2),
        ),
        ("RLIMIT_FSIZE", resource.RLIMIT_FSIZE, (int(limits["disk_mb"]) * 1024 * 1024,) * 2),
        (
            "RLIMIT_NOFILE",
            resource.RLIMIT_NOFILE,
            (int(limits["max_files"]), int(limits["max_files"])),
        ),
        ("RLIMIT_CORE", resource.RLIMIT_CORE, (0, 0)),
        ("RLIMIT_STACK", resource.RLIMIT_STACK, (64 * 1024 * 1024,) * 2),
    ]
    nproc_limit = int(config.get("nproc_limit") or 0)
    if nproc_limit > 0 and hasattr(resource, "RLIMIT_NPROC"):
        plan.append(("RLIMIT_NPROC", resource.RLIMIT_NPROC, (nproc_limit, nproc_limit)))
    applied: list[str] = []
    failed: list[str] = []
    for name, which, value in plan:
        try:
            resource.setrlimit(which, value)
            applied.append(f"{name}={value[0]}")
        except (OSError, ValueError) as exc:
            failed.append(f"{name} ({exc})")
    detail = ", ".join(applied)
    if failed:
        detail += "; failed: " + ", ".join(failed)
    _set(mech, "rlimits", bool(applied) and not failed, detail)


def _apply_seccomp(libc: _Libc, config: dict[str, Any], mech: Mechanisms) -> None:
    spec = config.get("seccomp")
    if sys.platform != "linux" or not spec:
        _set(mech, "seccomp", False, "no seccomp profile for this platform/architecture")
        return

    class SockFilter(ctypes.Structure):
        _fields_ = [
            ("code", ctypes.c_uint16),
            ("jt", ctypes.c_uint8),
            ("jf", ctypes.c_uint8),
            ("k", ctypes.c_uint32),
        ]

    class SockFprog(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint16), ("filter", ctypes.POINTER(SockFilter))]

    # Classic BPF over struct seccomp_data:
    # nr@0, arch@4, instruction_pointer@8, args[6]@16 (8 bytes each).
    ld_abs = 0x20
    jmp_jeq = 0x15
    alu_and = 0x54
    ret_k = 0x06
    instructions: list[SockFilter] = []

    def emit(code: int, jt: int, jf: int, k: int) -> int:
        instructions.append(SockFilter(code, jt, jf, k))
        return len(instructions) - 1

    emit(ld_abs, 0, 0, 4)  # arch
    emit(jmp_jeq, 1, 0, int(spec["audit_arch"]))
    emit(ret_k, 0, 0, _SECCOMP_RET_KILL_PROCESS)
    emit(ld_abs, 0, 0, 0)  # nr

    blocked: list[tuple[int, int]] = [(int(nr), int(err)) for nr, err in spec.get("blocked", [])]
    arg_checks: list[dict[str, Any]] = list(spec.get("arg_checks", []))
    compare_indexes: list[int] = []
    for nr, _err in blocked:
        compare_indexes.append(emit(jmp_jeq, 0, 0, nr))
    arg_compare_indexes: list[int] = []
    for check in arg_checks:
        arg_compare_indexes.append(emit(jmp_jeq, 0, 0, int(check["nr"])))
    emit(ret_k, 0, 0, _SECCOMP_RET_ALLOW)
    # Argument-check blocks: load args[i] low word, mask, compare.
    arg_block_starts: list[int] = []
    for check in arg_checks:
        arg_block_starts.append(len(instructions))
        emit(ld_abs, 0, 0, 16 + 8 * int(check["arg"]))
        if int(check["mask"]) != 0xFFFFFFFF:
            emit(alu_and, 0, 0, int(check["mask"]))
        emit(jmp_jeq, 0, 1, int(check["value"]))
        emit(ret_k, 0, 0, _SECCOMP_RET_ALLOW)
        emit(ret_k, 0, 0, _SECCOMP_RET_ERRNO | int(check["errno"]))
    return_starts: list[int] = []
    for _nr, err in blocked:
        return_starts.append(len(instructions))
        emit(ret_k, 0, 0, _SECCOMP_RET_ERRNO | err)
    for index, target in zip(compare_indexes, return_starts, strict=True):
        instructions[index].jt = target - index - 1
    for index, target in zip(arg_compare_indexes, arg_block_starts, strict=True):
        instructions[index].jt = target - index - 1

    array = (SockFilter * len(instructions))(*instructions)
    program = SockFprog(len(instructions), array)
    result = libc._libc.prctl(_PR_SET_SECCOMP, _SECCOMP_MODE_FILTER, ctypes.byref(program), 0, 0)
    if result != 0:
        err = ctypes.get_errno()
        _set(mech, "seccomp", False, f"prctl(PR_SET_SECCOMP) failed: {os.strerror(err)}")
        return
    _set(
        mech,
        "seccomp",
        True,
        f"seccomp-bpf: {len(blocked)} syscalls denied (execve, mount, ptrace, "
        "kill, connect/bind/listen/accept, unshare/setns, io_uring, bpf, "
        "module/kexec, setuid family, setsid/setpgid, ...); socket() limited "
        "to AF_UNIX; clone() namespace flags denied; clone3 -> ENOSYS",
    )


def _install_socket_wrapper(mech: Mechanisms) -> None:
    """Python-level network block; defence-in-depth, NOT a boundary.

    User code can bypass this via ctypes — the kernel mechanisms
    (network namespace, seccomp socket filter, Landlock net rules) are
    authoritative. The wrapper exists to give a clear error and to
    cover platforms where no kernel mechanism is available.
    """
    try:
        import socket
    except ImportError:
        _set(mech, "socket_wrapper", False, "socket module unavailable")
        return
    real_socket = socket.socket

    class GuardedSocket(real_socket):  # type: ignore[valid-type,misc]
        def __init__(self, family: int = -1, *args: Any, **kwargs: Any) -> None:
            if family not in (-1, socket.AF_UNIX):
                raise PermissionError(errno.EPERM, "network access is disabled in the sandbox")
            super().__init__(family, *args, **kwargs)

    def _blocked(*_args: Any, **_kwargs: Any) -> Any:
        raise PermissionError(errno.EPERM, "network access is disabled in the sandbox")

    socket.socket = GuardedSocket  # type: ignore[misc]
    socket.create_connection = _blocked
    socket.getaddrinfo = _blocked
    socket.gethostbyname = _blocked
    socket.gethostbyname_ex = _blocked
    _set(
        mech,
        "socket_wrapper",
        True,
        "Python-level socket guard (bypassable via ctypes; kernel mechanisms are authoritative)",
    )


def _kernel_network_blocked(mech: Mechanisms) -> bool:
    return bool(
        mech["network_namespace"]["active"]
        or mech["seccomp"]["active"]
        or mech["landlock"]["active"]
    )


def _kernel_filesystem_confined(mech: Mechanisms) -> bool:
    return bool(mech["mount_namespace_chroot"]["active"] or mech["landlock"]["active"])


def _report(status_fd: int, mech: Mechanisms, extra: dict[str, Any]) -> None:
    payload = json.dumps({"mechanisms": mech, **extra}).encode() + b"\n"
    try:
        os.write(status_fd, payload)
    except OSError:
        pass
    try:
        os.close(status_fd)
    except OSError:
        pass


def _run_user_code(config: dict[str, Any], chrooted: bool) -> int:
    work_visible = "/work" if chrooted else str(config["work_dir_host"])
    code_path = os.path.join(work_visible, str(config["code_name"]))
    with open(code_path, encoding="utf-8") as handle:
        source = handle.read()
    # Stdlib-only sys.path (interpreter started with -I -S) plus the
    # work dir so user code can import its own helper modules.
    sys.path = [work_visible] + [entry for entry in sys.path if entry and entry != os.getcwd()]
    sys.argv = [str(config["code_name"])]
    globals_dict: dict[str, Any] = {
        "__name__": "__main__",
        "__file__": code_path,
        "__builtins__": __builtins__,
    }
    try:
        code = compile(source, code_path, "exec")
        exec(code, globals_dict)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        if isinstance(exc.code, int):
            return exc.code
        sys.stderr.write(f"{exc.code}\n")
        return 1
    except KeyboardInterrupt:
        return 130
    except BaseException:
        # Print the user code's traceback without the bootstrap frame.
        exc_type, exc_value, exc_tb = sys.exc_info()
        if exc_tb is not None and exc_tb.tb_next is not None:
            exc_tb = exc_tb.tb_next
        traceback.print_exception(exc_type, exc_value, exc_tb)
        return 1
    return 0


def _child_main(config: dict[str, Any], status_fd: int) -> int:
    mech = _mechanisms()
    _set(
        mech,
        "process_separation",
        True,
        "separate interpreter process (python -I -S), own process group",
    )
    _set(
        mech,
        "env_scrub",
        True,
        "allowlist environment only (PATH/HOME/TMPDIR/LANG); no API secrets",
    )
    _set(
        mech,
        "wall_clock_timeout",
        True,
        "parent kills the whole process group at the wall-clock limit",
    )
    _set(mech, "output_cap", True, "parent caps captured stdout/stderr")

    libc = _Libc() if sys.platform == "linux" else None
    os.umask(0o077)
    mount_ns = False
    pid_ns = False
    if libc is not None:
        # Die with the API process rather than outliving it.
        libc.prctl(_PR_SET_PDEATHSIG, 9)
        mount_ns, pid_ns = _enter_namespaces(libc, config, mech)
        if pid_ns:
            # Entering a pid namespace only affects children: fork so
            # user code is pid 1 in its own namespace. The parent half
            # just waits and mirrors the exit status.
            child_pid = os.fork()
            if child_pid > 0:
                try:
                    os.close(status_fd)
                except OSError:
                    pass
                _pid, status = os.waitpid(child_pid, 0)
                if os.WIFEXITED(status):
                    return os.WEXITSTATUS(status)
                if os.WIFSIGNALED(status):
                    signal_number = os.WTERMSIG(status)
                    import signal as signal_module

                    signal_module.signal(signal_number, signal_module.SIG_DFL)
                    os.kill(os.getpid(), signal_number)
                    return 128 + signal_number
                return _EXIT_SETUP_FAILED
            libc.prctl(_PR_SET_PDEATHSIG, 9)
    else:
        _set(mech, "user_namespace", False, f"unavailable on {sys.platform}")
        _set(mech, "network_namespace", False, f"unavailable on {sys.platform}")
        _set(mech, "mount_namespace_chroot", False, f"unavailable on {sys.platform}")
        _set(mech, "pid_namespace", False, f"unavailable on {sys.platform}")

    chrooted = False
    if libc is not None and mount_ns:
        chrooted = _build_chroot(libc, config, mech)
    elif libc is not None:
        _set(
            mech,
            "mount_namespace_chroot",
            False,
            "no mount namespace (needs root or a usable user namespace)",
        )
    if not chrooted:
        try:
            os.chdir(str(config["work_dir_host"]))
        except OSError as exc:
            sys.stderr.write(f"sandbox setup failed: cannot enter jail: {exc}\n")
            _report(status_fd, mech, {"setup_error": str(exc)})
            return _EXIT_SETUP_FAILED
    # HOME/TMPDIR must name paths that exist in the final filesystem
    # view (the parent cannot know whether the chroot will succeed).
    if chrooted:
        os.environ["HOME"] = "/work"
        os.environ["TMPDIR"] = "/work/tmp"
    else:
        os.environ["HOME"] = str(config["work_dir_host"])
        os.environ["TMPDIR"] = os.path.join(str(config["work_dir_host"]), "tmp")
    _set(
        mech,
        "cwd_jail",
        True,
        "cwd is /work inside the chroot"
        if chrooted
        else "cwd is the per-session jail dir (no chroot; see Landlock)",
    )

    if libc is not None:
        _drop_privileges(libc, config, mech)
        # no_new_privs before Landlock/seccomp (both require it when
        # unprivileged) and to neutralise any setuid binary reachable
        # through the read-only binds.
        err = libc.prctl(_PR_SET_NO_NEW_PRIVS, 1)
        libc.prctl(_PR_SET_DUMPABLE, 0)
        _set(
            mech,
            "no_new_privileges",
            err == 0,
            "PR_SET_NO_NEW_PRIVS + non-dumpable"
            if err == 0
            else f"prctl failed: {os.strerror(err)}",
        )
        grants = config["landlock_grants_chroot" if chrooted else "landlock_grants_host"]
        _apply_landlock(libc, grants, mech)
    else:
        _set(mech, "privilege_drop", False, f"unavailable on {sys.platform}")
        _set(mech, "capabilities_dropped", False, "not applicable")
        _set(mech, "no_new_privileges", False, f"unavailable on {sys.platform}")
        _set(mech, "landlock", False, f"unavailable on {sys.platform}")

    _apply_rlimits(config, mech)

    if libc is not None:
        _apply_seccomp(libc, config, mech)
    else:
        _set(mech, "seccomp", False, f"unavailable on {sys.platform}")

    _install_socket_wrapper(mech)

    if config.get("require_kernel_isolation") and not (
        _kernel_network_blocked(mech) and _kernel_filesystem_confined(mech)
    ):
        sys.stderr.write(
            "sandbox setup failed: SANDBOX_REQUIRE_KERNEL_ISOLATION is set "
            "but kernel network/filesystem isolation is unavailable here\n"
        )
        _report(status_fd, mech, {"setup_error": "kernel isolation required"})
        return _EXIT_ISOLATION_REQUIRED

    _report(
        status_fd,
        mech,
        {
            "uid": os.getuid() if hasattr(os, "getuid") else None,
            "pid": os.getpid(),
            "chrooted": chrooted,
        },
    )
    # Drop references user code should not reach through this frame.
    del config, mech
    return _run_user_code(_USER_CONFIG, chrooted)


_USER_CONFIG: dict[str, Any] = {}


def main(argv: list[str]) -> int:
    global _USER_CONFIG
    if len(argv) != 3:
        sys.stderr.write("usage: bootstrap <config.json> <status-fd>\n")
        return _EXIT_SETUP_FAILED
    config_path, status_fd = argv[1], int(argv[2])
    with open(config_path, encoding="utf-8") as handle:
        config = json.load(handle)
    try:
        os.unlink(config_path)
    except OSError:
        pass
    _USER_CONFIG = {
        "work_dir_host": config["work_dir_host"],
        "code_name": config["code_name"],
    }
    try:
        return _child_main(config, status_fd)
    except BaseException:
        traceback.print_exc()
        return _EXIT_SETUP_FAILED
    finally:
        try:
            sys.stdout.flush()
        except Exception:
            pass
        try:
            sys.stderr.flush()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main(sys.argv))
