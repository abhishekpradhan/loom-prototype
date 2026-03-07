# Loom Release Checklist (v0.3.1)

This checklist is the canonical release path for Loom.

## Preconditions
- Python 3.13 is installed.
- Working tree is clean and version fields are updated.
- Tag format is `v<version>` (for example: `v0.3.1`).

## 1) Clean install and quality gates
```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e ".[dev]"
make check
make smoke
```

## 2) Build artifacts
```sh
make dist
```

Expected artifacts:
- `dist/loom_prototype-<version>-py3-none-any.whl`
- `dist/loom_prototype-<version>.tar.gz`

## 3) Wheel install verification
```sh
make release-smoke
```

This validates that a fresh virtual environment can install the wheel and execute:
- `loom check`
- `loom run`
- `loom compile`
- `loom validate`
- `loom patch`

## 4) Tag and push
```sh
git tag v0.3.1
git push origin v0.3.1
```

Pushing the tag triggers `.github/workflows/release.yml`, which:
- re-runs quality + smoke gates
- builds wheel/sdist
- publishes GitHub Release assets

## 5) Post-release validation
- Verify release page contains wheel + sdist assets.
- Validate a fresh install path from release artifacts.
- Confirm changelog entry is accurate for the released version.
