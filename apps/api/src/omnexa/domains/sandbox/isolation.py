"""Parent-side sandbox isolation engine.

Owns everything the API process does around a sandbox execution:
limit parsing/clamping, jail directory creation, spawning the trusted
bootstrap (see ``bootstrap.py``) with a scrubbed environment, capped
output capture, wall-clock kill of the whole process group, cleanup,
and honest reporting of which isolation mechanisms were actually
applied (as reported by the bootstrap itself over a pipe).

Strongest isolation achievable without Docker, layered so each
mechanism covers the absence of another:

1. Separate interpreter process (``python -I -S``: stdlib only, no
   site-packages, no application code), own process group.
2. Namespaces (network/mount/pid/uts/ipc) + chroot into a tmpfs rootfs
   with read-only system binds and one writable work dir — when the
   API runs as root, or via a user namespace when unprivileged user
   namespaces actually work on the host.
3. Privilege drop to a per-session uid/gid + capability bounding-set
   drop when the API runs as root.
4. Landlock (filesystem confinement + TCP bind/connect denial +
   abstract-socket/signal scoping) — works unprivileged and covers
   hosts where namespaces are unavailable.
5. seccomp-bpf syscall denylist (execve, mount, ptrace, kill,
   connect/bind/listen/accept, unshare/setns, io_uring, bpf, module
   loading, setuid family, setsid/setpgid, ...), socket() restricted
   to AF_UNIX, clone() namespace flags denied.
6. rlimits: address space, CPU time, file size, open files, process
   count (relative to the target uid's baseline), core dumps off.
7. Scrubbed allowlist environment, per-session cwd jail, stdin from
   /dev/null, capped stdout/stderr, process-group kill on timeout or
   cancel, jail cleanup after every run.

None of this makes the subprocess runtime a container: see
docs/security/sandbox-isolation.md for the mechanism table and the
residual risks. The production gate (SANDBOX_ENABLED +
SANDBOX_UNSAFE_SUBPROCESS_ACK) is unchanged.
"""

import hashlib
import json
import logging
import os
import platform
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MAX_CODE_SIZE = 100_000
MAX_WALL_CLOCK_SECONDS = 300

# Landlock filesystem access bits (see linux/landlock.h).
_LL_EXECUTE = 1 << 0
_LL_WRITE_FILE = 1 << 1
_LL_READ_FILE = 1 << 2
_LL_READ_DIR = 1 << 3
_LL_IOCTL_DEV = 1 << 15
_LL_READ_ONLY = _LL_EXECUTE | _LL_READ_FILE | _LL_READ_DIR
_LL_READ_WRITE = ((1 << 16) - 1) & ~((1 << 6) | (1 << 12))  # no MAKE_CHAR/BLOCK
_LL_DEVICE = _LL_READ_FILE | _LL_WRITE_FILE | _LL_IOCTL_DEV
_LL_PROC = _LL_READ_ONLY

# Bootstrap exit code asking for a retry without user namespaces.
_EXIT_RETRY_WITHOUT_USERNS = 75


@dataclass(frozen=True)
class SandboxLimits:
    """Effective, clamped resource limits for one execution."""

    cpu_seconds: int = 30
    memory_mb: int = 256
    disk_mb: int = 64
    wall_clock_seconds: int = 60
    max_processes: int = 4
    max_files: int = 256
    max_output_bytes: int = 1_000_000

    @classmethod
    def from_mapping(
        cls, raw: dict[str, Any] | None, defaults: "SandboxLimits | None" = None
    ) -> "SandboxLimits":
        """Merge user-supplied limits over defaults, clamping every value.

        Unknown keys are ignored; non-numeric values fall back to the
        default for that limit. Nothing a tenant sends can raise a
        limit past the hard ceilings below.
        """
        base = defaults or cls()
        values = raw or {}

        def pick(key: str, default: int, low: int, high: int) -> int:
            candidate = values.get(key, default)
            if isinstance(candidate, bool) or not isinstance(candidate, int | float):
                return default
            return max(low, min(high, int(candidate)))

        return cls(
            cpu_seconds=pick("cpu_seconds", base.cpu_seconds, 1, 120),
            # Below ~128 MiB the interpreter itself cannot reliably run.
            memory_mb=pick("memory_mb", base.memory_mb, 128, 4096),
            disk_mb=pick("disk_mb", base.disk_mb, 1, 1024),
            wall_clock_seconds=pick(
                "wall_clock_seconds", base.wall_clock_seconds, 1, MAX_WALL_CLOCK_SECONDS
            ),
            max_processes=pick("max_processes", base.max_processes, 1, 64),
            max_files=pick("max_files", base.max_files, 32, 1024),
            max_output_bytes=pick(
                "max_output_bytes", base.max_output_bytes, 1024, 16 * 1024 * 1024
            ),
        )

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


