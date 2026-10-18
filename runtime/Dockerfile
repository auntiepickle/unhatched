# The Playtime show (hatch-modes.py :8098 -> hatch-show.py -> conductor), moved off the workstation.
FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends procps && rm -rf /var/lib/apt/lists/*
COPY requirements.lock /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HATCH_STATE=/state HATCH_WWW=/www \
    CONDUCTOR_BEATMAPS=/beatmaps CONDUCTOR_MANIFEST=/www/themes/manifest.json
CMD ["python", "scripts/hatch-modes.py", "--port", "8098"]
