cd "$HOME/binance-sentinel" || exit 1
bash daily.sh 2>&1 | tail -n 20
python3 hlw_log.py run 2>&1 | tail -n 3
python3 stocks_world.py gselog
python3 signal_live.py run