# seccomp denylist: syscall name -> errno to return. EPERM (1) for
# everything except clone3, which must return ENOSYS (38) so glibc
# falls back to clone for fork/threads.
_BLOCKED_SYSCALL_ERRNO: dict[str, int] = dict.fromkeys(
    [
        "execve",
        "execveat",
        "mount",
        "umount2",
        "pivot_root",
        "chroot",
        "ptrace",
        "process_vm_readv",
        "process_vm_writev",
        "pidfd_getfd",
        "kcmp",
        "kill",
        "tkill",
        "tgkill",
        "rt_sigqueueinfo",
        "rt_tgsigqueueinfo",
        "pidfd_send_signal",
        "connect",
        "bind",
        "listen",
        "accept",
        "accept4",
        "unshare",
        "setns",
        "io_uring_setup",
        "io_uring_enter",
        "io_uring_register",
        "bpf",
        "perf_event_open",
        "keyctl",
        "add_key",
        "request_key",
        "init_module",
        "finit_module",
        "delete_module",
        "kexec_load",
        "kexec_file_load",
        "reboot",
        "swapon",
        "swapoff",
        "sethostname",
        "setdomainname",
        "settimeofday",
        "clock_settime",
        "clock_adjtime",
        "adjtimex",
        "syslog",
        "acct",
        "quotactl",
        "personality",
        "fanotify_init",
        "open_by_handle_at",
        "name_to_handle_at",
        "open_tree",
        "move_mount",
        "fsopen",
        "fsconfig",
        "fsmount",
        "fspick",
        "mount_setattr",
        "landlock_create_ruleset",
        "landlock_add_rule",
        "landlock_restrict_self",
        "seccomp",
        "mknod",
        "mknodat",
        "mq_open",
        "setuid",
        "setgid",
        "setreuid",
        "setregid",
        "setresuid",
        "setresgid",
        "setfsuid",
        "setfsgid",
        "setgroups",
        "capset",
        "setsid",
        "setpgid",
        "migrate_pages",
        "move_pages",
        "mbind",
        "set_mempolicy",
        "lookup_dcookie",
        "modify_ldt",
        "ioperm",
        "iopl",
    ],
    1,
)
_BLOCKED_SYSCALL_ERRNO["clone3"] = 38  # ENOSYS: force glibc clone fallback

