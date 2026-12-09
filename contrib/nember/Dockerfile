# ElectrumX for Nember (NEMB), with LevelDB and the emberpow light hash.
#
# Build from a folder that holds both source trees side by side:
#   electrumx/     this repository (branch with the Nember coin)
#   emberpow-py/   https://github.com/nember-coin/emberpow-py
#   docker build -f electrumx/contrib/nember/Dockerfile -t nember-electrumx .
#
# Run (example): the node needs txindex=1 and an RPC user for ElectrumX.
#   docker run -d --read-only --cap-drop ALL --security-opt no-new-privileges \
#     -v electrumx-db:/var/lib/electrumx -v /path/to/tls:/tls:ro \
#     -e DAEMON_URL=http://electrumx:PASSWORD@node:6361/ \
#     -e SERVICES=ssl://:50002,wss://:50004 -p 50002:50002 -p 50004:50004 nember-electrumx

FROM python:3.14-trixie@sha256:66092eb6ee511638a8923191cfb9e508740ab7c40c2b38e34e00d3b890ff2947 AS builder
RUN apt-get update \
    && apt-get -y --no-install-recommends install build-essential libleveldb-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /usr/src/app
COPY emberpow-py /usr/src/emberpow-py
COPY electrumx /usr/src/electrumx
# Every third-party package is pinned by version and sha256 in
# contrib/nember/*requirements.txt (made with pip-compile --generate-hashes),
# and nothing is downloaded while our own two packages are built.
RUN python -m venv venv \
    && venv/bin/pip install --no-cache-dir --require-hashes \
        -r /usr/src/electrumx/contrib/nember/build-requirements.txt \
    && venv/bin/pip install --no-cache-dir --require-hashes --no-build-isolation \
        -r /usr/src/electrumx/contrib/nember/requirements.txt \
    && venv/bin/pip install --no-cache-dir --no-deps --no-build-isolation --no-index \
        /usr/src/emberpow-py /usr/src/electrumx \
    && venv/bin/pip check \
    && venv/bin/python -c "import emberpow; assert emberpow.IMPLEMENTATION == 'c'"

# Base images are pinned by digest; the runtime stage also takes Debian
# security updates released after the base image was built.
FROM python:3.14-slim-trixie@sha256:38252129834048ebaf378a26f982717f92dc6328708291e8638eb3d9c5940e58
RUN apt-get update && apt-get -y upgrade \
    && apt-get -y --no-install-recommends install libleveldb1d \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home /var/lib/electrumx electrumx \
    && mkdir -p /var/lib/electrumx && chown electrumx /var/lib/electrumx
COPY --from=builder /usr/src/app /usr/src/app

ENV COIN=Nember
ENV NET=mainnet
ENV DB_ENGINE=leveldb
ENV DB_DIRECTORY=/var/lib/electrumx
ENV SERVICES=ssl://:50002,wss://:50004
ENV SSL_CERTFILE=/tls/fullchain.pem
ENV SSL_KEYFILE=/tls/privkey.pem
# No peer discovery: clients get the server list from the wallet itself.
ENV PEER_DISCOVERY=off
ENV PEER_ANNOUNCE=
# Privacy: no client IP addresses in the logs.
ENV ANON_LOGS=yes
# The server never shows a custom banner; wallets must not trust server text.
ENV DONATION_ADDRESS=
ENV LOG_LEVEL=info

# Healthy once the first client port in SERVICES answers (ElectrumX listens
# only after its initial sync).
HEALTHCHECK --interval=60s --timeout=10s --start-period=30m --retries=3 \
    CMD ["/usr/src/app/venv/bin/python", "-c", "import os, socket; s = [x for x in os.environ['SERVICES'].split(',') if x.split('://')[0] in ('ssl', 'tcp', 'wss', 'ws')]; socket.create_connection(('127.0.0.1', int(s[0].rsplit(':', 1)[1])), 5).close()"]

# Upgrading from an image that ran as uid 1000: before the first start run
#   chown -R 10001 <db volume> <tls files>
USER electrumx
VOLUME /var/lib/electrumx
EXPOSE 50002 50004
CMD ["/usr/src/app/venv/bin/electrumx_server"]
