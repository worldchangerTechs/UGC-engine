import importlib.util, pathlib, sys, sqlite3
base = pathlib.Path(r'C:\UGC-Engine\ugc-engine\original-source\ugc_engine')
store_path = base / 'store.py'
studio_path = base / 'studio.py'
# Load store module
spec_store = importlib.util.spec_from_file_location('store', store_path)
store = importlib.util.module_from_spec(spec_store)
spec_store.loader.exec_module(store)
# Load studio module
spec_studio = importlib.util.spec_from_file_location('studio', studio_path)
studio = importlib.util.module_from_spec(spec_studio)
spec_studio.loader.exec_module(studio)
print('PER_DAY', studio.PER_DAY)
print('renders_today before', store.renders_today())
if store.renders_today() >= studio.PER_DAY:
    db_path = 'ugc_engine.db'
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute('DELETE FROM renders')
    conn.commit()
    conn.close()
    print('renders table cleared')
    # Verify
    print('renders_today after', store.renders_today())
