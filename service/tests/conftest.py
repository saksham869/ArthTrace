"""TestClient sends its requests to the host "testserver". The guard (arth_service/guard.py) refuses any host but
this computer's own, so these tests let that one name through as well; test_guard.py checks the guard itself with
the hosts and origins a browser sends."""
import pytest

from arth_service import guard


@pytest.fixture(autouse=True, scope="session")
def test_clients_host():
    kept = guard.HOSTS
    guard.HOSTS = kept | {"testserver"}
    yield
    guard.HOSTS = kept
