# Copyright (c) 2026 Nember developers. MIT license.
'''blockchain.block.headers (protocol 1.6) must cut the header list at the
right places when header sizes differ, as on Ravencoin and Nember, where the
genesis header is 80 bytes and later headers are 120 bytes.'''
import asyncio
from types import SimpleNamespace

import pytest

from electrumx.lib.coins import Bitcoin, Nember
from electrumx.server.session import ElectrumX


def fake_session(coin, tip):
    headers = b''.join(bytes([h % 256]) * coin.static_header_len(h) for h in range(tip + 1))

    async def read_headers(start, count):
        count = max(0, min(count, tip + 1 - start))
        a = coin.static_header_offset(start)
        return headers[a:coin.static_header_offset(start + count)], count

    db = SimpleNamespace(read_headers=read_headers, header_offset=coin.static_header_offset)
    return SimpleNamespace(db=db, MAX_CHUNK_SIZE=2016, bump_cost=lambda cost: None)


@pytest.mark.parametrize('coin', [Nember, Bitcoin])
@pytest.mark.parametrize('start,count', [(0, 1), (0, 5), (1, 3), (7, 4), (9, 1), (8, 10)])
def test_headers_array_split(coin, start, count):
    tip = 9
    session = fake_session(coin, tip)
    result = asyncio.run(ElectrumX.block_headers_array(session, start, count))
    want = min(count, tip + 1 - start)
    assert result['count'] == want
    assert len(result['headers']) == want
    for i, hex_header in enumerate(result['headers']):
        height = start + i
        raw = bytes.fromhex(hex_header)
        assert len(raw) == coin.static_header_len(height)
        assert raw == bytes([height % 256]) * len(raw)
