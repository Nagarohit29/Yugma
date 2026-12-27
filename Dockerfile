FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
WORKDIR /srv
COPY requirements.txt .
RUN pip install --only-binary :all: --no-cache-dir --require-hashes --target=/packages -r requirements.txt

FROM cgr.dev/chainguard/wolfi-base@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc AS wolfi

FROM wolfi AS interpreter
# Use the distro interpreter and its matching OpenSSL ABI. Yugma only uses MySQL.
RUN apk add --no-cache python-3.13-base && \
    apk info -a python-3.13-base > /python-package.txt && \
    rm -rf /usr/lib/python3.13/sqlite3 /usr/lib/python3.13/lib-dynload/_sqlite3.*

FROM wolfi AS runtime
# Assemble a shell-free root with signed libraries and their installed database.
RUN apk --root /runtime --initdb --no-cache --no-scripts \
    --keys-dir /etc/apk/keys --repositories-file /etc/apk/repositories \
    add ca-certificates-bundle gdbm libbz2-1 libexpat1 libffi libseccomp libstdc++ libuuid \
        mpdecimal ncurses openssl-4.0-libssl readline wolfi-baselayout xz zlib

FROM scratch
COPY --from=runtime /runtime/ /
COPY --from=interpreter /usr/bin/python3.13 /usr/bin/python
COPY --from=interpreter /usr/lib/libpython3.13.so.1.0 /usr/lib/
COPY --from=interpreter /usr/lib/python3.13/ /usr/lib/python3.13/
COPY --from=interpreter /python-package.txt /usr/share/doc/python-package.txt
COPY --from=build /packages/ /usr/lib/python3.13/site-packages/
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
COPY app app
COPY mcp_server mcp_server
COPY data/scripts data/scripts
USER 10001:10001
RUN ["python","-c","import ctypes, ssl, fastapi, pandas, pymysql; ctypes.CDLL('libseccomp.so.2'); assert ssl.create_default_context().get_ca_certs()"]
CMD ["python","-m","uvicorn","app.api.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
