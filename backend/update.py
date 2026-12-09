"""Pulls anything new from start.gg and rebuilds everything. This is the one to run on a schedule.

    python backend/update.py
"""
from datetime import datetime

import scrape
import stats
import tables

print(f'Update started {datetime.now():%Y-%m-%d %H:%M}')
scrape.main([])
data = tables.load()
tables.save(data)
stats.main(data)
print(f'Update finished {datetime.now():%Y-%m-%d %H:%M}')
