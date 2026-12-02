FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py cli.py db.py ./
COPY templates ./templates
COPY static ./static
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "flask", "--app", "app:create_app()", "run", "--host=0.0.0.0"]
