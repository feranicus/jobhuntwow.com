# Candidate agent — Cassandra-style. Tiny by design: no browser, no terminal, no agent framework.
FROM python:3.12-slim
# exact pin (2026-12-20): a bare `httpx` was whatever pip found the day the layer was built
RUN pip install --no-cache-dir httpx==0.29.0
WORKDIR /app
COPY jhw_bot.py /app/jhw_bot.py
# his documents (files he sends in Telegram) - ONE home, shared with the form engine
COPY flows/docstore.py /app/flows/docstore.py
# his standing rules + languages ("never apply to French jobs") - ONE home, shared with the worker
COPY flows/standing.py /app/flows/standing.py
CMD ["python3","/app/jhw_bot.py"]
