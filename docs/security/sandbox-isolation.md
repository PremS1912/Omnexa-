# Sandbox Isolation (Phase 12)

The sandbox executes untrusted Python in a **separate interpreter process** with
layered kernel isolation — the strongest isolation achievable without Docker.
It is **not a container**, and production execution remains fail-closed behind
`SANDBOX_ENABLED=true`, `SANDBOX_UNSAFE_SUBPROCESS_ACK=true`, **and**
`SANDBOX_REQUIRE_KERNEL_ISOLATION=true` (fault review H6: without kernel
network/filesystem isolation the Python-level socket guard is bypassable via
`ctypes`; seccomp — which denies `connect`/`bind`/`listen`/`accept` and
restricts `socket()` to `AF_UNIX` — is the authoritative boundary, so
production must refuse to run when it cannot be applied). Per-organization
session quotas (`SANDBOX_MAX_SESSIONS_PER_ORG`, default 5) bound concurrent
sessions. Browser automation likewise fails closed in production when the
operator allowlist ceiling `BROWSER_ALLOWED_HOSTS` is empty, and bounds
sessions with `BROWSER_MAX_SESSIONS_PER_ORG` (default 5). For
untrusted multi-tenant execution, a container/VM runtime is still the
recommendation (ADR-0013, ADR-0016); this stack narrows the gap until one
exists and reports honestly what it could and could not apply on the host.

## How an execution runs

1. The API creates a per-session jail directory (mode `0700`) with a writable
   `work/` sub-directory, writes the user code to `work/main.py`, and spawns a
   trusted bootstrap in a fresh interpreter: `python -I -S -c <bootstrap>`.
   `-I -S` means **stdlib only** — no site-packages, no application code, no
   `PYTHONPATH`. The child gets an allowlist environment (no API secrets),
   stdin from `/dev/null`, its own process group, and capped stdout/stderr
   pipes drained by the parent.
2. The bootstrap applies every mechanism it can, in order, **before** user
   code runs: namespaces → chroot bind mounts → privilege/capability drop →
   `no_new_privs` → Landlock → rlimits → seccomp → Python socket guard.
3. The bootstrap reports the mechanisms it actually applied to the parent over
   an inherited pipe. That report is returned in every execute response
   (`isolation` field) and from `GET /api/v1/sandbox/status` (probed by
   running a trivial program through the same stack, cached 5 minutes). A
   mechanism that could not be applied is reported `active: false` with the
   reason — never claimed.
4. The parent enforces the wall-clock limit by killing the whole process
   group (TERM, then KILL), reaps any children the code left behind, caps
   captured output (draining past the cap so the child never blocks on a
   full pipe), and deletes the jail after every run.

## Mechanism table

| Mechanism | What it does | When active |
|---|---|---|
| Process separation | Fresh `python -I -S` interpreter, own process group; user code never runs in the API process | Always |
| Network namespace | `CLONE_NEWNET`: only a down loopback interface exists | API as root, or usable user namespace |
| Mount namespace + chroot | tmpfs rootfs; read-only binds for system paths (`/usr`, certs); `/work` is the only writable path (`noexec,nosuid,nodev`); minimal `/etc`, `/dev` (`null/zero/urandom/random/full`), `/proc` with `subset=pid` | API as root, or usable user namespace |
| PID namespace | User code is pid 1 in its own namespace; host processes hidden | API as root, or usable user namespace |
| User namespace | API uid mapped to fake root inside so NET/NS/PID namespaces become available unprivileged; if mapping/mounts are refused (e.g. AppArmor-restricted user namespaces) the run retries without it | Non-root API on hosts permitting unprivileged user namespaces |
| Privilege drop | Root → per-session uid/gid (distinct per session, so `RLIMIT_NPROC` and file ownership are per-session), supplementary groups cleared | API as root |
| Capability drop | Entire capability bounding set dropped before `setuid` | API as root (or inside a user namespace) |
| `no_new_privileges` | `PR_SET_NO_NEW_PRIVS` + non-dumpable: setuid binaries in the read-only binds cannot regain privilege | Linux |
| Landlock | Filesystem confined to the jail (rw) + read-only system paths; TCP bind/connect denied (ABI ≥ 4); abstract unix sockets and signals scoped to the sandbox domain (ABI ≥ 6) | Linux ≥ 5.13 with Landlock LSM enabled; works unprivileged |
| seccomp-bpf | ~90 syscalls denied: `execve`, mount/umount, `ptrace`, `kill` family, `connect/bind/listen/accept`, `unshare/setns`, `io_uring`, `bpf`, module/kexec loading, setuid family, `setsid/setpgid`, `mknod`, Landlock/seccomp reconfiguration, …; `socket()` limited to `AF_UNIX`; `clone()` namespace flags denied; `clone3` → `ENOSYS` (glibc falls back to `clone`) | Linux x86_64/aarch64 |
| rlimits | `RLIMIT_AS` (memory), `RLIMIT_CPU`, `RLIMIT_FSIZE` (file size), `RLIMIT_NOFILE`, `RLIMIT_NPROC` (baseline + session allowance), core dumps off, stack cap | POSIX |
| Wall-clock timeout | Parent kills the whole process group at the limit; partial output preserved | Always |
| Output cap | stdout/stderr each capped (`max_output_bytes`), `truncated` reported | Always |
| Env scrub | Allowlist environment only (`PATH/HOME/TMPDIR/LANG/…`); API secrets never enter the child | Always |
| Cwd jail | cwd is the per-session `work/` dir (`/work` in the chroot); jail deleted after every run | Always |
| Socket wrapper | Python-level guard raising `PermissionError` for non-`AF_UNIX` sockets/DNS | Always — **defence-in-depth only**, bypassable via ctypes; kernel mechanisms above are authoritative |

