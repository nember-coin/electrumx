#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Licensed under the MIT License, like the rest of ElectrumX.
'''End-to-end test of a Nember ElectrumX server against its own node.

Every answer of the server is compared with the node's RPC answer for the
same question. Run it where both are reachable, for example inside the
ElectrumX container:

  python e2e_test.py --electrum HOST (NEMBER_NODE_URL=http://user:pass@node:6361/ in the environment)

It exits with status 1 on the first difference.
'''

import argparse
import os
import asyncio
import hashlib
import json
import ssl
import sys
import urllib.request

from aiorpcx import connect_rs, connect_ws, RPCError

from electrumx.lib.coins import Nember
from electrumx.lib.hash import Base58

FAILURES = []


def check(cond, what):
    print(('ok    ' if cond else 'FAIL  ') + what)
    if not cond:
        FAILURES.append(what)


class Node:
    def __init__(self, url):
        self.url = url

    def __call__(self, method, *params):
        body = json.dumps({'id': 1, 'method': method, 'params': list(params)}).encode()
        req = urllib.request.Request(self.url, body, {'Content-Type': 'application/json'})
        pw_mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        parts = urllib.parse.urlsplit(self.url)
        pw_mgr.add_password(None, f'{parts.scheme}://{parts.hostname}:{parts.port}/',
                            parts.username, parts.password)
        opener = urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(pw_mgr))
        url = f'{parts.scheme}://{parts.hostname}:{parts.port}/'
        req = urllib.request.Request(url, body, {'Content-Type': 'application/json'})
        with opener.open(req, timeout=60) as r:
            reply = json.load(r)
        if reply.get('error'):
            raise RuntimeError(reply['error'])
        return reply['result']


def scripthash(address):
    script = Nember.pay_to_address_script(address)
    return hashlib.sha256(script).digest()[::-1].hex()


