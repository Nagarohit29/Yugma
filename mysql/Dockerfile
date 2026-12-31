FROM mysql:8.4@sha256:40cbe63f35f4ebcf8261d4bf3eceabce8a7d0043fef38b36315206a0c91a60ea
# The server and mysql client do not need the interactive Shell or its Python environment.
RUN rpm -e mysql-shell && \
    microdnf -y --setopt=install_weak_deps=0 update shadow-utils sqlite-libs openssl openssl-libs gnutls && \
    microdnf clean all
