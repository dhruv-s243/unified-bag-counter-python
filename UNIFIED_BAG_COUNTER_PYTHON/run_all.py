#!/usr/bin/env python3
"""
UNIFIED BAG COUNTER - Master One-Click Orchestrator & Launcher (run_all.py)

Usage Examples:
  python run_all.py                  # Interactive menu (or press Enter to run all tests)
  python run_all.py --test           # Run all 19 automated tests verifying every file
  python run_all.py --all            # Launch WLM (8888/5050) and TLM (8000) simultaneously
  python run_all.py --tlm-jk         # Launch JK Lakshmi TLM in simulation mode
  python run_all.py --tlm-patratu    # Launch Patratu TLM in simulation mode
  python run_all.py --wlm            # Launch Bokaro WLM in simulation mode
"""

from __future__ import annotations

import os
import sys
import time
import signal
import argparse
import subprocess
from typing import List

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def run_tests() -> int:
    """Runs all unit and integration tests across all files and services."""
    print("\n" + "=" * 65)
    print("RUNNING ALL AUTOMATED TESTS (19 TEST SUITES ACROSS ALL FILES)")
    print("=" * 65)
    from tests.run_all_tests import run_all
    return run_all()


def run_single_pipeline(app: str, plant: str, jetson: str = "JETSON-1", live: bool = False):
    """Runs a single plant pipeline with simulation defaults."""
    cmd = [
        sys.executable,
        os.path.join(BASE_DIR, "main.py"),
        "--application", app,
        "--plant", plant
    ]
    if app.upper() == "WLM":
        cmd.extend(["--jetson", jetson])
        if not live:
            cmd.append("--simulate-relay")
    elif app.upper() == "TLM":
        if not live:
            cmd.extend(["--simulate-relay", "--simulate-led"])

    print("\n" + "=" * 65)
    print(f"LAUNCHING {app} PIPELINE: {plant}")
    print(f"Command: {' '.join(cmd)}")
    print("Press Ctrl+C to stop.")
    print("=" * 65 + "\n")
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        print(f"\n[INFO] {plant} pipeline stopped.")


def run_all_simultaneously(live: bool = False):
    """
    Launches both WLM Bokaro (Ports 8888 & 5050) and TLM JK Lakshmi (Port 8000)
    simultaneously as managed supervisor processes.
    """
    print("\n" + "=" * 65)
    print("LAUNCHING MULTI-APPLICATION SIMULATION (WLM + TLM + COMMON UI)")
    print("=" * 65)
    print("  1. WLM Bokaro Jetson-1 (Control API :8888, Central Backend :5050)")
    print("  2. TLM JK Lakshmi       (FastAPI REST/SSE/MJPEG :8000)")
    print("  3. Common Unified UI    (http://localhost:8500/)")
    print("=" * 65)

    wlm_cmd = [
        sys.executable,
        os.path.join(BASE_DIR, "main.py"),
        "--application", "WLM",
        "--plant", "BOKARO",
        "--jetson", "JETSON-1"
    ]
    if not live:
        wlm_cmd.append("--simulate-relay")

    tlm_cmd = [
        sys.executable,
        os.path.join(BASE_DIR, "main.py"),
        "--application", "TLM",
        "--plant", "JK_LAKSHMI"
    ]
    if not live:
        tlm_cmd.extend(["--simulate-relay", "--simulate-led"])

    ui_cmd = [sys.executable, "-m", "common.ui"]

    processes: List[subprocess.Popen] = []

    try:
        print("[LAUNCHER] Starting WLM Bokaro process...")
        p_wlm = subprocess.Popen(wlm_cmd)
        processes.append(p_wlm)

        time.sleep(2.0)  # brief pause to allow WLM servers to bind ports cleanly

        print("[LAUNCHER] Starting TLM JK Lakshmi process...")
        p_tlm = subprocess.Popen(tlm_cmd)
        processes.append(p_tlm)

        print("[LAUNCHER] Starting Common Unified UI ...")
        p_ui = subprocess.Popen(ui_cmd)
        processes.append(p_ui)

        print("\n[LAUNCHER] All services active! Open http://localhost:8500/ (or :5050 / :8000). Press Ctrl+C to terminate.\n")

        while True:
            for p in processes:
                code = p.poll()
                if code is not None:
                    print(f"[LAUNCHER] Process {p.pid} exited with code {code}.")
                    raise KeyboardInterrupt
            time.sleep(1.0)

    except KeyboardInterrupt:
        print("\n[LAUNCHER] Shutting down all running processes...")
        for p in processes:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        print("[LAUNCHER] All pipelines terminated cleanly.")


