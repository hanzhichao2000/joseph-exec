import math
import struct

import pytest

from joseph_exec.vectors import canonicalize, digest


def test_rfc_example():
    value = {
        "numbers": [333333333.33333329, 1e30, 4.50, 2e-3, 1e-27],
        "string": '€$\x0f\nA\'B"\\\\"/',
        "literals": [None, True, False],
    }
    assert (
        canonicalize(value)
        == b'{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],"string":"\xe2\x82\xac$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}'
    )


@pytest.mark.parametrize(
    "bits,expected",
    [
        ("8000000000000000", b"0"),
        ("0000000000000001", b"5e-324"),
        ("7fefffffffffffff", b"1.7976931348623157e+308"),
        ("4430000000000000", b"295147905179352830000"),
        ("43143ff3c1cb0959", b"1424953923781206.2"),
    ],
)
def test_rfc_appendix_numbers(bits, expected):
    value = struct.unpack(">d", bytes.fromhex(bits))[0]
    assert canonicalize(value) == expected


def test_sorting():
    assert canonicalize({"\ufb33": 1, "😀": 2, "\r": 3}) == '{"\\r":3,"😀":2,"דּ":1}'.encode()


def test_digest_stable():
    assert digest({"a": 1, "b": 2}) == digest({"b": 2, "a": 1})
    assert digest({"a": 2}) != digest({"a": 1})


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_invalid(value):
    with pytest.raises(ValueError):
        canonicalize(value)
