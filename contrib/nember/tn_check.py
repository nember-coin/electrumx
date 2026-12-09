#!/usr/bin/env python3
"""Testnet helper for the Nember ElectrumX send and reorg tests.

  tn_check.py --node-url URL check ADDR [ADDR ...]
      compare tip, recent headers and every address (balance, history,
      mempool, unspent outputs) between ElectrumX and the node; exit 1 on
      any difference
  tn_check.py --node-url URL broadcast HEX
      send a raw transaction through ElectrumX; print the txid
"""
import argparse
import os
import asyncio
import hashlib
import json
import sys
import urllib.parse
import urllib.request

from aiorpcx import connect_rs

from electrumx.lib.coins import NemberTestnet

FAILURES = []


def check(cond, what):
    print(('ok    ' if cond else 'FAIL  ') + what)
    if not cond:
        FAILURES.append(what)


class Node:
    def __init__(self, url):
        parts = urllib.parse.urlsplit(url)
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        self.url = f'{parts.scheme}://{parts.hostname}:{parts.port}/'
        mgr.add_password(None, self.url, parts.username, parts.password)
        self.opener = urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(mgr))

    def __call__(self, method, *params):
        body = json.dumps({'id': 1, 'method': method, 'params': list(params)}).encode()
        req = urllib.request.Request(self.url, body, {'Content-Type': 'application/json'})
        with self.opener.open(req, timeout=60) as r:
            reply = json.load(r)
        if reply.get('error'):
            raise RuntimeError(reply['error'])
        return reply['result']


def scripthash(address):
    script = NemberTestnet.pay_to_address_script(address)
    return hashlib.sha256(script).digest()[::-1].hex()


async def do_check(s, node, addresses):
    tip = await s.send_request('blockchain.headers.subscribe', [])
    height = node('getblockcount')
    check(tip['height'] == height, f"tip {tip['height']} == node {height}")
    best = node('getblockheader', node('getbestblockhash'), False)
    check(tip['hex'] == best, 'tip header == node header')
    for h in range(max(0, height - 10), height + 1):
        hdr = await s.send_request('blockchain.block.header', [h])
        check(hdr == node('getblockheader', node('getblockhash', h), False), f'header {h}')

    for addr in addresses:
        sh = scripthash(addr)
        bal = await s.send_request('blockchain.scripthash.get_balance', [sh])
        nbal = node('getaddressbalance', {'addresses': [addr]})['balance']
        npool = node('getaddressmempool', {'addresses': [addr]})
        nunconf = sum(e['satoshis'] for e in npool)
        check(bal['confirmed'] == nbal and bal['unconfirmed'] == nunconf,
              f'balance {addr} {bal} == node {nbal}/{nunconf}')

        hist = await s.send_request('blockchain.scripthash.get_history', [sh])
        conf = sorted(e['tx_hash'] for e in hist if e['height'] > 0)
        check(conf == sorted(set(node('getaddresstxids', {'addresses': [addr]}))),
              f'confirmed history {addr}: {len(conf)} txs')
        wrong = [e['tx_hash'] for e in hist if e['height'] > 0 and node(
            'getblockheader', node('getrawtransaction', e['tx_hash'], 1)['blockhash'])['height'] != e['height']]
        check(not wrong, f'confirmed history {addr}: every height matches the node {wrong[:3]}')
        mem = sorted(e['tx_hash'] for e in hist if e['height'] <= 0)
        check(mem == sorted({e['txid'] for e in npool}), f'mempool history {addr}: {len(mem)} txs')

        utxos = await s.send_request('blockchain.scripthash.listunspent', [sh])
        mine = sorted((u['tx_hash'], u['tx_pos'], u['value']) for u in utxos if u['height'] > 0)
        # ElectrumX leaves out outputs that a mempool transaction already spends.
        spent = {(e['prevtxid'], e['prevout']) for e in npool if 'prevtxid' in e}
        nutx = sorted((u['txid'], u['outputIndex'], u['satoshis'])
                      for u in node('getaddressutxos', {'addresses': [addr]})
                      if (u['txid'], u['outputIndex']) not in spent)
        check(mine == nutx, f'unspent {addr}: {len(mine)}')


async def run(args):
    node = Node(args.node_url)
    async with connect_rs(args.electrum, args.port) as s:
        await s.send_request('server.version', ['nember-tn-check', '1.4'])
        if args.cmd == 'broadcast':
            print(await s.send_request('blockchain.transaction.broadcast', [args.items[0]]))
            return 0
        # Wait until ElectrumX has caught up with the node (blocks and mempool).
        for _ in range(60):
            tip = await s.send_request('blockchain.headers.subscribe', [])
            if tip['height'] == node('getblockcount'):
                break
            await asyncio.sleep(1)
        await asyncio.sleep(3)
        await do_check(s, node, args.items)
    print(f'\n{len(FAILURES)} failures')
    return 1 if FAILURES else 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--electrum', default='localhost')
    p.add_argument('--port', type=int, default=50001)
    # The URL holds the RPC password, so it comes from the environment:
    # a command-line argument would be visible to every user in ps.
    p.add_argument('--node-url', default=os.environ.get('NEMBER_NODE_URL'),
                   help='default: $NEMBER_NODE_URL')
    p.add_argument('cmd', choices=['check', 'broadcast'])
    p.add_argument('items', nargs='+')
    args = p.parse_args()
    if not args.node_url:
        p.error('set NEMBER_NODE_URL')
    sys.exit(asyncio.run(run(args)))


if __name__ == '__main__':
    main()
