
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]

UNIVERSE_FILE = ROOT / "data" / "universe.json"
SCHEMA_FILE = ROOT / "data" / "company-research" / "schema.json"
PROFILE_DIR = ROOT / "data" / "company-research" / "profiles"

universe = json.loads(UNIVERSE_FILE.read_text(encoding="utf-8"))
schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))

Draft202012Validator.check_schema(schema)

validator = Draft202012Validator(
    schema,
    format_checker=FormatChecker()
)

profiles = {
    path.stem: path
    for path in PROFILE_DIR.glob("*.json")
}

missing = sorted(set(universe) - set(profiles))
errors = []

print("\nSMARTINVEST COMPANY PROFILE REPORT")
print("=" * 40)

print(f"Companies in universe: {len(universe)}")
print(f"Profiles found: {len(profiles)}")
print(f"Profiles missing: {len(missing)}")

for ticker, path in sorted(profiles.items()):
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))

        if profile.get("symbol") != ticker:
            errors.append(f"{ticker}: symbol does not match filename")

        for error in validator.iter_errors(profile):
            location = ".".join(str(x) for x in error.absolute_path)
            errors.append(f"{ticker} / {location}: {error.message}")

    except Exception as exc:
        errors.append(f"{ticker}: {exc}")

print("\nMISSING PROFILES:")
for ticker in missing:
    print(f"- {ticker}: {universe[ticker]['name']}")

print("\nVALIDATION ERRORS:")
if errors:
    for error in errors:
        print("-", error)
else:
    print("None")

print("\nPROFILE VALIDATION COMPLETE")

if errors:
    sys.exit(1)
