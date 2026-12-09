PYTHON ?= python

.PHONY: install ingest-prices ingest-weather data profile test

install:          ## Installer les dépendances Python
	$(PYTHON) -m pip install -r requirements.txt

ingest-prices:    ## Prix Banque mondiale -> Parquet Bronze
	$(PYTHON) -m orchestration.ingestion.food_prices

ingest-weather:   ## Météo NASA POWER des 216 marchés -> Parquet Bronze (relançable)
	$(PYTHON) -m orchestration.ingestion.nasa_power

profile:          ## Rapport de qualité docs/qualite_donnees.md
	$(PYTHON) -m orchestration.ingestion.profile_data

data: ingest-prices ingest-weather profile   ## Toute la couche Bronze

test:             ## Tests unitaires
	$(PYTHON) -m pytest -q tests