# Syscall numbers per architecture (x86_64: asm/unistd_64.h;
# aarch64: asm-generic/unistd.h). Architectures not listed get no
# seccomp profile and report seccomp as inactive.
_SYSCALL_NUMBERS: dict[str, dict[str, int]] = {
    "x86_64": {
        "read": 0,
        "socket": 41,
        "connect": 42,
        "accept": 43,
        "bind": 49,
        "listen": 50,
        "clone": 56,
        "execve": 59,
        "kill": 62,
        "ptrace": 101,
        "syslog": 103,
        "setuid": 105,
        "setgid": 106,
        "setpgid": 109,
        "setsid": 112,
        "capset": 126,
        "rt_sigqueueinfo": 129,
        "mknod": 133,
        "personality": 135,
        "modify_ldt": 154,
        "pivot_root": 155,
        "adjtimex": 159,
        "chroot": 161,
        "acct": 163,
        "settimeofday": 164,
        "mount": 165,
        "umount2": 166,
        "swapon": 167,
        "swapoff": 168,
        "reboot": 169,
        "sethostname": 170,
        "setdomainname": 171,
        "iopl": 172,
        "ioperm": 173,
        "init_module": 175,
        "delete_module": 176,
        "quotactl": 179,
        "tkill": 200,
        "lookup_dcookie": 212,
        "clock_settime": 227,
        "tgkill": 234,
        "mbind": 237,
        "set_mempolicy": 238,
        "get_mempolicy": 239,
        "mq_open": 240,
        "add_key": 248,
        "request_key": 249,
        "keyctl": 250,
        "migrate_pages": 256,
        "mknodat": 259,
        "unshare": 272,
        "move_pages": 279,
        "accept4": 288,
        "perf_event_open": 298,
        "fanotify_init": 300,
        "name_to_handle_at": 303,
        "open_by_handle_at": 304,
        "clock_adjtime": 305,
        "setns": 308,
        "process_vm_readv": 310,
        "process_vm_writev": 311,
        "kcmp": 312,
        "finit_module": 313,
        "seccomp": 317,
        "bpf": 321,
        "execveat": 322,
        "setresuid": 117,
        "setresgid": 119,
        "setreuid": 113,
        "setregid": 114,
        "setfsuid": 122,
        "setfsgid": 123,
        "setgroups": 116,
        "rt_tgsigqueueinfo": 297,
        "kexec_load": 246,
        "kexec_file_load": 320,
        "io_uring_setup": 425,
        "io_uring_enter": 426,
        "io_uring_register": 427,
        "open_tree": 428,
        "move_mount": 429,
        "fsopen": 430,
        "fsconfig": 431,
        "fsmount": 432,
        "fspick": 433,
        "clone3": 435,
        "pidfd_getfd": 438,
        "mount_setattr": 442,
        "landlock_create_ruleset": 444,
        "landlock_add_rule": 445,
        "landlock_restrict_self": 446,
        "pidfd_send_signal": 424,
    },
    "aarch64": {
        "socket": 198,
        "connect": 203,
        "accept": 202,
        "bind": 200,
        "listen": 201,
        "clone": 220,
        "execve": 221,
        "kill": 129,
        "ptrace": 117,
        "syslog": 116,
        "setuid": 146,
        "setgid": 144,
        "setpgid": 154,
        "setsid": 157,
        "capset": 91,
        "rt_sigqueueinfo": 138,
        "mknodat": 33,
        "personality": 92,
        "pivot_root": 41,
        "adjtimex": 171,
        "chroot": 51,
        "acct": 89,
        "settimeofday": 170,
        "mount": 40,
        "umount2": 39,
        "swapon": 224,
        "swapoff": 225,
        "reboot": 142,
        "sethostname": 161,
        "setdomainname": 162,
        "init_module": 105,
        "delete_module": 106,
        "quotactl": 60,
        "tkill": 130,
        "lookup_dcookie": 18,
        "clock_settime": 112,
        "tgkill": 131,
        "mbind": 235,
        "set_mempolicy": 237,
        "mq_open": 180,
        "add_key": 217,
        "request_key": 218,
        "keyctl": 219,
        "migrate_pages": 238,
        "unshare": 97,
        "move_pages": 239,
        "accept4": 242,
        "perf_event_open": 241,
        "fanotify_init": 262,
        "name_to_handle_at": 264,
        "open_by_handle_at": 265,
        "clock_adjtime": 266,
        "setns": 268,
        "process_vm_readv": 270,
        "process_vm_writev": 271,
        "kcmp": 272,
        "finit_module": 273,
        "seccomp": 277,
        "bpf": 280,
        "execveat": 281,
        "setresuid": 147,
        "setresgid": 149,
        "setreuid": 145,
        "setregid": 143,
        "setfsuid": 151,
        "setfsgid": 152,
        "setgroups": 159,
        "rt_tgsigqueueinfo": 240,
        "kexec_load": 104,
        "kexec_file_load": 294,
        "io_uring_setup": 425,
        "io_uring_enter": 426,
        "io_uring_register": 427,
        "open_tree": 428,
        "move_mount": 429,
        "fsopen": 430,
        "fsconfig": 431,
        "fsmount": 432,
        "fspick": 433,
        "clone3": 435,
        "pidfd_getfd": 438,
        "mount_setattr": 442,
        "landlock_create_ruleset": 444,
        "landlock_add_rule": 445,
        "landlock_restrict_self": 446,
        "pidfd_send_signal": 424,
    },
}

_AUDIT_ARCH: dict[str, int] = {
    "x86_64": 0xC000003E,
    "aarch64": 0xC00000B7,
}

# clone() flags that create namespaces: NEWNS|NEWUTS|NEWIPC|NEWUSER|
# NEWPID|NEWNET|NEWCGROUP|NEWTIME.
_CLONE_NAMESPACE_MASK = (
    0x00020000 | 0x04000000 | 0x08000000 | 0x10000000 | 0x20000000 | 0x40000000 | 0x02000000 | 0x80
)