## Fallback matrix (what actually happens where)

| Host | Namespaces/chroot | uid drop | Landlock | seccomp | Network | Filesystem |
|---|---|---|---|---|---|---|
| Linux, API as root | ✅ net/mount/pid/uts/ipc + chroot | ✅ per-session uid | ✅ if LSM enabled | ✅ | netns + seccomp + Landlock | chroot + Landlock |
| Linux, non-root, user namespaces usable | ✅ via user namespace (fake root inside) | ❌ (real uid = API uid) | ✅ if LSM enabled | ✅ | netns + seccomp + Landlock | chroot + Landlock |
| Linux, non-root, user namespaces blocked (e.g. AppArmor `apparmor_restrict_unprivileged_userns=1`, many containers) | ❌ reported inactive | ❌ shares API uid | ✅ if LSM enabled | ✅ | seccomp + Landlock TCP denial | Landlock |
| Linux, no Landlock LSM | as above | as above | ❌ reported inactive | ✅ | netns and/or seccomp | chroot if available, else cwd jail only |
| macOS / Windows dev | ❌ | ❌ | ❌ | ❌ | socket wrapper only | cwd jail only; rlimits on macOS |

Set `SANDBOX_REQUIRE_KERNEL_ISOLATION=true` to refuse execution unless kernel
network **and** filesystem isolation (namespace/Landlock/seccomp) are
available on the host.

## Limits and configuration

Defaults come from `SANDBOX_CPU_SECONDS` (30), `SANDBOX_MEMORY_MB` (256),
`SANDBOX_DISK_MB` (64, per-file `RLIMIT_FSIZE`), `SANDBOX_WALL_CLOCK_SECONDS`
(60), `SANDBOX_MAX_PROCESSES` (4), `SANDBOX_MAX_FILES` (256 open files),
`SANDBOX_MAX_OUTPUT_BYTES` (1 MiB per stream), `SANDBOX_JAIL_DIR` (system
temp), `SANDBOX_REQUIRE_KERNEL_ISOLATION` (false). Per-session
`resource_limits` override defaults but are clamped to hard ceilings
(cpu ≤ 120 s, memory 128 MiB–4 GiB, disk ≤ 1 GiB, wall ≤ 300 s,
processes ≤ 64, files ≤ 1024, output ≤ 16 MiB); the effective clamped limits
are stored on the session and returned with every execution.

## Compatibility notes (deliberate restrictions)

- **Stdlib only.** Third-party packages are not importable in the sandbox.
- **No subprocesses.** `execve` is blocked by seccomp where available;
  `subprocess` and `multiprocessing` spawn fail. Threads and `os.fork`
  (within `max_processes`) work; `AF_UNIX` socketpairs work.
- **No network, ever.** There is no option to enable egress.
- **Signals:** `kill`/`tgkill` are blocked (a sandbox must not signal host
  processes); `signal.alarm` + handlers work, `signal.raise_signal` does not.
- **stdin** is `/dev/null` (immediate EOF). Code size ≤ 100 000 characters.
- Files written in `work/` are deleted after the run; there is no file
  download API.

## Residual risk

- **Not a container.** The sandbox shares the host kernel: a kernel exploit
  escapes everything above. There is no cgroup accounting, so limits are
  per-process (total memory/CPU across forked children and concurrent
  sessions is bounded only by `max_processes × per-process limits` and host
  capacity; likewise `RLIMIT_FSIZE` caps each file but there is no aggregate
  disk quota on the jail), and side channels (timing, cache, `/proc` subset metadata) are
  not addressed.
- When the API is non-root and user namespaces are blocked, sandbox code
  shares the API uid: Landlock/seccomp are the boundary, and a mechanism
  failure there (old kernel, Landlock LSM disabled) degrades to process
  separation + rlimits + the bypassable socket guard. The status endpoint
  and execute responses say exactly which case you are in;
  `SANDBOX_REQUIRE_KERNEL_ISOLATION=true` fails closed instead.
- Read-only system paths (`/usr`, CA certs) are visible inside the sandbox;
  they contain no secrets but do fingerprint the host.
- **Recommendation unchanged:** for untrusted multi-tenant execution, run
  the container runtime (ADR-0016) or a VM/microVM sandbox. Until then,
  keep the production gate on and treat enabling it as an explicit risk
  acceptance.
