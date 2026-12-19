"""Sandbox isolation tests (P12 hardening).

Direct runtime tests: each execution goes through the real isolation
stack (bootstrap subprocess) on this host. Assertions about kernel
mechanisms are conditional on the mechanism report the bootstrap
returns — a mechanism reported inactive is never asserted as if it
worked; instead the test asserts the report is honest about it. On a
Linux host with namespaces/Landlock/seccomp available (the CI/dev
case) the strong assertions all run.
"""

import asyncio
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from omnexa.core.config import get_settings
from omnexa.domains.sandbox.exceptions import SandboxError
from omnexa.domains.sandbox.isolation import SandboxLimits
from omnexa.domains.sandbox.protocol import LocalProcessSandboxRuntime
from omnexa.domains.sandbox.service import SandboxService

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="kernel isolation stack is Linux/macOS only"
)


async def _run(
    code: str,
    *,
    limits: dict[str, Any] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    runtime = LocalProcessSandboxRuntime()
    session_id = str(uuid.uuid4())
    await runtime.create_session("org-test", session_id=session_id, limits=limits)
    try:
        return await runtime.execute(session_id, code, timeout=timeout)
    finally:
        await runtime.destroy(session_id)


def _active(result: dict[str, Any], mechanism: str) -> bool:
    return bool(result["isolation"][mechanism]["active"])


def _kernel_fs_confined(result: dict[str, Any]) -> bool:
    return _active(result, "mount_namespace_chroot") or _active(result, "landlock")


def _kernel_network_blocked(result: dict[str, Any]) -> bool:
    return (
        _active(result, "network_namespace")
        or _active(result, "seccomp")
        or _active(result, "landlock")
    )


@pytest.mark.asyncio
async def test_normal_code_still_runs() -> None:
    result = await _run(
        "import json, math, os, threading\n"
        "print('hello', math.sqrt(16))\n"
        "print(json.dumps({'cwd_is_work': os.getcwd().endswith('work')}))\n"
        "open('out.txt', 'w').write('data')\n"
        "print('readback', open('out.txt').read())\n"
        "t = threading.Thread(target=lambda: print('thread ok'))\n"
        "t.start(); t.join()\n"
    )
    assert result["status"] == "completed", result
    assert "hello 4.0" in result["stdout"]
    assert '"cwd_is_work": true' in result["stdout"]
    assert "readback data" in result["stdout"]
    assert "thread ok" in result["stdout"]
    assert result["exit_code"] == 0
    assert result["duration_ms"] is not None
    # Parent-enforced mechanisms are always claimed; bootstrap-reported
    # ones carry a detail either way.
    for name in ("process_separation", "wall_clock_timeout", "output_cap", "env_scrub"):
        assert _active(result, name), result["isolation"][name]
    for mechanism in result["isolation"].values():
        assert mechanism["detail"]


@pytest.mark.asyncio
async def test_env_secret_not_visible(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OMNEXA_TEST_SECRET", "super-secret-value-12345")
    result = await _run(
        "import os\nprint(sorted(os.environ))\nprint(os.environ.get('OMNEXA_TEST_SECRET'))\n"
    )
    assert result["status"] == "completed", result
    assert "super-secret-value-12345" not in result["stdout"]
    assert "OMNEXA_TEST_SECRET" not in result["stdout"]
    assert "None" in result["stdout"]


@pytest.mark.asyncio
async def test_memory_bomb_killed() -> None:
    result = await _run(
        "chunks = []\nwhile True:\n    chunks.append(bytearray(16 * 1024 * 1024))\n",
        limits={"memory_mb": 256, "wall_clock_seconds": 20},
        timeout=20,
    )
    # RLIMIT_AS turns the bomb into MemoryError (or a kill), quickly —
    # it must not OOM the host or run to the wall-clock limit.
    assert result["status"] in ("failed", "timeout"), result
    assert result["duration_ms"] < 15_000, result
    if _active(result, "rlimits"):
        assert result["status"] == "failed", result
        assert "MemoryError" in result["stderr"], result


@pytest.mark.asyncio
async def test_infinite_loop_timed_out() -> None:
    started = time.monotonic()
    result = await _run(
        "print('starting', flush=True)\nwhile True:\n    pass\n",
        limits={"cpu_seconds": 60, "wall_clock_seconds": 30},
        timeout=2,
    )
    elapsed = time.monotonic() - started
    assert result["status"] == "timeout", result
    assert "starting" in result["stdout"]  # partial output preserved
    assert elapsed < 10, elapsed


@pytest.mark.asyncio
async def test_cpu_limit_kills_busy_loop() -> None:
    result = await _run(
        "while True:\n    pass\n",
        limits={"cpu_seconds": 1, "wall_clock_seconds": 30},
        timeout=30,
    )
    if not _active(result, "rlimits"):
        pytest.skip(f"rlimits inactive here: {result['isolation']['rlimits']}")
    # SIGXCPU/SIGKILL from RLIMIT_CPU, long before the 30s wall clock.
    assert result["status"] == "failed", result
    assert result["duration_ms"] < 10_000, result


@pytest.mark.asyncio
async def test_network_attempt_blocked() -> None:
    result = await _run(
        "import socket\n"
        "for label, attempt in [\n"
        "    ('connect', lambda: socket.create_connection(('1.1.1.1', 80), timeout=3)),\n"
        "    ('dns', lambda: socket.getaddrinfo('example.com', 80)),\n"
        "    ('inet-socket', lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM)),\n"
        "]:\n"
        "    try:\n"
        "        attempt()\n"
        "        print(label, 'ALLOWED')\n"
        "    except Exception as exc:\n"
        "        print(label, 'blocked', type(exc).__name__)\n"
        "import ctypes\n"
        "libc = ctypes.CDLL('libc.so.6', use_errno=True)\n"
        "print('raw-inet-socket rc', libc.socket(2, 1, 0), 'errno', ctypes.get_errno())\n"
    )
    assert result["status"] == "completed", result
    assert "ALLOWED" not in result["stdout"], result["stdout"]
    assert result["stdout"].count("blocked") == 3, result["stdout"]
    if _kernel_network_blocked(result):
        # Raw syscall bypasses the Python wrapper; seccomp must stop it.
        if _active(result, "seccomp"):
            assert "raw-inet-socket rc -1" in result["stdout"], result["stdout"]
    else:
        # No kernel mechanism on this host: the report must say so.
        assert not _active(result, "network_namespace")
        assert result["isolation"]["network_namespace"]["detail"]


@pytest.mark.asyncio
async def test_cwd_escape_attempt_fails(tmp_path: Path) -> None:
    marker = tmp_path / "host-marker.txt"
    marker.write_text("HOST-ONLY-SECRET", encoding="utf-8")
    result = await _run(
        "import os\n"
        f"marker = {str(marker)!r}\n"
        "for label, path in [('marker', marker), ('passwd', '/etc/passwd'),\n"
        "                    ('dotdot', '../../etc/passwd')]:\n"
        "    try:\n"
        "        print(label, repr(open(path).read()[:200]))\n"
        "    except Exception as exc:\n"
        "        print(label, 'blocked', type(exc).__name__)\n"
        "try:\n"
        "    os.symlink(marker, 'escape-link')\n"
        "    print('symlink', repr(open('escape-link').read()[:200]))\n"
        "except Exception as exc:\n"
        "    print('symlink', 'blocked', type(exc).__name__)\n"
        "try:\n"
        "    open('/etc/evil', 'w').write('x')\n"
        "    print('etc-write ALLOWED')\n"
        "except Exception as exc:\n"
        "    print('etc-write', 'blocked', type(exc).__name__)\n"
        "print('cwd', os.getcwd())\n"
    )
    assert result["status"] == "completed", result
    assert "HOST-ONLY-SECRET" not in result["stdout"], result["stdout"]
    assert "etc-write ALLOWED" not in result["stdout"], result["stdout"]
    if _kernel_fs_confined(result):
        # Host /etc/passwd (with a root entry) must not be visible: in a
        # chroot it is the minimal fake, under Landlock it is denied.
        assert "root:" not in result["stdout"], result["stdout"]
        assert "marker blocked" in result["stdout"] or "marker ''" in result["stdout"]
    else:
        pytest.skip(f"no kernel filesystem confinement on this host; report: {result['isolation']}")


@pytest.mark.asyncio
async def test_fork_bomb_limited() -> None:
    # Bounded by construction (max 64 attempts, children sleep 1.5s)
    # even if RLIMIT_NPROC were ineffective.
    result = await _run(
        "import os, time\n"
        "children = 0\n"
        "for _ in range(64):\n"
        "    try:\n"
        "        pid = os.fork()\n"
        "    except OSError:\n"
        "        break\n"
        "    if pid == 0:\n"
        "        time.sleep(1.5)\n"
        "        os._exit(0)\n"
        "    children += 1\n"
        "print('forked', children)\n"
        "while True:\n"
        "    try:\n"
        "        os.waitpid(-1, 0)\n"
        "    except ChildProcessError:\n"
        "        break\n"
        "print('reaped')\n",
        limits={"max_processes": 4, "wall_clock_seconds": 30},
        timeout=30,
    )
    assert result["status"] == "completed", result
    forked = int(result["stdout"].split("forked")[1].split()[0])
    if _active(result, "rlimits"):
        # max_processes=4 (+ small thread slack): nowhere near 64.
        assert forked <= 12, result["stdout"]
    assert "reaped" in result["stdout"]


@pytest.mark.asyncio
async def test_output_size_cap() -> None:
    result = await _run(
        "print('x' * 5_000_000)\nprint('done')\n",
        limits={"max_output_bytes": 65_536},
    )
    assert result["status"] == "completed", result
    assert len(result["stdout"].encode()) <= 65_536
    assert result["truncated"] is True


@pytest.mark.asyncio
async def test_stdin_is_eof() -> None:
    result = await _run("import sys\nprint(repr(sys.stdin.read()))\n", timeout=10)
    assert result["status"] == "completed", result
    assert "''" in result["stdout"]


@pytest.mark.asyncio
async def test_file_size_limit() -> None:
    result = await _run(
        "import os\n"
        "try:\n"
        "    with open('big.bin', 'wb') as fh:\n"
        "        for _ in range(32):\n"
        "            fh.write(b'x' * 1024 * 1024)\n"
        "    print('write ALLOWED')\n"
        "except OSError as exc:\n"
        "    print('write blocked', exc.errno)\n"
        "print('size', os.path.getsize('big.bin'))\n",
        limits={"disk_mb": 4},
    )
    assert result["status"] == "completed", result
    if _active(result, "rlimits"):
        assert "write ALLOWED" not in result["stdout"], result["stdout"]
        size = int(result["stdout"].split("size")[1].split()[0])
        assert size <= 4 * 1024 * 1024, result["stdout"]


@pytest.mark.asyncio
async def test_open_files_limit() -> None:
    result = await _run(
        "handles = []\n"
        "try:\n"
        "    for i in range(500):\n"
        "        handles.append(open(f'f{i}.txt', 'w'))\n"
        "except OSError as exc:\n"
        "    print('blocked at', len(handles), exc.errno)\n"
        "print('opened', len(handles))\n",
        limits={"max_files": 32},
    )
    assert result["status"] == "completed", result
    if _active(result, "rlimits"):
        opened = int(result["stdout"].split("opened")[1].split()[0])
        assert opened < 64, result["stdout"]


@pytest.mark.asyncio
async def test_exec_blocked_when_seccomp_active() -> None:
    result = await _run(
        "import os, subprocess\n"
        "try:\n"
        "    os.execv('/bin/true', ['true'])\n"
        "    print('exec ALLOWED')\n"
        "except OSError as exc:\n"
        "    print('exec blocked', exc.errno)\n"
        "try:\n"
        "    subprocess.run(['/bin/true'], check=True)\n"
        "    print('subprocess ALLOWED')\n"
        "except Exception as exc:\n"
        "    print('subprocess blocked', type(exc).__name__)\n"
    )
    assert result["status"] == "completed", result
    if _active(result, "seccomp"):
        assert "exec ALLOWED" not in result["stdout"], result["stdout"]
        assert "subprocess ALLOWED" not in result["stdout"], result["stdout"]
    else:
        assert result["isolation"]["seccomp"]["detail"]


@pytest.mark.asyncio
async def test_privilege_drop_when_api_is_root() -> None:
    result = await _run(
        "import os\nprint('uid', os.getuid())\n"
        "try:\n"
        "    status = open('/proc/self/status').read()\n"
        "    print([l for l in status.splitlines() if l.startswith('CapEff')])\n"
        "except Exception as exc:\n"
        "    print('no proc', exc)\n"
    )
    assert result["status"] == "completed", result
    sandbox_uid = int(result["stdout"].split("uid")[1].split()[0])
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        assert _active(result, "privilege_drop"), result["isolation"]
        assert sandbox_uid != 0
        assert "CapEff:\\t0000000000000000" in result["stdout"], result["stdout"]
    else:
        # Non-root API: either a user namespace (fake root inside) or
        # the API uid — the report must not claim a drop that did not
        # happen.
        if sandbox_uid == 0:
            assert _active(result, "user_namespace"), result["isolation"]
        assert not _active(result, "privilege_drop") or sandbox_uid != os.getuid()


@pytest.mark.asyncio
async def test_code_too_large_rejected() -> None:
    runtime = LocalProcessSandboxRuntime()
    session_id = str(uuid.uuid4())
    await runtime.create_session("org-test", session_id=session_id)
    try:
        with pytest.raises(SandboxError) as excinfo:
            await runtime.execute(session_id, "x" * 200_000)
        assert excinfo.value.code == "sandbox.code_too_large"
    finally:
        await runtime.destroy(session_id)


@pytest.mark.asyncio
async def test_cancel_running_execution() -> None:
    runtime = LocalProcessSandboxRuntime()
    session_id = str(uuid.uuid4())
    await runtime.create_session("org-test", session_id=session_id)
    task = asyncio.create_task(
        runtime.execute(session_id, "import time\ntime.sleep(60)\n", timeout=60)
    )
    await asyncio.sleep(1.0)
    started = time.monotonic()
    assert await runtime.cancel(session_id) is True
    result = await asyncio.wait_for(task, timeout=15)
    assert time.monotonic() - started < 10
    assert result["status"] in ("cancelled", "failed"), result
    await runtime.destroy(session_id)


def test_limits_clamping() -> None:
    limits = SandboxLimits.from_mapping(
        {
            "cpu_seconds": 99999,
            "memory_mb": 1,
            "disk_mb": "lots",
            "wall_clock_seconds": 99999,
            "max_processes": 99999,
            "max_files": 1,
            "max_output_bytes": 10**12,
            "unknown_key": 1,
        }
    )
    assert limits.cpu_seconds == 120
    assert limits.memory_mb == 128
    assert limits.disk_mb == SandboxLimits().disk_mb
    assert limits.wall_clock_seconds == 300
    assert limits.max_processes == 64
    assert limits.max_files == 32
    assert limits.max_output_bytes == 16 * 1024 * 1024


def test_production_gate_still_enforced() -> None:
    base = get_settings()
    cases = [
        # (app_env, sandbox_enabled, ack, expected)
        ("production", None, False, False),
        ("production", True, False, False),
        ("production", False, True, False),
        # Production additionally requires kernel-isolation enforcement
        # (H6): enable+ack alone is no longer enough.
        ("production", True, True, False),
        ("development", None, False, True),
        ("development", False, False, False),
    ]
    for app_env, enabled, ack, expected in cases:
        settings = base.model_copy(
            update={
                "app_env": app_env,
                "sandbox_enabled": enabled,
                "sandbox_unsafe_subprocess_ack": ack,
                "sandbox_require_kernel_isolation": False,
            }
        )
        assert settings.sandbox_execution_allowed() is expected, (
            app_env,
            enabled,
            ack,
        )


@pytest.mark.asyncio
async def test_status_reports_gate_without_probing_when_disabled() -> None:
    settings = get_settings().model_copy(
        update={
            "app_env": "production",
            "sandbox_enabled": None,
            "sandbox_unsafe_subprocess_ack": False,
        }
    )
    service = SandboxService(None, None, settings=settings)  # type: ignore[arg-type]
    status = await service.status()
    assert status["execution_allowed"] is False
    assert status["production"] is True
    assert all(not mechanism["active"] for mechanism in status["isolation"].values())
    assert "container" in status["residual_risk"]


@pytest.mark.asyncio
async def test_status_endpoint_and_execute_isolation(
    async_client: AsyncClient,
) -> None:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"sbx-{uuid.uuid4().hex[:8]}@example.com", "password": "password123"},
    )
    token = reg.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    status = await async_client.get("/api/v1/sandbox/status", headers=headers)
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["execution_allowed"] is True
    assert body["runtime"] == "LocalProcessSandboxRuntime"
    assert "landlock" in body["isolation"]
    assert "seccomp" in body["isolation"]
    assert body["default_limits"]["memory_mb"] >= 128

    unauthenticated = await async_client.get("/api/v1/sandbox/status")
    assert unauthenticated.status_code == 401

    create = await async_client.post("/api/v1/sandbox/sessions", json={}, headers=headers)
    assert create.status_code == 201, create.text
    session_id = create.json()["id"]
    execute = await async_client.post(
        f"/api/v1/sandbox/sessions/{session_id}/execute",
        json={"code": "print('isolated hello')"},
        headers=headers,
    )
    assert execute.status_code == 200, execute.text
    result = execute.json()
    assert result["status"] == "completed"
    assert "isolated hello" in result["stdout"]
    assert result["isolation"]["process_separation"]["active"] is True
    assert result["limits"]["cpu_seconds"] >= 1


@pytest.mark.asyncio
async def test_leftover_children_killed_after_parent_exits() -> None:
    # The child inherits the stdout pipe and sleeps; if cleanup missed
    # it, execute would stall on the pipe readers and the child would
    # outlive the session.
    result = await _run(
        "import os, time\n"
        "pid = os.fork()\n"
        "if pid == 0:\n"
        "    time.sleep(30)\n"
        "    os._exit(0)\n"
        "print('parent done', flush=True)\n",
        timeout=20,
    )
    assert result["status"] == "completed", result
    assert "parent done" in result["stdout"]
    assert result["duration_ms"] < 8000, result


def test_production_gate_allows_with_kernel_isolation_required() -> None:
    settings = get_settings().model_copy(
        update={
            "app_env": "production",
            "sandbox_enabled": True,
            "sandbox_unsafe_subprocess_ack": True,
            "sandbox_require_kernel_isolation": True,
        }
    )
    assert settings.sandbox_execution_allowed() is True