def _seccomp_spec() -> dict[str, Any] | None:
    machine = platform.machine().lower()
    numbers = _SYSCALL_NUMBERS.get(machine)
    audit_arch = _AUDIT_ARCH.get(machine)
    if sys.platform != "linux" or numbers is None or audit_arch is None:
        return None
    blocked = [
        [numbers[name], err]
        for name, err in sorted(_BLOCKED_SYSCALL_ERRNO.items())
        if name in numbers
    ]
    return {
        "audit_arch": audit_arch,
        "blocked": blocked,
        "arg_checks": [
            # socket(domain, ...): AF_UNIX (1) only.
            {"nr": numbers["socket"], "arg": 0, "mask": 0xFFFFFFFF, "value": 1, "errno": 1},
            # clone(flags, ...): no namespace creation.
            {
                "nr": numbers["clone"],
                "arg": 0,
                "mask": _CLONE_NAMESPACE_MASK,
                "value": 0,
                "errno": 1,
            },
        ],
    }


def _system_paths() -> list[str]:
    """Read-only system paths the interpreter needs after confinement."""
    candidates = [
        sys.base_prefix,
        sysconfig.get_path("stdlib"),
        "/usr/lib",
        "/usr/share/zoneinfo",
        "/etc/ssl/certs",
        "/etc/localtime",
    ]
    paths: list[str] = []
    for candidate in candidates:
        if candidate and os.path.exists(candidate) and candidate not in paths:
            paths.append(candidate)
    return paths


def _count_processes_for_uid(uid: int) -> int:
    count = 0
    try:
        entries = os.listdir("/proc")
    except OSError:
        return 0
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/status", encoding="ascii", errors="ignore") as fh:
                for line in fh:
                    if line.startswith("Uid:"):
                        if int(line.split()[1]) == uid:
                            count += 1
                        break
        except (OSError, ValueError, IndexError):
            continue
    return count


def _pick_session_uid(session_id: str) -> int:
    """Per-session uid for privilege drop when the API runs as root.

    A distinct uid per session makes RLIMIT_NPROC and file ownership
    per-session instead of shared with every other tenant (or with
    ``nobody``). Falls back to nobody if no candidate is free.
    """
    try:
        import pwd
    except ImportError:  # non-POSIX: privilege drop is unavailable anyway
        return 65534
    digest = int(hashlib.sha256(session_id.encode()).hexdigest()[:8], 16)
    for offset in range(64):
        uid = 61000 + (digest + offset) % 3000
        try:
            pwd.getpwuid(uid)
            continue  # a real account owns this uid
        except KeyError:
            pass
        if _count_processes_for_uid(uid) == 0:
            return uid
    return 65534


def _scrubbed_env() -> dict[str, str]:
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/work",
        "TMPDIR": "/work/tmp",
        "LANG": "C.UTF-8",
        "TERM": "dumb",
        "USER": "sandbox",
        "LOGNAME": "sandbox",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def _bootstrap_source() -> str:
    return Path(__file__).with_name("bootstrap.py").read_text(encoding="utf-8")


class _CappedReader(threading.Thread):
    """Drain a pipe, keeping at most ``cap`` bytes (discard the rest).

    Draining past the cap matters: a child writing megabytes must not
    block on a full pipe or die with SIGPIPE just because we stopped
    reading.
    """

    def __init__(self, stream: Any, cap: int) -> None:
        super().__init__(daemon=True)
        self._stream = stream
        self._cap = cap
        self.data = b""
        self.truncated = False

    def run(self) -> None:
        chunks: list[bytes] = []
        kept = 0
        try:
            while True:
                chunk = self._stream.read1(65536)
                if not chunk:
                    break
                if kept < self._cap:
                    take = chunk[: self._cap - kept]
                    chunks.append(take)
                    kept += len(take)
                    if len(take) < len(chunk):
                        self.truncated = True
                else:
                    self.truncated = True
        except (OSError, ValueError):
            pass
        self.data = b"".join(chunks)


