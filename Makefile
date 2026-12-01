PACKAGES = flake8 mypy pygame-ce
MAP ?= maps/medium/03_priority_puzzle.txt

install:
	@pip install $(PACKAGES)

run:
	@python3 src/fly_in.py $(MAP)

visual:
	@python3 src/fly_in.py $(MAP) --visual

debug:
	@python3 -m pdb src/fly_in.py $(MAP)

test:
	@python3 -m unittest discover -s tests -v

clean:
	@find . -name __pycache__ -type d -prune -not -path "./.venv/*" \
	-exec rm -rf {} +
	@rm -rf .mypy_cache

lint:
	@flake8 .
	@mypy . --warn-return-any \
	--warn-unused-ignores \
	--ignore-missing-imports \
	--disallow-untyped-defs \
	--check-untyped-defs

lint-strict:
	@flake8 .
	@mypy . --strict

.PHONY: install run visual debug test clean lint lint-strict
