# scripts/proxmox_gui.py
"""
Interactive Web Application for configuring and running NjordDeploy component
integration tests on Proxmox VE (supporting Docker & Podman).
"""

import json
import logging
import os
import queue
import signal
import subprocess  # nosec B404
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, make_response, render_template, request


def get_project_root() -> Path:
    """Returns base project root, supporting PyInstaller frozen bundles."""
    if getattr(sys, "frozen", False):
        base_path_str: Optional[str] = getattr(sys, "_MEIPASS", None)
        if base_path_str:
            return Path(base_path_str)
    return Path(__file__).resolve().parent.parent


# Ensure we can import from project root and src directory
project_root = get_project_root()
sys.path.insert(0, str(project_root / "src"))
sys.path.insert(0, str(project_root))

from scripts.proxmox_helpers.gui_log_inspector import inspect_log_line  # noqa: E402
from scripts.proxmox_test_runner import get_template_status  # noqa: E402, F401
from utils.ai_failure_diagnoser import (  # noqa: E402, F401
    AIFailureDiagnoser,
    apply_suggested_template,
)
from utils.security_utils import redact_credentials  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("proxmox_gui")


class TestRunnerManager:
    """Manages the background test runner subprocess and log streaming."""

    __test__ = False

    def __init__(self):
        self.process: Optional[subprocess.Popen] = None
        self.log_queue: queue.Queue = queue.Queue()
        self.is_running: bool = False
        self.is_aborted: bool = False
        self.current_component: Optional[str] = None
        self.target_type: str = "components"
        self.current_engine: str = "DOCKER"
        self.current_mode: str = "LXC"
        self.current_ip: Optional[str] = None
        self.current_vmid: Optional[Union[str, int]] = None
        self.current_run_failures: int = 0
        self.current_run_passed: int = 0
        self.current_http_ok: Optional[bool] = None
        self.current_http_url: Optional[str] = None
        self.current_first_run_token: Optional[str] = None
        self.current_report_file: Optional[str] = None
        self.last_failed_key: Optional[str] = None
        self.seen_terminal_keys: set[str] = set()
        self.event_history: List[Dict[str, Any]] = []
        self.lock = threading.Lock()
        self.results_history: List[Dict[str, Any]] = []
        self.subscribers: List[queue.Queue] = []
        self.subscribers_lock = threading.Lock()

    def register_subscriber(self) -> queue.Queue:
        """Registers a new SSE client subscriber queue."""
        q: queue.Queue = queue.Queue(maxsize=1000)
        with self.subscribers_lock:
            if self.is_running and self.event_history:
                for hist_item in list(self.event_history):
                    try:
                        q.put_nowait(hist_item)
                    except queue.Full:
                        break
            self.subscribers.append(q)
        return q

    def unregister_subscriber(self, q: queue.Queue) -> None:
        """Unregisters an SSE client subscriber queue."""
        with self.subscribers_lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def emit_event(self, item: Dict[str, Any]) -> None:
        """Broadcasts event to all active subscriber queues and log_queue."""
        # noinspection PyBroadException
        try:
            self.log_queue.put_nowait(item)
        except Exception:  # nosec B110
            pass
        with self.subscribers_lock:
            self.event_history.append(item)
            if len(self.event_history) > 400:
                self.event_history = self.event_history[-400:]
            for q in list(self.subscribers):
                try:
                    q.put_nowait(item)
                except queue.Full:
                    pass

    def start_test(
        self,
        target_type: str = "components",
        components: Optional[List[str]] = None,
        packages: Optional[List[str]] = None,
        engine: str = "docker",
        mode: str = "lxc",
        node: str = "pve",
        template_id: str = "902",
        skip_passed: bool = False,
    ) -> bool:
        """Launches test runner subprocess (components or packages) in background."""
        with self.lock:
            if self.is_running:
                logger.warning("Test runner is already executing.")
                return False

            self.is_running = True
            self.is_aborted = False
            self.results_history = []
            self.current_run_failures = 0
            self.current_run_passed = 0
            self.current_ip = None
            self.current_vmid = None
            self.current_http_ok = None
            self.current_http_url = None
            self.current_first_run_token = None
            self.current_report_file = None
            self.last_failed_key = None
            self.seen_terminal_keys.clear()
            with self.subscribers_lock:
                self.event_history.clear()
            self.current_engine = (
                "DOCKER" if engine in ("both", "all") else engine.upper()
            )
            self.current_mode = "LXC" if mode in ("both", "all") else mode.upper()
            self.target_type = target_type
            # Clear log queue
            while not self.log_queue.empty():
                # noinspection PyBroadException
                try:
                    self.log_queue.get_nowait()
                except queue.Empty:
                    break

        python_bin = "python3" if getattr(sys, "frozen", False) else sys.executable

        if target_type == "templates":
            runner_script = project_root / "scripts" / "maintain_proxmox_templates.py"
            target_choice = "all"
            if components and components[0] in (
                "all",
                "docker-vm",
                "docker-lxc",
                "podman-vm",
                "podman-lxc",
            ):
                target_choice = components[0]
            elif mode in ("vm", "lxc") and engine in ("docker", "podman"):
                target_choice = f"{engine}-{mode}"

            cmd = [
                python_bin,
                "-u",  # Unbuffered output
                str(runner_script),
                "--target",
                target_choice,
                "--node",
                node,
            ]
        # Determine effective template ID: for matrix runs across modes or engines,
        # ensure dynamic resolution across 911/912/913/914 by passing 902.
        eff_template = template_id
        if mode in ("both", "all") or engine in ("both", "all"):
            if not eff_template or eff_template in ("902", "911", "912", "913", "914"):
                eff_template = "902"

        if target_type == "packages":
            runner_script = project_root / "scripts" / "proxmox_package_test_runner.py"
            cmd = [
                python_bin,
                "-u",  # Unbuffered output
                str(runner_script),
                "--mode",
                mode,
                "--engine",
                engine,
                "--node",
                node,
            ]
            if eff_template:
                cmd.extend(["--template-id", eff_template])
            if packages:
                cmd.extend(["--packages", ",".join(packages)])
            if skip_passed:
                cmd.append("--skip-passed")
        elif engine == "nixos":
            std_tpls = ("902", "911", "912", "913", "914")
            nix_tpl = (
                eff_template
                if eff_template and eff_template not in std_tpls
                else os.getenv("PROXMOX_NIXOS_TEMPLATE_ID", "915").strip() or "915"
            )
            runner_script = project_root / "scripts" / "proxmox_nixos_test_runner.py"
            cmd = [
                python_bin,
                "-u",
                str(runner_script),
                "--template-id",
                nix_tpl,
            ]
            if components:
                cmd.extend(["--components", ",".join(components)])
        else:
            runner_script = project_root / "scripts" / "proxmox_test_runner.py"
            cmd = [
                python_bin,
                "-u",  # Unbuffered output
                str(runner_script),
                "--mode",
                mode,
                "--engine",
                engine,
                "--node",
                node,
            ]
            if eff_template:
                cmd.extend(["--template-id", eff_template])
            if components:
                cmd.extend(["--components", ",".join(components)])
            if skip_passed:
                cmd.append("--skip-passed")

        safe_target = str(target_type).replace("\r", "").replace("\n", "")
        safe_cmd = " ".join(cmd).replace("\r", "").replace("\n", "")
        logger.info(f"Launching test process ({safe_target}): {safe_cmd}")

        def run_worker():
            # noinspection PyBroadException
            try:
                load_dotenv(project_root / ".env", override=True)
                env = os.environ.copy()
                # noinspection SpellCheckingInspection
                env["PYTHONUNBUFFERED"] = "1"
                env["CONTAINER_ENGINE"] = engine
                test_ip = os.getenv("PROXMOX_TEST_IP", "10.99.0.199")
                bridge = os.getenv("PROXMOX_BRIDGE")
                if not bridge:
                    bridge = "vmbr1" if "10.99." in test_ip else "vmbr0"
                elif "10.99." in test_ip and bridge == "vmbr0":
                    bridge = "vmbr1"

                default_gw = "10.99.0.1" if "10.99." in test_ip else "192.168.178.1"
                test_gw = os.getenv("PROXMOX_GATEWAY")
                if not test_gw or ("10.99." in test_ip and "10.99." not in test_gw):
                    test_gw = default_gw

                env["PROXMOX_BRIDGE"] = bridge
                env["PROXMOX_TEST_IP"] = test_ip
                env["PROXMOX_GATEWAY"] = test_gw
                if os.getenv("PROXMOX_VLAN_TAG"):
                    env["PROXMOX_VLAN_TAG"] = os.getenv("PROXMOX_VLAN_TAG")

                running_proc = subprocess.Popen(  # nosec B603
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    env=env,
                    cwd=str(project_root),
                    start_new_session=True,
                )
                self.process = running_proc

                self.emit_event(
                    {
                        "type": "status",
                        "status": "running",
                        "engine": engine,
                        "mode": mode,
                    }
                )

                if running_proc.stdout is not None:
                    for line in iter(running_proc.stdout.readline, ""):
                        if not line:
                            break
                        if "\r" in line:
                            parts = [p.strip() for p in line.split("\r") if p.strip()]
                            clean_line = next(reversed(parts), "")
                        else:
                            clean_line = line.rstrip("\r\n")

                        if clean_line:
                            safe_line = redact_credentials(clean_line)
                            self.emit_event({"type": "log", "content": safe_line})
                            self._inspect_log_line(safe_line, _engine=engine)

                running_proc.wait()
            except Exception as exc:
                logger.error(f"Error running test process: {exc}")
                self.emit_event({"type": "log", "content": f"ERROR: {exc}"})
            finally:
                exit_code = 0
                if self.process is not None:
                    exit_code = self.process.returncode or 0

                with self.lock:
                    self.is_running = False
                    self.is_aborted = False
                    self.process = None

                failed_count = self.current_run_failures
                if exit_code != 0 and failed_count == 0:
                    failed_count = 1
                passed_count = self.current_run_passed

                self.emit_event(
                    {
                        "type": "status",
                        "status": "completed",
                        "failed_count": failed_count,
                        "passed_count": passed_count,
                    }
                )

        worker_thread = threading.Thread(target=run_worker, daemon=True)
        worker_thread.start()
        return True

    def _inspect_log_line(self, line: str, _engine: str = ""):
        """Analyzes stdout lines to emit structured events to the UI."""
        inspect_log_line(self, line, _engine)

    def stop_test(self) -> bool:
        """Terminates active test runner subprocess and all child processes."""
        with self.lock:
            proc = self.process
            if not self.is_running or proc is None:
                return False
            self.is_aborted = True
            # noinspection PyBroadException
            try:
                pgid: Optional[int] = None
                if proc.pid is not None:
                    # noinspection PyBroadException
                    try:
                        found_pgid: int = os.getpgid(proc.pid)
                        if found_pgid > 1 and found_pgid != os.getpgrp():
                            pgid = found_pgid
                            # Send SIGINT first to trigger immediate test runner abort
                            os.killpg(found_pgid, signal.SIGINT)
                            time.sleep(0.15)
                            os.killpg(found_pgid, signal.SIGTERM)
                        else:
                            proc.terminate()
                    except Exception:
                        proc.terminate()

                def _force_kill(p: subprocess.Popen, kill_pgid: Optional[int]):
                    time.sleep(2.0)
                    if isinstance(kill_pgid, int) and kill_pgid > 1:
                        target_pgid: int = kill_pgid
                        # noinspection PyBroadException
                        try:
                            if target_pgid != os.getpgrp():
                                os.killpg(target_pgid, signal.SIGKILL)
                        except Exception:  # nosec B110
                            pass
                    # noinspection PyBroadException
                    try:
                        if p.poll() is None:
                            p.kill()
                    except Exception:  # nosec B110
                        pass

                    # noinspection PyBroadException
                    try:
                        from scripts.proxmox_package_test_runner import (
                            cleanup_stale_test_instances,
                            setup_proxmox_client,
                        )

                        pve_cli = setup_proxmox_client()
                        node_name = os.getenv("PROXMOX_NODE") or "pve"
                        cleanup_stale_test_instances(pve_cli, node_name)
                    except Exception:  # nosec B110
                        pass

                threading.Thread(
                    target=_force_kill, args=(proc, pgid), daemon=True
                ).start()

                self.emit_event(
                    {
                        "type": "log",
                        "content": (
                            "⚠️ Test session aborted by user. "
                            "Terminating all active test processes immediately..."
                        ),
                    }
                )
                return True
            except Exception as exc:
                logger.error(f"Failed to terminate process group: {exc}")
                return False