def terminate_process_group(proc: subprocess.Popen[bytes], grace_seconds: float = 2.0) -> None:
    """TERM then KILL the child's whole process group; wait for it to empty."""
    if sys.platform == "win32":
        try:
            proc.kill()
        except OSError:
            pass
        return
    # start_new_session makes the child a session/group leader, so the
    # pgid is the child pid. (os.getpgid would fail once the leader
    # has been reaped, even if group members are still alive.)
    pgid = proc.pid
    for sig, wait in ((signal.SIGTERM, grace_seconds), (signal.SIGKILL, 2.0)):
        try:
            os.killpg(pgid, sig)
        except (ProcessLookupError, PermissionError):
            return
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                os.killpg(pgid, 0)
            except ProcessLookupError:
                return
            except PermissionError:
                return
            if proc.poll() is not None:
                # Leader is gone; give group members a moment, then
                # escalate on the next loop iteration.
                try:
                    os.killpg(pgid, 0)
                except ProcessLookupError:
                    return
            time.sleep(0.02)


def _remove_jail(exec_dir: str) -> None:
    """Delete the jail even if user code chmodded its files read-only."""

    def _on_exc(func: Any, path: str, _exc: BaseException) -> None:
        try:
            os.chmod(path, 0o700)
            func(path)
        except OSError:
            pass

    shutil.rmtree(exec_dir, onexc=_on_exc)
    if os.path.exists(exec_dir):
        logger.warning("sandbox jail cleanup incomplete: %s", exec_dir)


def _unreported_mechanisms(detail: str) -> dict[str, dict[str, Any]]:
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
    mechanisms = {name: {"active": False, "detail": detail} for name in names}
    # These three are enforced by the parent regardless of the report.
    mechanisms["process_separation"] = {
        "active": True,
        "detail": "separate interpreter process, own process group",
    }
    mechanisms["wall_clock_timeout"] = {
        "active": True,
        "detail": "parent kills the whole process group",
    }
    mechanisms["output_cap"] = {
        "active": True,
        "detail": "parent caps captured stdout/stderr",
    }
    mechanisms["env_scrub"] = {
        "active": True,
        "detail": "allowlist environment only; no API secrets",
    }
    return mechanisms


def run_isolated(
    *,
    session_id: str,
    code: str,
    limits: SandboxLimits,
    wall_clock_seconds: int,
    jail_base_dir: str = "",
    require_kernel_isolation: bool = False,
    on_spawn: Any = None,
    is_cancelled: Any = None,
) -> dict[str, Any]:
    """Run *code* once under the isolation stack; blocking, thread-safe.

    Returns the execution result dict including the mechanism report
    the bootstrap sent back (or an honest "unreported" report when the
    bootstrap died before reporting). Retries once without user
    namespaces when the bootstrap asks (exit 75, no user code ran).
    """
    attempt_userns = True
    while True:
        result = _run_once(
            session_id=session_id,
            code=code,
            limits=limits,
            wall_clock_seconds=wall_clock_seconds,
            jail_base_dir=jail_base_dir,
            require_kernel_isolation=require_kernel_isolation,
            attempt_userns=attempt_userns,
            on_spawn=on_spawn,
            is_cancelled=is_cancelled,
        )
        if result.pop("_retry_without_userns", False) and attempt_userns:
            attempt_userns = False
            continue
        return result


