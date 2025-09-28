import os
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import time
from datetime import datetime, timedelta
from logger import logger
from tabulate import tabulate
try:
    import playsound
except ImportError:
    playsound = None
    logger.warning("playsound library not found. Alert sounds will be disabled. Please install it using: pip install playsound")


class OITrackerStrategy:
    def __init__(self, broker, config):
        self.broker = broker
        self.config = config

        # Load instruments
        self.broker.download_instruments()
        self.instruments_df = self.broker.instruments_df

        self.nifty_symbol = self.config['index_symbol']
        self.symbol_initials = self.config['symbol_initials']
        # Filter instruments for the specific expiry
        self.instruments = self.instruments_df[self.instruments_df['tradingsymbol'].str.startswith(self.symbol_initials)]
        if self.instruments.shape[0] == 0:
            logger.error(f"No instruments found for {self.symbol_initials}")
            logger.error(f"Instrument {self.symbol_initials} not found. Please check the symbol initials in the config file.")
            # sys.exit(1) # This would stop the program, maybe just log error is better.
            return

        self.strike_range = self.config['strike_range']
        self.time_intervals = self.config['time_intervals']
        self.color_thresholds = self.config['color_thresholds']
        self.alert_threshold = self.config['alert_threshold']
        self.exchange = self.config['exchange']

        self.oi_data = {}
        self.nifty_data = {}

        self.call_table = None
        self.put_table = None
        self.nifty_table = None

    def _get_atm_strike(self):
        nifty_ltp = self.broker.get_quote(self.nifty_symbol)[self.nifty_symbol]['last_price']
        # Round to nearest 50
        atm_strike = round(nifty_ltp / 50) * 50
        return atm_strike

    def _get_strikes(self, atm_strike):
        # Using nifty_lot_size from config to determine strike difference, assuming it's 50 for NIFTY
        strike_diff = self.config.get('nifty_lot_size', 50)
        strikes = [atm_strike + i * strike_diff for i in range(-self.strike_range, self.strike_range + 1)]
        return strikes

    def _get_instrument(self, strike, option_type):
        """
        Finds the instrument for a given strike and option type.
        """
        instrument = self.instruments[
            (self.instruments['strike'] == strike) &
            (self.instruments['instrument_type'] == option_type)
        ]
        if not instrument.empty:
            return instrument.iloc[0].to_dict()
        return None

    def _fetch_oi(self, instrument):
        """
        Fetches the open interest for a given instrument.
        """
        if instrument:
            symbol_code = f"{self.exchange}:{instrument['tradingsymbol']}"
            try:
                # The quote is a dictionary where key is the symbol code
                quote = self.broker.get_quote(symbol_code)
                if quote and quote[symbol_code]:
                    return quote[symbol_code]['oi']
            except Exception as e:
                logger.error(f"Error fetching OI for {symbol_code}: {e}")
        return 0

    def _update_oi_data(self):
        atm_strike = self._get_atm_strike()
        strikes = self._get_strikes(atm_strike)
        current_time = datetime.now()

        for strike in strikes:
            for option_type in ['CE', 'PE']:
                instrument = self._get_instrument(strike, option_type)
                if instrument:
                    current_oi = self._fetch_oi(instrument)
                    if (strike, option_type) not in self.oi_data:
                        self.oi_data[(strike, option_type)] = []
                    self.oi_data[(strike, option_type)].append((current_time, current_oi))

    def _update_nifty_data(self):
        nifty_ltp = self.broker.get_quote(self.nifty_symbol)[self.nifty_symbol]['last_price']
        current_time = datetime.now()
        if 'nifty' not in self.nifty_data:
            self.nifty_data['nifty'] = []
        self.nifty_data['nifty'].append((current_time, nifty_ltp))

    def _calculate_change(self, data, interval_minutes):
        now = datetime.now()
        past_time = now - timedelta(minutes=interval_minutes)

        # Ensure data is not empty
        if not data:
            return "N/A"

        current_value = data[-1][1]
        past_value = None

        # Find the value at or just before the past_time
        for t, v in reversed(data):
            if t <= past_time:
                past_value = v
                break

        if past_value is not None and past_value != 0:
            abs_change = current_value - past_value
            percent_change = (abs_change / past_value) * 100
            return f"{percent_change:.2f}% ({abs_change})"
        return "N/A"

    def _get_colored_cell(self, change_str, interval):
        if change_str == "N/A":
            return change_str

        try:
            percent_change_str = change_str.split('%')[0]
            percent_change = float(percent_change_str)
        except (ValueError, IndexError):
            return change_str

        threshold = self.color_thresholds.get(str(interval))

        if threshold and abs(percent_change) > threshold:
            # ANSI escape code for red text
            return f"\033[91m{change_str}\033[0m"
        return change_str

    def _generate_tables(self):
        atm_strike = self._get_atm_strike()
        strikes = self._get_strikes(atm_strike)

        headers = ["Strike", "Current OI"] + [f"{t} min" for t in self.time_intervals]

        # Call Table
        call_rows = []
        red_cell_count_call = 0
        for strike in strikes:
            current_oi = self.oi_data.get((strike, 'CE'), [])[-1][1] if self.oi_data.get((strike, 'CE')) else 'N/A'
            row = [strike, current_oi]
            for interval in self.time_intervals:
                if (strike, 'CE') in self.oi_data:
                    change_str = self._calculate_change(self.oi_data[(strike, 'CE')], interval)
                    colored_change = self._get_colored_cell(change_str, interval)
                    if "\033[91m" in colored_change:
                        red_cell_count_call += 1
                    row.append(colored_change)
                else:
                    row.append("N/A")
            call_rows.append(row)
        self.call_table = tabulate(call_rows, headers=headers, tablefmt="grid")

        # Put Table
        put_rows = []
        red_cell_count_put = 0
        for strike in strikes:
            current_oi = self.oi_data.get((strike, 'PE'), [])[-1][1] if self.oi_data.get((strike, 'PE')) else 'N/A'
            row = [strike, current_oi]
            for interval in self.time_intervals:
                if (strike, 'PE') in self.oi_data:
                    change_str = self._calculate_change(self.oi_data[(strike, 'PE')], interval)
                    colored_change = self._get_colored_cell(change_str, interval)
                    if "\033[91m" in colored_change:
                        red_cell_count_put += 1
                    row.append(colored_change)
                else:
                    row.append("N/A")
            put_rows.append(row)
        self.put_table = tabulate(put_rows, headers=headers, tablefmt="grid")

        # Nifty Table
        nifty_headers = ["Metric", "Current"] + [f"{t} min" for t in self.time_intervals]
        nifty_row = ["Nifty"]
        if 'nifty' in self.nifty_data:
            nifty_row.append(self.nifty_data['nifty'][-1][1])
            for interval in self.time_intervals:
                change_str = self._calculate_change(self.nifty_data['nifty'], interval)
                nifty_row.append(change_str)
        else:
            nifty_row.extend(["N/A"] * (len(self.time_intervals) + 1))
        self.nifty_table = tabulate([nifty_row], headers=nifty_headers, tablefmt="grid")

        # Check for alerts
        total_cells = len(strikes) * len(self.time_intervals)
        if total_cells > 0:
            if (red_cell_count_call / total_cells) > self.alert_threshold or \
               (red_cell_count_put / total_cells) > self.alert_threshold:
                self._play_alert()

    def _play_alert(self):
        if not playsound:
            return
        try:
            # Create a dummy sound file if it doesn't exist for testing
            alert_file = 'alert.wav'
            if not os.path.exists(alert_file):
                logger.warning(f"{alert_file} not found. A dummy file will not produce sound.")
                # This part is tricky in a remote env.
                # I'll just assume the file exists.

            # You need to have an alert sound file (e.g., alert.wav)
            playsound.playsound(alert_file)
        except Exception as e:
            logger.warning(f"Could not play alert sound: {e}")

    def run(self):
        """
        Main loop for the strategy.
        """
        logger.info("Starting OI Tracker Strategy...")
        while True:
            try:
                self._update_oi_data()
                self._update_nifty_data()
                self._generate_tables()

                # Clear console and print tables
                os.system('cls' if os.name == 'nt' else 'clear')

                print("--- Call Options ---")
                print(self.call_table)
                print("\n--- Put Options ---")
                print(self.put_table)
                print("\n--- Nifty ---")
                print(self.nifty_table)

                time.sleep(60) # Update every minute
            except KeyboardInterrupt:
                logger.info("Strategy stopped by user.")
                break
            except Exception as e:
                logger.error(f"An error occurred in the strategy loop: {e}")
                time.sleep(60)


if __name__ == '__main__':
    import yaml
    from brokers.zerodha import ZerodhaBroker

    config_file = os.path.join(os.path.dirname(__file__), "configs/oi_tracker.yml")
    with open(config_file, 'r') as f:
        config = yaml.safe_load(f)['default']

    # IMPORTANT: The user needs to provide the correct expiry for the symbol_initials
    # For example: 'NIFTY24OCT' for October 2024 expiry
    # The default 'NIFTY' will not work.
    if config['symbol_initials'] == 'NIFTY':
        logger.error("Please update 'symbol_initials' in 'strategy/configs/oi_tracker.yml' to a specific expiry (e.g., NIFTY24OCT)")
    else:
        try:
            # Initialize broker (you might need to handle authentication by providing a request token)
            # Using without_totp=True will prompt for a request token in the console
            broker = ZerodhaBroker(without_totp=True)

            strategy = OITrackerStrategy(broker, config)
            strategy.run()
        except Exception as e:
            logger.error(f"Failed to start strategy: {e}")