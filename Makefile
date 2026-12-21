# Aliases for tasks.py, which is the same on every platform (docs/design.md §19).
PYTHON ?= python3

.PHONY: setup check clean

setup check clean:
	$(PYTHON) tasks.py $@
