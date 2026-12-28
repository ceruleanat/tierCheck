# Dockerfile
# Each file is named, so nothing new reaches the server by accident.
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt requirements-cloud.txt ./
RUN pip install --no-cache-dir -r requirements-cloud.txt
COPY tiercheck_app.py ./
COPY coach coach/
COPY sops sops/
COPY static static/
COPY templates templates/
COPY tickets/practice.json tickets/vague.json tickets/
COPY results/round-4.jsonl results/round-4-follow-up.jsonl results/round-6-reason.jsonl results/
RUN useradd --no-create-home demo
USER demo
ENV PORT=8000
CMD ["sh", "-c", "exec python -m uvicorn tiercheck_app:app --host 0.0.0.0 --port $PORT --no-access-log"]
