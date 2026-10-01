"""Outbound connections try IPv4 first (2026-10-01: Venus's IPv6 went nowhere)."""

from __future__ import annotations

import socket

from kai import net
from kai.config import load_config


def _info(family: int, address: str) -> tuple:
    return (family, socket.SOCK_STREAM, 6, "", (address, 443))


def test_ipv4_comes_first_and_ipv6_is_kept() -> None:
    infos = [
        _info(socket.AF_INET6, "2607::1"),
        _info(socket.AF_INET, "1.2.3.4"),
        _info(socket.AF_INET6, "2607::2"),
        _info(socket.AF_INET, "5.6.7.8"),
    ]
    assert [i[4][0] for i in net.ipv4_first(infos)] == [
        "1.2.3.4",
        "5.6.7.8",
        "2607::1",
        "2607::2",
    ]


def test_an_ipv6_only_host_is_still_reached() -> None:
    only = [_info(socket.AF_INET6, "2607::1")]
    assert net.ipv4_first(only) == only


def test_installing_reorders_lookups_once(monkeypatch) -> None:
    calls = []

    def fake(*args, **kwargs):
        calls.append(args)
        return [_info(socket.AF_INET6, "2607::1"), _info(socket.AF_INET, "1.2.3.4")]

    monkeypatch.setattr(net, "_original", fake)
    monkeypatch.setattr(net, "_installed", False)
    monkeypatch.setattr(socket, "getaddrinfo", fake)
    net.prefer_ipv4()
    net.prefer_ipv4()
    assert socket.getaddrinfo("example.com", 443)[0][0] == socket.AF_INET
    assert len(calls) == 1


def test_it_is_on_unless_turned_off(tmp_path) -> None:
    none = tmp_path / "none.env"
    assert load_config(environ={}, env_file=none).backend.prefer_ipv4 is True
    off = load_config(environ={"KAI_PREFER_IPV4": "false"}, env_file=none)
    assert off.backend.prefer_ipv4 is False
