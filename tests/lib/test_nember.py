# Copyright (c) 2026 Nember developers
# Licensed under the MIT License, like the rest of ElectrumX.
'''Nember coin class tests. Unlike tests/test_blocks.py these do not skip
when the PoW module is missing: a Nember server cannot work without it.'''

import json
import os

import pytest

from electrumx.lib.coins import Coin, CoinError, Nember, NemberTestnet
from electrumx.lib.hash import Base58, hash_to_hex_str

HERE = os.path.dirname(os.path.realpath(__file__))
with open(os.path.join(HERE, 'nember_mainnet_headers.json')) as f:
    HEADERS = json.load(f)['headers']


def test_emberpow_installed():
    import emberpow
    assert emberpow.IMPLEMENTATION == 'c'


def test_lookup():
    assert Coin.lookup_coin_class('Nember', 'mainnet') is Nember
    assert Coin.lookup_coin_class('Nember', 'testnet') is NemberTestnet


def test_header_offsets():
    # Genesis is 80 bytes (X16R), every later header 120 bytes (EmberPow).
    assert [Nember.static_header_offset(h) for h in range(5)] == [0, 80, 200, 320, 440]
    assert Nember.static_header_len(0) == 80
    assert Nember.static_header_len(1) == 120
    assert Nember.static_header_len(9999) == 120


@pytest.mark.parametrize('row', HEADERS, ids=lambda r: str(r['height']))
def test_real_header_hashes(row):
    header = bytes.fromhex(row['header'])
    assert len(header) == Nember.static_header_len(row['height'])
    assert hash_to_hex_str(Nember.header_hash_rev(header)) == row['hash']


def test_genesis_block_check():
    genesis = bytes.fromhex(Nember.GENESIS_HEADER)
    assert Nember.genesis_block(genesis + b'\x01rest-of-block') == genesis + b'\0'


def test_tampered_headers_do_not_match():
    row = next(r for r in HEADERS if r['height'] == 1)
    header = bytearray.fromhex(row['header'])
    for pos in (0, 40, 70, 76, 80, 100):  # version, merkle, time, height, nonce, mix
        bad = bytearray(header)
        bad[pos] ^= 1
        if pos == 70:
            # The top byte of nTime: flipping it moves the time far ahead, so
            # the header still takes the EmberPow path and must not match.
            assert Nember.header_hash_rev(bytes(bad))  # no CoinError
        assert hash_to_hex_str(Nember.header_hash_rev(bytes(bad))) != row['hash']
    # A time before activation with 120 bytes is not genesis: refused.
    early = bytearray(header)
    early[68:72] = (Nember.KAWPOW_ACTIVATION_TIME - 1).to_bytes(4, 'little')
    with pytest.raises(CoinError):
        Nember.header_hash_rev(bytes(early))


def test_reorg_limit_exceeds_node_limit():
    # Node: maxreorg 60 (chainparams); ElectrumX must keep undo data beyond it.
    assert Nember.REORG_LIMIT >= 10 * 60


def test_bad_headers_raise():
    header = bytes.fromhex(next(r for r in HEADERS if r['height'] == 1)['header'])
    with pytest.raises(CoinError):
        Nember.header_hash_rev(header[:80])  # EmberPow time but too short
    genesis = bytearray.fromhex(Nember.GENESIS_HEADER)
    genesis[-1] ^= 1
    with pytest.raises(CoinError):
        Nember.header_hash_rev(bytes(genesis))  # 80-byte header that is not genesis


def test_testnet_genesis():
    genesis = bytes.fromhex(NemberTestnet.GENESIS_HEADER)
    assert hash_to_hex_str(NemberTestnet.header_hash_rev(genesis)) == (
        '00000074ff21c81acbf69c542b1c7168c983973c9c540d1d65582ce431345772')
    # The mainnet genesis is not accepted on the test network.
    with pytest.raises(CoinError):
        NemberTestnet.header_hash_rev(bytes.fromhex(Nember.GENESIS_HEADER))


def test_addresses():
    hash160 = bytes.fromhex('4473039529b8eb7a51aee4bb79cce4b73c19fadd')  # block 1 payout
    address = Base58.encode_check(Nember.P2PKH_VERBYTE + hash160)
    assert address[0] == 'N'
    assert Nember.pay_to_address_script(address) == (
        bytes.fromhex('76a914') + hash160 + bytes.fromhex('88ac'))
    p2sh = Base58.encode_check(Nember.P2SH_VERBYTES[0] + hash160)
    assert p2sh[0] == 'e'
    assert Nember.pay_to_address_script(p2sh) == bytes.fromhex('a914') + hash160 + b'\x87'
    test_address = Base58.encode_check(NemberTestnet.P2PKH_VERBYTE + hash160)
    assert test_address[0] == 'T'
    with pytest.raises(CoinError):
        Nember.pay_to_address_script(test_address)  # a testnet address is not valid on mainnet


def test_mempool_info_from_nember_node():
    # Protocol 1.6 mempool.get_info. Nember's getmempoolinfo lacks minrelaytxfee and
    # incrementalrelayfee; they come from getnetworkinfo (replies as given by 4.8.5).
    import asyncio
    from electrumx.server.daemon import NemberDaemon

    assert Nember.DAEMON is NemberDaemon and NemberTestnet.DAEMON is NemberDaemon
    d = NemberDaemon.__new__(NemberDaemon)

    async def getmempoolinfo():
        return {'size': 0, 'bytes': 0, 'usage': 64, 'maxmempool': 300000000, 'mempoolminfee': 0.0}

    async def getnetworkinfo():
        return {'relayfee': 0.01, 'incrementalfee': 0.00001}

    d.getmempoolinfo, d.getnetworkinfo = getmempoolinfo, getnetworkinfo
    assert asyncio.run(d.mempool_info()) == {
        'mempoolminfee': 0.01, 'minrelaytxfee': 0.01, 'incrementalrelayfee': 0.00001}

    async def full_mempool():
        return {'mempoolminfee': 0.05}

    d.getmempoolinfo = full_mempool
    assert asyncio.run(d.mempool_info())['mempoolminfee'] == 0.05
