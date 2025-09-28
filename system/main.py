import argparse
import os
import sys
import yaml
import logging

# Add the root directory to the Python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brokers.zerodha import ZerodhaBroker
from strategy.survivor import SurvivorStrategy
from strategy.oi_tracker import OITrackerStrategy
from logger import logger

def main():
    """
    Main function to select and run a trading strategy.
    """
    parser = argparse.ArgumentParser(
        description="Algo Trading System",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="""
Examples:
  python system/main.py --strategy survivor
  python system/main.py --strategy oi_tracker
"""
    )
    parser.add_argument(
        '--strategy',
        type=str,
        required=True,
        choices=['survivor', 'oi_tracker'],
        help="The strategy to run."
    )
    args = parser.parse_args()

    strategy_name = args.strategy
    logger.info(f"Selected strategy: {strategy_name}")

    # Load the configuration for the selected strategy
    config_file = os.path.join(os.path.dirname(__file__), f"../strategy/configs/{strategy_name}.yml")
    if not os.path.exists(config_file):
        logger.error(f"Configuration file not found for strategy '{strategy_name}': {config_file}")
        sys.exit(1)

    with open(config_file, 'r') as f:
        config = yaml.safe_load(f)['default']

    # --- Broker Initialization ---
    try:
        # Using without_totp=True will prompt for a request token in the console
        broker = ZerodhaBroker(without_totp=True)
    except Exception as e:
        logger.error(f"Failed to initialize broker: {e}")
        sys.exit(1)

    # --- Strategy Initialization and Execution ---
    if strategy_name == 'survivor':
        # The Survivor strategy has its own argument parsing and execution flow within its file.
        # For now, we will keep it that way to avoid breaking existing functionality.
        # A future refactoring could unify the execution flow.
        logger.info("To run the 'survivor' strategy, please execute its file directly with its specific arguments.")
        logger.info("Example: python strategy/survivor.py --symbol-initials <YOUR_SYMBOL>")
        # Or, we could try to call it, but it requires more complex argument handling.
        # For this task, we will focus on running the new oi_tracker.

    elif strategy_name == 'oi_tracker':
        if config.get('symbol_initials', 'NIFTY') == 'NIFTY':
            logger.error("Please update 'symbol_initials' in 'strategy/configs/oi_tracker.yml' to a specific expiry (e.g., NIFTY24OCT)")
            sys.exit(1)

        try:
            strategy = OITrackerStrategy(broker, config)
            strategy.run()
        except Exception as e:
            logger.error(f"Failed to start OI Tracker strategy: {e}")
            sys.exit(1)

if __name__ == "__main__":
    logger.setLevel(logging.INFO)
    main()