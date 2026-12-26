FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --only-binary :all: --no-cache-dir --require-hashes -r requirements.txt
COPY app app
COPY mcp_server mcp_server
COPY data/scripts data/scripts
USER 10001:10001
CMD ["uvicorn","app.api.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