def _run_once(
    *,
    session_id: str,
    code: str,
    limits: SandboxLimits,
    wall_clock_seconds: int,
    jail_base_dir: str,
    require_kernel_isolation: bool,
    attempt_userns: bool,
    on_spawn: Any,
    is_cancelled: Any,
) -> dict[str, Any]:
    started = time.monotonic()
    base = jail_base_dir or None
    if base:
        os.makedirs(base, exist_ok=True)
    exec_dir = tempfile.mkdtemp(prefix="omnexa-sandbox-", dir=base)
    work_dir = os.path.join(exec_dir, "work")
    rootfs_dir = os.path.join(exec_dir, "rootfs")
    os.makedirs(os.path.join(work_dir, "tmp"))
    os.makedirs(rootfs_dir)
    os.chmod(exec_dir, 0o700)
    os.chmod(work_dir, 0o700)

    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    target_uid = _pick_session_uid(session_id) if is_root else getattr(os, "getuid", lambda: -1)()
    target_gid = target_uid if is_root else getattr(os, "getgid", lambda: -1)()
    if is_root:
        os.chown(exec_dir, target_uid, target_gid)
        os.chown(work_dir, target_uid, target_gid)
        os.chown(os.path.join(work_dir, "tmp"), target_uid, target_gid)
    # RLIMIT_NPROC counts every task of the real uid, so the limit is
    # the uid's current baseline plus the session allowance (plus a
    # small slack for interpreter threads). With a per-session uid the
    # baseline is ~0 and the limit is effectively per-session.
    baseline = _count_processes_for_uid(target_uid) if sys.platform == "linux" else 0
    nproc_limit = baseline + limits.max_processes + 2

    code_name = "main.py"
    code_path = os.path.join(work_dir, code_name)
    with open(code_path, "w", encoding="utf-8") as handle:
        handle.write(code)
    os.chmod(code_path, 0o600)
    if is_root:
        os.chown(code_path, target_uid, target_gid)

    system_paths = _system_paths()
    # Only topmost paths need binds; nested ones are covered by their
    # parent bind (e.g. /usr covers /usr/lib and the stdlib).
    bind_paths: list[str] = []
    for path in sorted(system_paths, key=len):
        if path == "/etc/localtime":  # recreated as a symlink in the rootfs
            continue
        if any(path == parent or path.startswith(parent + "/") for parent in bind_paths):
            continue
        bind_paths.append(path)
    binds = [
        {"src": path, "dst": path, "readonly": True, "noexec": False, "nodev": True}
        for path in bind_paths
    ]
    if os.path.isdir("/usr") and "/usr" not in system_paths:
        binds.append(
            {"src": "/usr", "dst": "/usr", "readonly": True, "noexec": False, "nodev": True}
        )
    grants_chroot = [
        # Listing the rootfs itself is harmless (it contains only the
        # binds below) and normal code expects os.listdir("/") to work.
        {"path": "/", "access": _LL_READ_DIR},
        {"path": "/work", "access": _LL_READ_WRITE, "required": True},
        {"path": "/usr", "access": _LL_READ_ONLY},
        {"path": "/etc", "access": _LL_READ_ONLY},
        {"path": "/dev", "access": _LL_DEVICE},
        {"path": "/proc", "access": _LL_PROC},
    ] + [
        {"path": path, "access": _LL_READ_ONLY}
        for path in system_paths
        if path != "/usr" and not path.startswith(("/usr/", "/etc/"))
    ]
    grants_host = (
        [
            {"path": work_dir, "access": _LL_READ_WRITE, "required": True},
            {"path": "/proc", "access": _LL_PROC},
        ]
        + [{"path": path, "access": _LL_READ_ONLY} for path in system_paths]
        + [
            {"path": f"/dev/{device}", "access": _LL_DEVICE}
            for device in ("null", "zero", "urandom", "random", "full")
            if os.path.exists(f"/dev/{device}")
        ]
    )

    config = {
        "limits": limits.to_dict(),
        "nproc_limit": nproc_limit,
        "work_dir_host": work_dir,
        "rootfs_dir_host": rootfs_dir,
        "code_name": code_name,
        "target_uid": target_uid,
        "target_gid": target_gid,
        "real_uid": os.getuid() if hasattr(os, "getuid") else None,
        "attempt_userns": attempt_userns,
        "require_kernel_isolation": require_kernel_isolation,
        "binds": binds,
        "landlock_grants_chroot": grants_chroot,
        "landlock_grants_host": grants_host,
        "seccomp": _seccomp_spec(),
    }
    config_path = os.path.join(exec_dir, "config.json")
    with open(config_path, "w", encoding="utf-8") as handle:
        json.dump(config, handle)
    os.chmod(config_path, 0o600)

    status_read, status_write = os.pipe()
    os.set_inheritable(status_write, True)
    env = _scrubbed_env()
    if not is_root:
        # Without a chroot, HOME/TMPDIR must point at the real jail.
        env["HOME"] = work_dir
        env["TMPDIR"] = os.path.join(work_dir, "tmp")
    timed_out = False
    proc: subprocess.Popen[bytes] | None = None
    stdout_reader: _CappedReader | None = None
    stderr_reader: _CappedReader | None = None
    status_chunks: list[bytes] = []

    def _read_status() -> None:
        try:
            while True:
                chunk = os.read(status_read, 65536)
                if not chunk:
                    break
                status_chunks.append(chunk)
        except OSError:
            pass

    status_thread = threading.Thread(target=_read_status, daemon=True)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-I", "-S", "-c", _bootstrap_source(), config_path, str(status_write)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=work_dir,
            env=env,
            start_new_session=sys.platform != "win32",
            pass_fds=(status_write,),
            close_fds=True,
        )
        os.close(status_write)
        status_write = -1
        if on_spawn is not None:
            on_spawn(proc)
        assert proc.stdout is not None and proc.stderr is not None
        stdout_reader = _CappedReader(proc.stdout, limits.max_output_bytes)
        stderr_reader = _CappedReader(proc.stderr, limits.max_output_bytes)
        stdout_reader.start()
        stderr_reader.start()
        status_thread.start()
        try:
            proc.wait(timeout=wall_clock_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            terminate_process_group(proc)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        # Reap any group members the code left behind (daemon children
        # cannot setsid away: seccomp blocks setsid/setpgid where
        # available; elsewhere this is best-effort).
        if sys.platform != "win32":
            try:
                os.killpg(proc.pid, 0)
            except (ProcessLookupError, PermissionError):
                pass
            else:
                terminate_process_group(proc, grace_seconds=0.5)
        stdout_reader.join(timeout=5)
        stderr_reader.join(timeout=5)
        status_thread.join(timeout=5)
    finally:
        if status_write >= 0:
            os.close(status_write)
        os.close(status_read)
        _remove_jail(exec_dir)

    assert proc is not None and stdout_reader is not None and stderr_reader is not None
    duration_ms = int((time.monotonic() - started) * 1000)
    stdout = stdout_reader.data.decode("utf-8", errors="replace")
    stderr = stderr_reader.data.decode("utf-8", errors="replace")
    truncated = stdout_reader.truncated or stderr_reader.truncated

    mechanisms: dict[str, dict[str, Any]] | None = None
    report_extra: dict[str, Any] = {}
    raw_status = b"".join(status_chunks).splitlines()
    if raw_status:
        try:
            report = json.loads(raw_status[0].decode("utf-8", errors="replace"))
            if isinstance(report.get("mechanisms"), dict):
                mechanisms = report["mechanisms"]
                report_extra = {key: value for key, value in report.items() if key != "mechanisms"}
        except (ValueError, UnicodeDecodeError):
            mechanisms = None

    if proc.returncode == _EXIT_RETRY_WITHOUT_USERNS and mechanisms is None and not timed_out:
        return {"_retry_without_userns": True}

    if mechanisms is None:
        mechanisms = _unreported_mechanisms(
            "bootstrap did not report (died during setup); only "
            "parent-enforced mechanisms are claimed"
        )
        if not stderr:
            stderr = "sandbox bootstrap failed before reporting isolation status"

    cancelled = bool(is_cancelled and is_cancelled())
    if timed_out:
        status = "timeout"
        if not stderr:
            stderr = f"execution timed out after {wall_clock_seconds}s"
    elif cancelled:
        status = "cancelled"
    elif proc.returncode == 0:
        status = "completed"
    else:
        status = "failed"

    return {
        "status": status,
        "stdout": stdout,
        "stderr": stderr,
        "exit_code": proc.returncode,
        "truncated": truncated,
        "duration_ms": duration_ms,
        "isolation": mechanisms,
        "limits": limits.to_dict(),
        "uid": report_extra.get("uid"),
        "chrooted": bool(report_extra.get("chrooted", False)),
    }


_probe_lock = threading.Lock()
_probe_cache: dict[tuple[str, bool], tuple[float, dict[str, dict[str, Any]]]] = {}
_PROBE_TTL_SECONDS = 300.0


def probe_isolation(
    limits: SandboxLimits,
    *,
    jail_base_dir: str = "",
    require_kernel_isolation: bool = False,
) -> dict[str, dict[str, Any]]:
    """Report mechanisms by actually running a trivial program.

    Cached for five minutes. This is the only honest way to answer
    "which mechanisms are active here": it exercises the exact code
    path a real execution takes, on this host, as this uid.
    """
    cache_key = (jail_base_dir, require_kernel_isolation)
    now = time.monotonic()
    with _probe_lock:
        cached = _probe_cache.get(cache_key)
        if cached and now - float(cached[0]) < _PROBE_TTL_SECONDS:
            return dict(cached[1])
    result = run_isolated(
        session_id="isolation-probe",
        code="print('omnexa-sandbox-probe')\n",
        limits=limits,
        wall_clock_seconds=15,
        jail_base_dir=jail_base_dir,
        require_kernel_isolation=require_kernel_isolation,
    )
    mechanisms: dict[str, dict[str, Any]] = result["isolation"]
    with _probe_lock:
        _probe_cache[cache_key] = (now, mechanisms)
    return dict(mechanisms)
