FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2
# Keep the package records and licenses with the shared libraries in the runtime.
RUN set -eu; mkdir -p /runtime/var/lib/dpkg/status.d; \
    for pkg in libbz2-1.0 libdb5.3t64 libffi8 libgdbm6t64 liblzma5 libncursesw6 \
               libreadline8t64 libseccomp2 libsqlite3-0 libtinfo6 libuuid1 libzstd1 zlib1g; do \
      dpkg-query -s "$pkg" > "/runtime/var/lib/dpkg/status.d/$pkg"; \
      dpkg-query -L "$pkg" | grep -E '(\.so[.0-9]*$|/copyright$)' | xargs cp -a --parents -t /runtime; \
    done
COPY requirements.txt .
RUN pip install --only-binary :all: --no-cache-dir --require-hashes -r requirements.txt && \
    python -m pip uninstall -y pip

FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
COPY --from=build /runtime/ /
COPY --from=build /usr/local/bin/ /usr/local/bin/
COPY --from=build /usr/local/lib/ /usr/local/lib/
COPY app app
COPY mcp_server mcp_server
COPY data/scripts data/scripts
USER 10001:10001
CMD ["uvicorn","app.api.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
