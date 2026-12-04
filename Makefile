.PHONY: test check

test:
	python3 -m pytest -v tests/

check:
	python3 -m pytest -q
	@# Word scan: the input attribute placeholder="..." / ::placeholder is allowed (not fake data); *.html and the
	@# built or third-party web bundles (webapp/dist, webapp/ui/node_modules) are skipped. webapp/ui/src is scanned.
	@dirs=$$(for d in board tools firmware training webapp; do [ -d "$$d" ] && printf "%s " "$$d"; done); \
	if [ -n "$$dirs" ]; then \
		if grep -rnE --exclude-dir=__pycache__ --exclude-dir=.pio --exclude-dir=dist --exclude-dir=node_modules --exclude='*.pyc' --exclude='*.html' '\b(fake|mock|simulate|simulated|synthetic|placeholder|dummy)\b|time\.sleep|from tests|import tests' $$dirs \
			| grep -vE ' placeholder=|::placeholder'; then \
			echo "FAIL: banned pattern found in $$dirs"; exit 1; \
		fi; \
	fi
	@if grep -rnE --exclude-dir=__pycache__ --exclude='*.pyc' 'urllib|requests|http\.client|httpx|aiohttp|socket\.' board/; then \
		echo "FAIL: disallowed network import/call in board/"; exit 1; \
	fi
	python3 -c 'import os; from common.config import load_policy_yaml, load_zones_yaml, load_enrolled_yaml, load_all_configs; load_policy_yaml("config/policy.yaml"); load_policy_yaml("config/policy.demo.yaml"); load_zones_yaml("config/zones.yaml"); load_enrolled_yaml("config/enrolled.yaml" if os.path.exists("config/enrolled.yaml") else "config/enrolled.example.yaml"); s3=["spill.yaml","vision.yaml","commands.yaml","prompts.yaml","audio.yaml","io.yaml"]; (load_all_configs("prod","config"), load_all_configs("demo","config")) if all(os.path.exists(os.path.join("config",f)) for f in s3) else None; print("CONFIG_VALIDATION_OK")'
