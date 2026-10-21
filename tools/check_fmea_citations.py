import os
import re
import subprocess
import sys

fmea_path = 'docs/FMEA.md'
with open(fmea_path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Collect all valid test functions and test IDs via pytest --collect-only -q
res = subprocess.run([sys.executable, '-m', 'pytest', '--collect-only', '-q'], capture_output=True, text=True)
collected_output = res.stdout

# Map collected test nodes
collected_test_map = {}
for line in collected_output.splitlines():
    line = line.strip()
    if '::' in line:
        fn_name = line.split('::')[-1]
        norm_key = re.sub(r'[^a-z0-9]', '', fn_name.lower())
        collected_test_map[norm_key] = line

print(f"Collected {len(collected_test_map)} tests from pytest --collect-only -q\n")
print(f"{'Item ID':<8} | {'Type':<6} | {'Target':<45} | {'Result'}")
print("-" * 75)

all_passed = True

for line in lines:
    if line.startswith('| **FM-'):
        cols = [c.strip() for c in line.split('|')[1:-1]]
        item_id = cols[0].replace('*', '')
        files_col = cols[6]
        tests_col = cols[7]
        status_col = cols[8]
        
        # 1. Check files
        files = re.findall(r'`([^`]+)`', files_col)
        for fl in files:
            exists = os.path.exists(fl)
            res_str = "PASS" if exists else "FAIL (MISSING)"
            if not exists:
                all_passed = False
            print(f"{item_id:<8} | FILE   | {fl:<45} | {res_str}")
            
        # 2. Check test citations if not None
        if tests_col.lower() != 'none':
            test_citations = re.findall(r'(TEST-[A-Z0-9_-]+|test_[a-z0-9_]+)', tests_col)
            for tc in test_citations:
                norm_tc = re.sub(r'[^a-z0-9]', '', tc.lower())
                matched = any(norm_tc in k for k in collected_test_map.keys())
                res_str = "PASS" if matched else "FAIL (NOT COLLECTED)"
                if not matched:
                    all_passed = False
                print(f"{item_id:<8} | TEST   | {tc:<45} | {res_str}")

print("-" * 75)
print(f"Overall Citation Check Result: {'PASS' if all_passed else 'FAIL'}")
if not all_passed:
    sys.exit(1)
