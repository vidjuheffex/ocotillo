.PHONY: test test-xml test-lsp test-debugger bench

test:
	uv run python -m ocotillo.test
	uv run python -m unittest discover -s tests -p 'test_*.py'
	$(MAKE) test-xml
	$(MAKE) test-lsp
	$(MAKE) test-debugger

# Run standalone XML programs in separate processes to isolate imports.
test-xml:
	@set -e; for test in tests/xml/*.scm; do \
		echo "XML: $$test"; \
		uv run ocotillo --library-path ocotillo "$$test"; \
	done

# Keep compiler-analysis fixtures isolated from the runtime test process.
test-lsp:
	uv run python -m unittest discover -s tests/lsp -p 'test_*.py'

# The adapter is optional in ordinary installations and absent from the browser.
test-debugger:
	uv run --locked --with debugpy==1.8.20 python -m unittest discover -s tests/debugger -p 'test_*.py'

# Calysto Scheme 2.1.9 depends on yasi, which doesn't build on Python 3.14.
BENCH_PYTHON ?= 3.12

bench:
	UV_PROJECT_ENVIRONMENT=benchmarks/.venv uv run --python $(BENCH_PYTHON) --with calysto-scheme==2.1.9 python benchmarks/run.py $(ARGS)

.PHONY: release-patch release-minor release-major
release-patch release-minor release-major:
	uv run --locked python tools/make_release.py --$(@:release-%=%) $(ARGS)
