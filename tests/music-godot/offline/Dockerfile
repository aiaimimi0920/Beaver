# Only for the exported Win64 music contract. Do not copy the checkout or
# the exported game into this image. Tools are installed before isolation.
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
RUN apt-get update -o APT::Update::Error-Mode=any \
    && apt-get install -y --no-install-recommends wine64 strace
ENV WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml="
USER 10001:10001
WORKDIR /game
