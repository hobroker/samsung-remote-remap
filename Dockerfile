FROM python:3.13.7-alpine
LABEL maintainer="hobroker"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src/samsung_remote_remap.py src/samsung_remote_remap.py

EXPOSE 9090

USER nobody

ENTRYPOINT ["python", "src/samsung_remote_remap.py"]
