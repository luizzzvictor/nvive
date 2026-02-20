.PHONY: install run deps

deps:
	sudo apt-get install -y tesseract-ocr tesseract-ocr-por poppler-utils ocrmypdf

install: deps
	pip install -r requirements.txt

run:
	streamlit run stf_ocr/app.py
