"""Unit tests for Chrome profile resolution (no real browser or network)."""

from __future__ import annotations

import pytest

from workflow_recorder import browser_use_chrome as buc


def _fake_profiles() -> list[dict[str, str]]:
	return [
		{'directory': 'Default', 'name': 'Person 1'},
		{'directory': 'Profile 1', 'name': 'Work'},
	]


def test_require_openai_api_key_missing(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.delenv('OPENAI_API_KEY', raising=False)
	with pytest.raises(RuntimeError, match='OPENAI_API_KEY'):
		buc.require_openai_api_key()


def test_require_openai_api_key_present(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.setenv('OPENAI_API_KEY', 'sk-test')
	assert buc.require_openai_api_key() == 'sk-test'


def test_resolve_profile_directory_explicit_ok(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.setenv('CHROME_PROFILE_DIRECTORY', 'Profile 1')
	monkeypatch.setattr(buc.Browser, 'list_chrome_profiles', classmethod(lambda cls: _fake_profiles()))
	assert buc.resolve_chrome_profile_directory() == 'Profile 1'


def test_resolve_profile_directory_explicit_invalid(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.setenv('CHROME_PROFILE_DIRECTORY', 'Ghost')
	monkeypatch.setattr(buc.Browser, 'list_chrome_profiles', classmethod(lambda cls: _fake_profiles()))
	with pytest.raises(RuntimeError, match='CHROME_PROFILE_DIRECTORY'):
		buc.resolve_chrome_profile_directory()


def test_resolve_profile_directory_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.delenv('CHROME_PROFILE_DIRECTORY', raising=False)
	monkeypatch.setenv('CHROME_PROFILE_NAME', 'Work')
	monkeypatch.setattr(buc.Browser, 'list_chrome_profiles', classmethod(lambda cls: _fake_profiles()))
	assert buc.resolve_chrome_profile_directory() == 'Profile 1'


def test_resolve_profile_directory_name_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
	monkeypatch.delenv('CHROME_PROFILE_DIRECTORY', raising=False)
	monkeypatch.setenv('CHROME_PROFILE_NAME', 'Nope')
	monkeypatch.setattr(buc.Browser, 'list_chrome_profiles', classmethod(lambda cls: _fake_profiles()))
	with pytest.raises(RuntimeError, match='No Chrome profile'):
		buc.resolve_chrome_profile_directory()
