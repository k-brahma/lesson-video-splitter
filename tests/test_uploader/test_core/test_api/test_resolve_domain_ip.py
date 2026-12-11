"""Tests for uploader.core.api.course.resolve_domain_ip."""

from unittest.mock import patch

from uploader.core.api.course import resolve_domain_ip


def test_resolve_domain_ip_returns_hostname_and_ip():
    with patch("uploader.core.api.course.socket.getaddrinfo", return_value=[(None, None, None, None, ("192.168.0.10", 0))]):
        hostname, ip_address = resolve_domain_ip("http://example.local:8000/path")

    assert hostname == "example.local"
    assert ip_address == "192.168.0.10"


def test_resolve_domain_ip_returns_hostname_when_unresolved():
    with patch("uploader.core.api.course.socket.getaddrinfo", side_effect=OSError("lookup failed")):
        hostname, ip_address = resolve_domain_ip("https://example.local")

    assert hostname == "example.local"
    assert ip_address is None


def test_resolve_domain_ip_returns_none_for_invalid_domain():
    hostname, ip_address = resolve_domain_ip("not a valid url")

    assert hostname is None
    assert ip_address is None
