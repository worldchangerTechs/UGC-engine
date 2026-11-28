import importlib.util, pathlib, sys
base = pathlib.Path(r'C:\UGC-Engine\ugc-engine\original-source\ugc_engine')
store_path = base / 'store.py'
studio_path = base / 'studio.py'
# Load store
spec_store = importlib.util.spec_from_file_location('store', store_path)
store = importlib.util.module_from_spec(spec_store)
spec_store.loader.exec_module(store)
# Load studio
spec_studio = importlib.util.spec_from_file_location('studio', studio_path)
studio = importlib.util.module_from_spec(spec_studio)
spec_studio.loader.exec_module(studio)
print('renders_today before', store.renders_today())
job = {'id':'test123','idea':'demo','provider':'veo','platforms':[],'auto_post':False,'status':'queued','log':[]}
studio.run_job(job)
print('job after', job)
print('renders_today after', store.renders_today())