def run_ui_only(port: int = 8500):
    """Runs the standalone Common Unified UI server."""
    from common.ui import start_standalone_ui_server
    srv = start_standalone_ui_server(port=port)
    bound_port = srv.server_address[1]
    print("\n" + "=" * 65)
    print(f"COMMON UNIFIED UI RUNNING -> http://localhost:{bound_port}/")
    print("Press Ctrl+C to stop.")
    print("=" * 65 + "\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


def interactive_menu():
    """Displays an interactive menu for easy one-click selection."""
    print("\n" + "=" * 65)
    print("     UNIFIED INDUSTRIAL BAG COUNTER - ONE-CLICK LAUNCHER")
    print("=" * 65)
    print("  [1] Run All Tests & Verify All Files (21 Automated Tests) [DEFAULT]")
    print("  [2] Start TLM JK Lakshmi Cement (FastAPI & UI Port 8000)")
    print("  [3] Start TLM Patratu UltraTech (FastAPI & UI Port 8000)")
    print("  [4] Start WLM Bokaro Dalmia Cement (Control :8888, Backend & UI :5050)")
    print("  [5] Launch Multi-Plant System (WLM + TLM + Unified UI :8500)")
    print("  [6] Launch Standalone Common Unified UI Only (Port 8500)")
    print("  [q] Exit")
    print("=" * 65)

    try:
        choice = input("Enter choice [1-6 or q, default=1]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        choice = "1"

    if choice == "" or choice == "1":
        sys.exit(run_tests())
    elif choice == "2":
        run_single_pipeline("TLM", "JK_LAKSHMI")
    elif choice == "3":
        run_single_pipeline("TLM", "PATRATU")
    elif choice == "4":
        run_single_pipeline("WLM", "BOKARO", "JETSON-1")
    elif choice == "5":
        run_all_simultaneously()
    elif choice == "6":
        run_ui_only()
    elif choice == "q":
        print("Exiting.")
        sys.exit(0)
    else:
        print(f"Unknown choice '{choice}'. Running tests by default.")
        sys.exit(run_tests())


def main():
    parser = argparse.ArgumentParser(
        description="Unified Bag Counter - Master One-Click Orchestrator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run_all.py                # Interactive launcher / default tests
  python run_all.py --test         # Execute all automated tests
  python run_all.py --all          # Launch WLM + TLM + Common UI (:8080)
  python run_all.py --ui           # Launch Common UI standalone (:8080)
  python run_all.py --tlm-jk       # Run TLM JK Lakshmi
  python run_all.py --tlm-patratu  # Run TLM Patratu
  python run_all.py --wlm          # Run WLM Bokaro (Jetson-1)
        """
    )
    parser.add_argument("--test", "-t", action="store_true", help="Run all automated test suites across all files")
    parser.add_argument("--all", "-a", action="store_true", help="Launch WLM, TLM, and Common UI simultaneously")
    parser.add_argument("--ui", action="store_true", help="Launch standalone Common Unified UI server on port 8080")
    parser.add_argument("--tlm-jk", action="store_true", help="Launch TLM JK Lakshmi Cement")
    parser.add_argument("--tlm-patratu", action="store_true", help="Launch TLM Patratu UltraTech Cement")
    parser.add_argument("--wlm", action="store_true", help="Launch WLM Bokaro Dalmia Cement (Jetson-1)")
    parser.add_argument("--live", action="store_true", help="Use live hardware relays and LEDs instead of simulation")

    args = parser.parse_args()

    # Route based on command line flags
    if args.test:
        sys.exit(run_tests())
    elif args.all:
        run_all_simultaneously(live=args.live)
    elif args.ui:
        run_ui_only()
    elif args.tlm_jk:
        run_single_pipeline("TLM", "JK_LAKSHMI", live=args.live)
    elif args.tlm_patratu:
        run_single_pipeline("TLM", "PATRATU", live=args.live)
    elif args.wlm:
        run_single_pipeline("WLM", "BOKARO", "JETSON-1", live=args.live)
    else:
        interactive_menu()


if __name__ == "__main__":
    main()
