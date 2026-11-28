import sys, os
sys.path.append(r'C:\UGC-Engine\ugc-engine')
from original_source.ugc_engine import store, config
print('PER_DAY', config.PER_DAY)
print('renders_today', store.renders_today())
