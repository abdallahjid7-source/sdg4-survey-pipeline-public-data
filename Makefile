.PHONY: install submissions run app test lint clean

install:
	pip install -r requirements-dev.txt

submissions:
	python -m sdg4_pipeline submissions

run: submissions
	python -m sdg4_pipeline run

app:
	streamlit run app.py

test:
	pytest -q

lint:
	ruff check sdg4_pipeline tests app.py

clean:
	rm -rf output data/submissions .pytest_cache .ruff_cache
	find . -name __pycache__ -type d -exec rm -rf {} +
