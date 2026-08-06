FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# SQLite store lives here — mount a volume over it in compose so ingested
# patents survive a container restart (see todo.md: "cache each patent
# exactly once").
RUN mkdir -p /app/data

EXPOSE 8091
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8091"]
