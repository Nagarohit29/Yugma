FROM node:24-alpine3.25@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit
COPY . .
RUN npm run build

FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e AS runtime
RUN apk --root /runtime --initdb --no-cache --no-scripts \
    --keys-dir /etc/apk/keys --repositories-file /etc/apk/repositories \
    add alpine-baselayout-data alpine-release ca-certificates-bundle libstdc++

FROM scratch
COPY --from=runtime /runtime/ /
COPY --from=build /usr/local/bin/node /nodejs/bin/node
WORKDIR /web
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000 NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=65532:65532 /web/.next/standalone ./
COPY --from=build --chown=65532:65532 /web/.next/static ./.next/static
USER 65532:65532
ENTRYPOINT ["/nodejs/bin/node"]
CMD ["server.js"]
