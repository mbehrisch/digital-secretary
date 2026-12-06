from secretary_worker.main import HEARTBEAT, Worker


def test_tick_writes_heartbeat():
    Worker().tick()
    assert float(HEARTBEAT.read_text()) > 0
