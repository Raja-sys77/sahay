import os
import re

fmea_path = 'docs/FMEA.md'
with open(fmea_path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

print('Checking FMEA implementing files and tests:')
all_ok = True
for line in lines:
    if line.startswith('| **FM-'):
        cols = [c.strip() for c in line.split('|')[1:-1]]
        item_id = cols[0]
        files_col = cols[6]
        tests_col = cols[7]
        status_col = cols[8]
        
        # Extract files inside backticks
        files = re.findall(r'`([^`]+)`', files_col)
        for fl in files:
            if os.path.exists(fl):
                print(f"[{item_id}] File OK: {fl}")
            else:
                print(f"[{item_id}] FILE NOT FOUND: {fl}")
                all_ok = False
        
        # Extract test IDs
        tests = re.findall(r'(TEST-[A-Z0-9_-]+|test_[a-z0-9_.]+)', tests_col)
        for t in tests:
            print(f"[{item_id}] Test ID referenced: {t}")

print(f"\nFMEA Citation Check completed. All referenced files exist: {all_ok}")