def _resolve_report_path(
    docs_dir: Path,
    report_type: str = "latest",
    target_file: str = "",
    comp_id: str = "",
) -> Optional[Path]:
    """Resolves target markdown report path based on query parameters."""
    from scripts.proxmox_helpers.gui_pdf import resolve_report_path

    return resolve_report_path(docs_dir, report_type, target_file, comp_id)


def _render_html_to_pdf_bytes(full_html: str) -> Optional[bytes]:
    """Renders HTML string to A4 PDF bytes via Playwright or headless Chromium."""
    from scripts.proxmox_helpers.gui_pdf import render_html_to_pdf_bytes

    return render_html_to_pdf_bytes(full_html)


def render_markdown_to_pdf(markdown_text: str, docs_dir: Path) -> Optional[bytes]:
    """Renders markdown text into an A4 PDF with embedded images."""
    from scripts.proxmox_helpers.gui_pdf import (
        render_markdown_to_pdf as _render_md_to_pdf,
    )

    return _render_md_to_pdf(
        markdown_text,
        docs_dir,
        project_root=project_root,
        html_to_pdf_fn=_render_html_to_pdf_bytes,
    )


def _build_nixos_fallback_report(
    target_file: str, comp_id: str
) -> Optional[Tuple[str, str]]:
    """Synthesizes Markdown report content from proxmox_nixos_results.json."""
    from scripts.proxmox_helpers.gui_pdf import build_nixos_fallback_report

    return build_nixos_fallback_report(project_root, target_file, comp_id)


