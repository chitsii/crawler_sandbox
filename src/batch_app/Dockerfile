
FROM python:3.11-slim

WORKDIR /app

RUN pip install selenium requests

COPY main.py .
COPY random_crawler.py .

CMD ["python", "random_crawler.py"]
