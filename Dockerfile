FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .

RUN pip install -r requirements.txt --no-cache-dir

COPY link_shortener/ .

EXPOSE 8000

# Django ASGI behind uvicorn. Three workers match the 4 vCPU / 8 GB box in
# docs/adr/0004-capacity-envelope.md; the Redirect view is async, so WSGI
# gunicorn cannot serve it correctly.
CMD ["uvicorn", "link_shortener.asgi:application", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "3", "--no-access-log"]
