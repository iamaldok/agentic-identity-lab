PY ?= python

.PHONY: up test demo down

up:
	$(PY) scripts/lab.py up

test:
	$(PY) scripts/lab.py test

demo:
	$(PY) scripts/lab.py demo

down:
	$(PY) scripts/lab.py down
