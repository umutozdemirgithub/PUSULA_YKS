import pytest
from qa.runtime_inventory import validate


def test_exact_lock():
    assert validate({'abc-def': '1.0'}, [('ABC_Def', '1.0')], False, []) == {'abc-def': '1.0'}


@pytest.mark.parametrize('packages,importable,scripts', [
    ([('abc', '2')], False, []),
    ([], False, []),
    ([('abc', '1'), ('extra', '2')], False, []),
    ([('abc', '1'), ('ABC', '1')], False, []),
    ([('abc', '1'), ('pip', '26.3.1')], False, []),
    ([('abc', '1')], True, []),
    ([('abc', '1')], False, ['pip3']),
])
def test_reject_runtime_drift(packages, importable, scripts):
    with pytest.raises(ValueError):
        validate({'abc': '1'}, packages, importable, scripts)
