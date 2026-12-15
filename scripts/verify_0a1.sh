#!/usr/bin/env bash
# Gate 0A-1: заморозка контракта. Не требует целевой ВМ и 1С.
# Пишет build/0a1-report.json с версиями, exit codes и sha256 артефактов.
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p build
REPORT=build/0a1-report.json
: > build/steps.tsv

step() { # name, command...
  local name="$1"; shift
  echo "=== $name"
  "$@" > "build/${name}.log" 2>&1
  local rc=$?
  printf '%s\t%s\n' "$name" "$rc" >> build/steps.tsv
  return $rc
}

FAIL=0
for spec in contracts/chkpz-ingest-v1.yaml contracts/chkpz-project-tasks-v1.yaml; do
  base=$(basename "$spec" .yaml)
  step "lint-${base}"      npx --yes @redocly/cli@1.25.15 lint "$spec" || FAIL=1
  step "bundle-${base}"    npx --yes @redocly/cli@1.25.15 bundle "$spec" --dereferenced -o "build/${base}.bundled.json" || FAIL=1
  step "codegen-${base}"   npx --yes openapi-typescript@7.4.2 "$spec" -o "build/${base}.d.ts" || FAIL=1
done
step "tsc"                npx --yes --package typescript@5.6.3 tsc --noEmit --strict build/*.d.ts || FAIL=1
step "states"             python3 app/domain/states.py || FAIL=1
step "fixtures-check"     python3 scripts/make_fixtures.py --check || FAIL=1
step "fixtures-generate"  python3 scripts/make_fixtures.py || FAIL=1
step "fixtures-validate"  python3 scripts/validate_fixtures.py || FAIL=1

python3 - <<'PY'
import hashlib, json, pathlib, datetime
root = pathlib.Path(".")
arts = {}
for p in sorted(list(root.glob("contracts/*.yaml")) + list(root.glob("app/domain/*.py"))
                + list(root.glob("scripts/*.py")) + list(root.glob("scripts/verify_0a1.sh")) + [root/"build/chkpz-contract-fixtures.json"]):
    if p.exists():
        arts[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
steps = [dict(zip(("name","exit_code"), l.split("\t"))) for l in
         (root/"build/steps.tsv").read_text().splitlines() if l]
report = {"gate": "0A-1", "tools": {"redocly": "1.25.15", "openapi-typescript": "7.4.2", "typescript": "5.6.3", "python": __import__("sys").version.split()[0]}, "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
          "steps": steps, "artifacts_sha256": arts,
          "passed": all(s["exit_code"].strip() == "0" for s in steps)}
(root/"build/0a1-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")
print("passed:", report["passed"])
PY
exit $FAIL