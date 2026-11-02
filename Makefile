.PHONY: report test
report:   ## simulate HRIS -> SQL -> survival / drivers / pay equity -> reports/
	docker compose run --rm --build analysis
test:
	docker compose build analysis && docker compose run --rm tests