def create_app() -> Flask:
    """Creates and configures the Flask application."""
    from scripts.proxmox_helpers.gui_routes_ai import register_ai_routes
    from scripts.proxmox_helpers.gui_routes_catalog import register_catalog_routes
    from scripts.proxmox_helpers.gui_routes_results import register_results_routes

    load_dotenv(project_root / ".env")

    templates_dir = project_root / "scripts" / "templates"
    if not templates_dir.exists():
        templates_dir = project_root / "templates"
    static_dir = project_root / "scripts" / "static"
    if not static_dir.exists():
        static_dir = project_root / "static"

    app = Flask(
        __name__,
        template_folder=str(templates_dir),
        static_folder=str(static_dir),
    )

    runner_mgr = TestRunnerManager()
    gui_mod = sys.modules[__name__]

    @app.route("/")
    def index() -> Response:
        resp = make_response(
            render_template("proxmox_gui.html", cache_bust=int(time.time()))
        )
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        return resp

    @app.route("/api/run", methods=["POST"])
    def run_tests() -> Union[Response, Tuple[Response, int]]:
        """Starts a test run with selected options (components or packages)."""
        raw_data = request.get_json()
        data = raw_data if isinstance(raw_data, dict) else {}
        target_type = str(data.get("target_type", "components")).lower()
        if target_type not in ["components", "packages", "stacks", "templates"]:
            target_type = "components"
        if target_type == "stacks":
            target_type = "packages"

        components = data.get("components", [])
        packages = data.get("packages", [])
        engine = data.get("engine", "docker").lower()
        mode = data.get("mode", "lxc").lower()
        node = data.get("node", "pve")
        template_id = data.get("template_id", "902")
        skip_passed = bool(data.get("skip_passed", False))

        if engine not in ["docker", "podman", "both", "all", "nixos"]:
            engine = "docker"
        if engine == "nixos":
            mode = "vm"
        if mode not in ["lxc", "vm", "both", "all"]:
            mode = "lxc"

        success = runner_mgr.start_test(
            target_type=target_type,
            components=components if isinstance(components, list) else [],
            packages=packages if isinstance(packages, list) else [],
            engine=engine,
            mode=mode,
            node=node,
            template_id=template_id,
            skip_passed=skip_passed,
        )
        if success:
            return jsonify({"success": True, "target_type": target_type})
        return (
            jsonify(
                {"success": False, "error": "A test run is already currently active."}
            ),
            409,
        )

    @app.route("/api/stop", methods=["POST"])
    def stop_tests() -> Response:
        """Stops active test run."""
        return jsonify({"success": runner_mgr.stop_test()})

    @app.route("/api/status", methods=["GET"])
    def get_status() -> Response:
        """Returns current runner status."""
        return jsonify(
            {
                "is_running": runner_mgr.is_running,
                "current_component": runner_mgr.current_component,
                "target_type": runner_mgr.target_type,
            }
        )

    @app.route("/api/stream", methods=["GET"])
    def stream_logs() -> Response:
        """Server-Sent Events endpoint with per-client subscriber queue."""
        client_queue = runner_mgr.register_subscriber()

        def event_stream():
            try:
                while True:
                    try:
                        item = client_queue.get(timeout=1.0)
                        yield f"data: {json.dumps(item)}\n\n"
                    except queue.Empty:
                        yield ": heartbeat\n\n"
            finally:
                runner_mgr.unregister_subscriber(client_queue)

        return Response(
            event_stream(),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    register_catalog_routes(app, gui_mod)
    register_results_routes(app, gui_mod, runner_mgr)
    register_ai_routes(app, gui_mod)
    return app


if __name__ == "__main__":
    app_instance = create_app()
    port = int(os.environ.get("PROXMOX_GUI_PORT", "5050"))
    host = str(os.environ.get("PROXMOX_GUI_HOST", "0.0.0.0"))  # nosec B104

    print(f"Starting NjordDeploy Proxmox Test GUI on http://localhost:{port}")
    app_instance.run(host=host, port=port, debug=False)
