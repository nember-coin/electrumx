# ElectrumX for Nember (NEMB)

This branch is [ElectrumX](https://github.com/spesmilo/electrumx) 2.0.1 with
support for Nember, a GPU-mineable proof-of-work coin based on Ravencoin
that mines with EmberPow (a KawPow variant). Website: https://nember.org

The project runs two public servers built from this branch:

| Server | SSL | WSS |
| --- | --- | --- |
| `electrum.nember.org` | 50002 | 50004 |
| `electrum2.nember.org` | 50002 | 50004 |

## What this branch changes

- `src/electrumx/lib/coins.py`: classes `Nember` and `NemberTestnet`
  (address prefixes, genesis, EmberPow from block 1, 120-byte headers after
  the 80-byte X16R genesis header, `REORG_LIMIT = 1000`).
- Block headers are hashed with the `emberpow` package
  ([nember-coin/emberpow-py](https://github.com/nember-coin/emberpow-py)).
  It computes the EmberPow final hash from the header hash, nonce and mix
  hash; it does not recompute the mix hash, which needs the 2.5 GB DAG.
- `NemberDaemon` checks at start that the node runs with `txindex=1`.
- Protocol 1.6 `mempool.get_info`. Protocol 1.7 is not offered: it needs RPC
  calls that the Nember node (Bitcoin 0.15 era code) does not have.
- A fix for `blockchain.block.headers` with mixed header sizes (the genesis
  header is 80 bytes, the rest 120): the response is split per header
  instead of by a fixed size. Test: `tests/server/test_headers_array.py`.
- `contrib/nember/`: Docker image, pinned dependencies and tests.

Everything else is upstream ElectrumX.

## Build the Docker image

Put this repository and emberpow-py side by side and build from the parent
folder:

```sh
git clone -b nember https://github.com/nember-coin/electrumx
git clone https://github.com/nember-coin/emberpow-py
docker build -f electrumx/contrib/nember/Dockerfile -t nember-electrumx .
```

The base images are pinned by digest, every Python package by version and
sha256 (`contrib/nember/*requirements.txt`), and Debian security updates are
applied while the image is built. The server runs as an unprivileged user.

## Run it

The node (here at `192.168.1.10`) needs, in `nember.conf`:

```ini
txindex=1
server=1
# RPC user for ElectrumX; the node's share/rpcuser/rpcuser.py makes this line
rpcauth=electrumx:SALT$HASH
# listen only on the private address, accept only the ElectrumX host
rpcbind=192.168.1.10
rpcallowip=192.168.1.20
```

Never expose the node's RPC port (6361) to the internet: without `rpcbind`
the node listens on every interface, so set it and also block 6361 in the
firewall.

Keep the RPC password off the command line and out of the shell history:
write it with an editor into a file `electrumx.env`, then `chmod 600 electrumx.env`.
The file holds one line:

```ini
DAEMON_URL=http://electrumx:PASSWORD@192.168.1.10:6361/
```

Then start the server:

```sh
docker run -d --name electrumx --read-only --cap-drop ALL \
  --security-opt no-new-privileges --memory 768m --cpus 1 \
  -v electrumx-db:/var/lib/electrumx -v /path/to/tls:/tls:ro \
  --env-file electrumx.env -e SERVICES=ssl://:50002,wss://:50004 \
  -p 50002:50002 -p 50004:50004 nember-electrumx
```

`/tls` holds `fullchain.pem` and `privkey.pem` (for example from Let's
Encrypt). ElectrumX reads them only at start, so restart it after a renewal.
A full sync from block 0 takes a few minutes.

## Tests

- Unit tests: `pytest tests` (upstream tests plus
  `tests/lib/test_nember.py`, `tests/server/test_nember_server.py` and
  `tests/server/test_headers_array.py`). Tests of some other coins need
  their own hash modules (blake256, groestlcoin_hash, pycryptodomex), which
  the Nember image does not install.
- `contrib/nember/e2e_test.py`: compares every answer of a running server
  with its own node (headers, balances, history, unspent outputs, mempool,
  fees, SSL and WSS). It needs a node with `addressindex=1`, because it uses
  the node's address index as the reference. The node URL comes from
  `NEMBER_NODE_URL`, never from the command line. Use `--ssl-only` for a
  server without the plain TCP port, for example
  `python e2e_test.py --electrum electrum.example.org --ssl-only`.
- `contrib/nember/tn_check.py`: testnet helper for send and reorg tests.

## Licence

MIT, like ElectrumX (see `LICENCE`). Nember additions:
Copyright (c) 2026 Nember developers.
