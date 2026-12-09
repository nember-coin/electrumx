'''Nember-specific server behaviour: protocol range, request handlers and the
node checks in NemberDaemon.'''

import pytest

from electrumx.lib.coins import Nember, NemberTestnet
from electrumx.server.daemon import DaemonError, NemberDaemon
from electrumx.server.session import ElectrumX, NemberElectrumX

URL = 'http://rpc_user:rpc_pass@127.0.0.1:6361/'


def handlers_for(cls, ptuple):
    # set_request_handlers only needs bound methods, so skip __init__.
    session = object.__new__(cls)
    session.set_request_handlers(ptuple)
    return session.request_handlers


def test_nember_uses_its_session_class():
    assert Nember.SESSIONCLS is NemberElectrumX
    assert NemberTestnet.SESSIONCLS is NemberElectrumX
    assert NemberElectrumX.PROTOCOL_MAX == (1, 6, 0)
    assert NemberElectrumX.protocol_min_max_strings() == ('1.4', '1.6.0')


def test_no_handlers_that_need_missing_node_rpcs():
    for ptuple in ((1, 4), (1, 4, 2), (1, 5), (1, 6)):
        handlers = handlers_for(NemberElectrumX, ptuple)
        assert 'blockchain.transaction.broadcast_package' not in handlers
        assert not any(name.startswith('blockchain.outpoint.') for name in handlers)
        # The methods wallets need are still there.
        for name in ('blockchain.scripthash.get_history', 'blockchain.scripthash.subscribe',
                     'blockchain.transaction.broadcast', 'blockchain.block.headers'):
            assert name in handlers
    # Upstream still offers the package broadcast at 1.6.
    assert 'blockchain.transaction.broadcast_package' in handlers_for(ElectrumX, (1, 6))


class FakeNode:
    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    async def __call__(self, method, params=()):
        self.calls.append((method, tuple(params)))
        answer = self.answers[method]
        if isinstance(answer, Exception):
            raise answer
        return answer


def nember_daemon(answers, height=100):
    daemon = NemberDaemon(Nember, URL)
    daemon._send_single = FakeNode(answers)

    async def fake_height():
        return height
    daemon.height = fake_height
    return daemon


# The node's exact answers (src/rpc/rawtransaction.cpp), code -5.
WITH_TXINDEX = DaemonError({'code': -5, 'message': 'No such mempool or blockchain transaction'})
WITHOUT_TXINDEX = DaemonError({'code': -5, 'message': 'No such mempool transaction. '
                               'Use -txindex to enable blockchain transaction queries'})


@pytest.mark.asyncio
async def test_txindex_check_passes_with_txindex():
    daemon = nember_daemon({'getrawtransaction': WITH_TXINDEX})
    await daemon.check_daemon_indexes()
    assert daemon._send_single.calls == [('getrawtransaction', ('00' * 32, 0))]


@pytest.mark.asyncio
async def test_txindex_check_fails_without_txindex():
    daemon = nember_daemon({'getrawtransaction': WITHOUT_TXINDEX})
    with pytest.raises(RuntimeError, match='txindex=1'):
        await daemon.check_daemon_indexes()


@pytest.mark.asyncio
async def test_txindex_check_works_on_empty_chain():
    # No dependence on any block or UTXO: the same answer at height 0.
    daemon = nember_daemon({'getrawtransaction': WITHOUT_TXINDEX}, height=0)
    with pytest.raises(RuntimeError, match='txindex=1'):
        await daemon.check_daemon_indexes()


@pytest.mark.asyncio
async def test_mempool_info_from_node_fields():
    daemon = NemberDaemon(Nember, URL)

    async def mempoolinfo():
        return {'mempoolminfee': 0.00001}

    async def networkinfo():
        return {'relayfee': 0.0001, 'incrementalfee': 0.00002}
    daemon.getmempoolinfo = mempoolinfo
    daemon.getnetworkinfo = networkinfo
    assert await daemon.mempool_info() == {
        'mempoolminfee': 0.0001, 'minrelaytxfee': 0.0001, 'incrementalrelayfee': 0.00002}


@pytest.mark.asyncio
async def test_mempool_info_missing_fields_is_a_daemon_error():
    daemon = NemberDaemon(Nember, URL)

    async def mempoolinfo():
        return {}

    async def networkinfo():
        return {'version': 4080500}
    daemon.getmempoolinfo = mempoolinfo
    daemon.getnetworkinfo = networkinfo
    with pytest.raises(DaemonError):
        await daemon.mempool_info()
