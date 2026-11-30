FROM python:3.13.7-alpine
LABEL maintainer="hobroker"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src/netflix_to_plex.py src/netflix_to_plex.py

USER nobody

ENTRYPOINT ["python", "src/netflix_to_plex.py"]
