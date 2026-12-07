.PHONY: lint test skills-test coverage maintainability mutation mutation-full osemosys-model-file

lint:
	uv run pre-commit run --all-files --show-diff-on-failure

test:
	uv run pytest

skills-test:
	bash .claude/skills/run-tests.sh .claude/skills/*/ .claude/routines/

coverage:
	uv run pytest --cov=interop --cov-report=term-missing

maintainability:
	uv run python .github/scripts/maintainability_report.py

mutation:
	uv run python scripts/run_mutmut.py run

# Local-only: also mutation-test the @slow @fork_unsafe Polars tests, which CI
# excludes because each covering mutant pays a fresh-interpreter re-exec.
# mutmut runs the tests from inside its own `mutants/` sandbox, so the cache of the
# repository root is out of reach and the solve gate would leave its scenarios out.
# Naming the cached model file in full keeps the gate inside this run.
mutation-full:
	INTEROP_OSEMOSYS_MODEL_FILE="$(shell uv run python scripts/fetch_osemosys_model.py)" MUTATION_INCLUDE_FORK_UNSAFE=1 uv run python scripts/run_mutmut.py run

# The solve gate reads a written OSeMOSYS model with otoole and `glpsol`. This target caches
# the model file that `glpsol` needs. otoole arrives with `uv sync --all-groups`, and GLPK is
# a system package: `brew install glpk` or `apt-get install glpk-utils`. The gate leaves its
# scenarios out until all three are in place.
osemosys-model-file:
	uv run python scripts/fetch_osemosys_model.py
