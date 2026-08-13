.PHONY: test run week build deploy clean

test:          ## run the honest tests
	python3 -m pytest -q

run:           ## one busy day, offline (SCENARIO=real|quiet|planted)
	python3 run_local.py $(or $(SCENARIO),real)

week:          ## backfill a week -> .diary-week/diary-book.html
	python3 run_local.py week

build:         ## sam build
	sam build

deploy: build  ## sam deploy (guided the first time)
	sam deploy --guided

clean:
	rm -rf .diary .diary-week .aws-sam .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
