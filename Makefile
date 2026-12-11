.PHONY: install test sim run docker smoke

install:
	pip install -r requirements-dev.txt

test:
	python -m pytest -q

sim:
	python tools/simulate_call.py --scenario nominal

run:
	uvicorn app.main:app --reload --port 8000

docker:
	docker build -t skylog .
	docker run --rm -p 8000:8000 --env-file .env skylog

smoke:
	python -m pytest -q
	python tools/simulate_call.py --scenario nominal
	python tools/simulate_call.py --scenario critical
	python tools/simulate_call.py --scenario emergency
	python tools/simulate_call.py --scenario grounded