async def run(args):
    node = Node(args.node_url)
    ctx = ssl.create_default_context()
    if not args.verify_cert:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # local test: self-signed certificate

    def main_conn():
        # A public server has no plain TCP port: then every check uses SSL.
        if args.ssl_only:
            return connect_rs(args.electrum, args.ssl_port, ssl=ctx)
        return connect_rs(args.electrum, args.tcp_port)

    async with main_conn() as s:
        ver = await s.send_request('server.version', ['nember-e2e', '1.4'])
        check(ver[1] == '1.4', f'server.version {ver}')

        # Wait until the server has every block of the node.
        for _ in range(600):
            tip = await s.send_request('blockchain.headers.subscribe', [])
            if tip['height'] == node('getblockcount') and tip['height'] > 0:
                break
            await asyncio.sleep(2)
        height = node('getblockcount')
        check(tip['height'] == height, f'tip height {tip["height"]} == node {height}')
        check(tip['hex'] == node('getblockheader', node('getblockhash', height), False),
              'tip header == node header')

        for h in sorted({0, 1, 2, 7499, 7500, 7501, height - 1, height}):
            if h > height:
                continue
            got = await s.send_request('blockchain.block.header', [h])
            want = node('getblockheader', node('getblockhash', h), False)
            check(got == want, f'header {h}')

        chunk = await s.send_request('blockchain.block.headers', [0, 10])
        want = ''.join(node('getblockheader', node('getblockhash', h), False) for h in range(10))
        check(chunk['count'] == 10 and chunk['hex'] == want, 'headers 0..9 (80 + 9 x 120 bytes)')

        # Balances and histories of addresses with coins, from the node's address index.
        block1 = node('getblock', node('getblockhash', 1), 2)
        addresses = {block1['tx'][0]['vout'][0]['scriptPubKey']['addresses'][0]}
        for h in range(height, max(height - 300, 1), -1):
            blk = node('getblock', node('getblockhash', h), 2)
            if len(blk['tx']) > 1:
                for tx in blk['tx'][1:]:
                    for vout in tx['vout']:
                        addresses.update(vout['scriptPubKey'].get('addresses', []))
                break
        for addr in sorted(addresses)[:6]:
            sh = scripthash(addr)
            # The main network is live: transactions may wait in the mempool. Confirmed
            # data is compared with the address index, mempool data with getaddressmempool.
            # ElectrumX polls the mempool every few seconds, so on a busy network the
            # unconfirmed part may briefly lag the node: retry before calling it a failure.
            for attempt in range(6):
                bal = await s.send_request('blockchain.scripthash.get_balance', [sh])
                want = node('getaddressbalance', {'addresses': [addr]})
                pool = node('getaddressmempool', {'addresses': [addr]})
                ok = (bal['confirmed'] == want['balance']
                      and bal['unconfirmed'] == sum(e['satoshis'] for e in pool))
                if ok:
                    break
                await asyncio.sleep(3)
            check(ok, f'balance {addr} {bal} == node {want["balance"]}')
            hist = await s.send_request('blockchain.scripthash.get_history', [sh])
            check({h['tx_hash'] for h in hist if h['height'] > 0}
                  == set(node('getaddresstxids', {'addresses': [addr]}))
                  and {h['tx_hash'] for h in hist if h['height'] <= 0} == {e['txid'] for e in pool},
                  f'history {addr}: {len(hist)} txs')
            spent = {(e['prevtxid'], e['prevout']) for e in pool if 'prevtxid' in e}
            utxos = await s.send_request('blockchain.scripthash.listunspent', [sh])
            want_utxos = sorted((u['txid'], u['outputIndex'], u['satoshis'])
                                for u in node('getaddressutxos', {'addresses': [addr]})
                                if (u['txid'], u['outputIndex']) not in spent)
            check(sorted((u['tx_hash'], u['tx_pos'], u['value']) for u in utxos if u['height'] > 0)
                  == want_utxos, f'utxos {addr}')

        # A transaction and its merkle proof.
        blk = node('getblock', node('getblockhash', height), 1)
        txid = blk['tx'][-1]
        raw = await s.send_request('blockchain.transaction.get', [txid])
        check(raw == node('getrawtransaction', txid), f'transaction {txid[:16]}')
        proof = await s.send_request('blockchain.transaction.get_merkle', [txid, height])
        h = bytes.fromhex(txid)[::-1]
        pos = proof['pos']
        for branch in proof['merkle']:
            b = bytes.fromhex(branch)[::-1]
            pair = b + h if pos & 1 else h + b
            h = hashlib.sha256(hashlib.sha256(pair).digest()).digest()
            pos >>= 1
        check(h[::-1].hex() == blk['merkleroot'], 'merkle proof gives the block merkle root')

        relay = await s.send_request('blockchain.relayfee', [])
        check(relay > 0, f'relayfee {relay}')
        fee = await s.send_request('blockchain.estimatefee', [6])
        check(isinstance(fee, (int, float)), f'estimatefee {fee}')

        banner = await s.send_request('server.banner', [])
        check('<' not in banner, f'banner has no markup: {banner[:60]!r}')
        donation = await s.send_request('server.donation_address', [])
        check(donation == '', 'no donation address')
        peers = await s.send_request('server.peers.subscribe', [])
        check(peers == [], 'no peers announced')

        try:
            await s.send_request('blockchain.scripthash.get_balance', ['zz'])
            check(False, 'bad scripthash is refused')
        except RPCError:
            check(True, 'bad scripthash is refused')

        # Sending: an invalid transaction must be refused with an error, not crash.
        try:
            await s.send_request('blockchain.transaction.broadcast', ['00'])
            check(False, 'invalid broadcast refused')
        except RPCError:
            check(True, 'invalid broadcast refused')

    # Protocol 1.6, which the Nember wallet uses: relayfee is replaced by mempool.get_info.
    async with main_conn() as s:
        ver = await s.send_request('server.version', ['nember-e2e', ['1.6', '1.6']])
        check(ver[1] == '1.6', f'protocol 1.6 negotiated {ver}')
        info = await s.send_request('mempool.get_info', [])
        relay = node('getnetworkinfo')['relayfee']
        check(info['minrelaytxfee'] == relay and info['mempoolminfee'] >= relay,
              f'mempool.get_info {info}')
        # 1.6 returns headers as a list: each entry must be exactly one header.
        for start, count in ((0, 3), (1, 3), (7499, 3)):
            r = await s.send_request('blockchain.block.headers', [start, count])
            want = [node('getblockheader', node('getblockhash', h), False) for h in range(start, start + count)]
            check(r['headers'] == want, f'1.6 headers list from {start}')

    async with connect_rs(args.electrum, args.ssl_port, ssl=ctx) as s:
        await s.send_request('server.version', ['nember-e2e', '1.4'])
        t = await s.send_request('blockchain.headers.subscribe', [])
        # A new block may arrive during the test, so accept any height up to the node's tip.
        check(height <= t['height'] <= node('getblockcount'), 'SSL port answers')

    async with connect_ws(f'wss://{args.electrum}:{args.wss_port}', ssl=ctx) as s:
        await s.send_request('server.version', ['nember-e2e', '1.4'])
        t = await s.send_request('blockchain.headers.subscribe', [])
        # A new block may arrive during the test, so accept any height up to the node's tip.
        check(height <= t['height'] <= node('getblockcount'), 'WSS port answers')

    print(f'\n{len(FAILURES)} failures')
    return 1 if FAILURES else 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--electrum', default='localhost')
    p.add_argument('--tcp-port', type=int, default=50001)
    p.add_argument('--ssl-port', type=int, default=50002)
    p.add_argument('--wss-port', type=int, default=50004)
    p.add_argument('--ssl-only', action='store_true',
                   help='no plain TCP port: run every check over SSL')
    p.add_argument('--verify-cert', action='store_true',
                   help='check the certificate and host name (public servers)')
    # The URL holds the RPC password, so it comes from the environment:
    # a command-line argument would be visible to every user in ps.
    p.add_argument('--node-url', default=os.environ.get('NEMBER_NODE_URL'),
                   help='default: $NEMBER_NODE_URL')
    args = p.parse_args()
    if not args.node_url:
        p.error('set NEMBER_NODE_URL')
    sys.exit(asyncio.run(run(args)))


if __name__ == '__main__':
    main()
