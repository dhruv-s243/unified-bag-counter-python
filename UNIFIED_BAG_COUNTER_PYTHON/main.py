"""
UNIFIED BAG COUNTER - Master Application Entry Point
Supports:
  1. WLM Application  -> Bokaro Plant
  2. TLM Application  -> JK Lakshmi and Patratu Plants

Usage Examples:
  python3 main.py --application WLM --plant BOKARO [--jetson JETSON-1|JETSON-2]
  python3 main.py --application TLM --plant JK_LAKSHMI
  python3 main.py --application TLM --plant PATRATU
"""

from __future__ import annotations

import os
import sys
import time
import signal
import argparse
import logging

# Ensure root directory is on sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from common.logging_service import setup_logging

VALID_COMBINATIONS = {
    "WLM": ["BOKARO"],
    "TLM": ["JK_LAKSHMI", "PATRATU"]
}


def validate_selection(application: str, plant: str):
    app_upper = application.upper().strip()
    plant_upper = plant.upper().strip().replace(" ", "_").replace("-", "_")

    if app_upper not in VALID_COMBINATIONS:
        raise ValueError(
            f"Unsupported application '{application}'. Supported applications: {list(VALID_COMBINATIONS.keys())}"
        )

    allowed_plants = VALID_COMBINATIONS[app_upper]
    if plant_upper not in allowed_plants:
        raise ValueError(
            f"Invalid combination: Application '{app_upper}' does not support plant '{plant}'. "
            f"Allowed plants for {app_upper}: {allowed_plants}."
        )

    return app_upper, plant_upper


def main():
    parser = argparse.ArgumentParser(
        description="Unified Bag Counter - Master Application Entrypoint (WLM & TLM)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 main.py --application WLM --plant BOKARO --jetson JETSON-1
  python3 main.py --application TLM --plant JK_LAKSHMI
  python3 main.py --application TLM --plant PATRATU
        """
    )
    parser.add_argument(
        "--application", "-a",
        required=True,
        choices=["WLM", "TLM", "wlm", "tlm"],
        help="Target application pipeline: WLM (Bokaro) or TLM (JK Lakshmi / Patratu)"
    )
    parser.add_argument(
        "--plant", "-p",
        required=True,
        help="Target manufacturing plant: BOKARO, JK_LAKSHMI, or PATRATU"
    )
    parser.add_argument(
        "--jetson",
        choices=["JETSON-1", "JETSON-2", "jetson-1", "jetson-2"],
        default=None,
        help="Jetson node identifier for WLM Bokaro (JETSON-1 or JETSON-2)"
    )
    parser.add_argument(
        "--config", "-c",
        default=None,
        help="Custom configuration properties file path (overrides plant default)"
    )
    parser.add_argument(
        "--with-backend",
        action="store_true",
        default=None,
        help="Explicitly launch port 5050 central Python backend (WLM Bokaro)"
    )
    parser.add_argument(
        "--simulate-relay",
        action="store_true",
        help="Enable simulation mode for physical Ethernet/DCS relays"
    )
    parser.add_argument(
        "--simulate-led",
        action="store_true",
        help="Enable simulation mode for physical UDP LED displays (TLM)"
    )
    parser.add_argument(
        "--log-dir",
        default=None,
        help="Directory to save application log files"
    )

    args = parser.parse_args()

    # Validate combination
    try:
        app_name, plant_name = validate_selection(args.application, args.plant)
    except ValueError as err:
        print(f"\n[CONFIGURATION ERROR] {err}\n", file=sys.stderr)
        sys.exit(1)

    # Initialize Logging
    log_dir = args.log_dir or os.path.join(BASE_DIR, "logs", plant_name.lower())
    logger = setup_logging(
        app_name=f"bagcounter_{app_name.lower()}_{plant_name.lower()}",
        log_level=logging.INFO,
        log_dir=log_dir
    )

    logger.info("=" * 70)
    logger.info("UNIFIED BAG COUNTER SYSTEM STARTUP")
    logger.info("Selected Application: %s", app_name)
    logger.info("Selected Plant:       %s", plant_name)
    logger.info("Log Directory:        %s", log_dir)
    logger.info("=" * 70)

    pipeline = None

    if app_name == "WLM":
        from applications.WLM.pipeline import WLMPipeline
        jetson_id = (args.jetson or os.environ.get("JETSON_ID", "JETSON-1")).upper()
        cfg_path = args.config
        if not cfg_path:
            p_folder = os.path.join(BASE_DIR, "plants", "bokaro")
            cand = os.path.join(p_folder, f"{jetson_id.lower().replace('-', '')}.properties")
            cfg_path = cand if os.path.isfile(cand) else os.path.join(p_folder, "config.properties")

        pipeline = WLMPipeline(
            jetson_id=jetson_id,
            config_file=cfg_path,
            with_backend=args.with_backend,
            simulate_relay=args.simulate_relay
        )

    elif app_name == "TLM":
        from applications.TLM.pipeline import TLMPipeline
        cfg_path = args.config
        if not cfg_path:
            folder_name = "jk_lakshmi" if plant_name == "JK_LAKSHMI" else "patratu"
            cfg_path = os.path.join(BASE_DIR, "plants", folder_name, "config.properties")

        pipeline = TLMPipeline(
            plant_name=plant_name,
            config_path=cfg_path,
            simulate_relay=args.simulate_relay,
            simulate_led=args.simulate_led
        )

    # Register OS Signal Handlers
    def _shutdown_handler(sig, frame):
        logger.info("Termination signal (%s) received. Initiating graceful shutdown...", sig)
        if pipeline:
            pipeline.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown_handler)
    signal.signal(signal.SIGTERM, _shutdown_handler)

    try:
        pipeline.run()
    except KeyboardInterrupt:
        pipeline.shutdown()


if __name__ == "__main__":
    main()
