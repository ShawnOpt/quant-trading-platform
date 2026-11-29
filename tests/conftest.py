import pytest

from qtp.data import generate_synthetic


@pytest.fixture(scope="session")
def small_data():
    return generate_synthetic(n_stocks=40, n_days=260, seed=3)
