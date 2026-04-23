"""Chrome + browser-use wiring driven by environment variables.

``browser-use`` copies your real Chrome profile into a temp user-data dir before
launch (see ``BrowserProfile._copy_profile``). That avoids corrupting the live
profile when Chrome is open, but it is a snapshot at launch time—not a second
window attached to the same process.

To attach to an **already running** Chrome (same tabs/session), set
``CHROME_CDP_URL`` or ``CHROME_CDP_DISCOVER=1`` (Chrome must expose DevTools,
e.g. launched with ``--remote-debugging-port=9222``).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from browser_use import Browser
from dotenv import load_dotenv


def load_application_env() -> None:
	load_dotenv()


def require_openai_api_key() -> str:
	key = os.environ.get('OPENAI_API_KEY', '').strip()
	if not key:
		raise RuntimeError(
			'OPENAI_API_KEY is missing. Export it in your shell or add it to a .env file '
			'(this project loads .env via python-dotenv).'
		)
	return key


def _profiles_by_directory() -> dict[str, str]:
	out: dict[str, str] = {}
	for row in Browser.list_chrome_profiles():
		out[row['directory']] = row.get('name', row['directory'])
	return out


def resolve_chrome_profile_directory(env: Mapping[str, str] | None = None) -> str | None:
	"""Return the Chrome ``profile-directory`` folder name (e.g. ``Default``, ``Profile 1``).

	Resolution order:
	1. ``CHROME_PROFILE_DIRECTORY`` if set (must match a real profile folder).
	2. First profile whose *name* equals ``CHROME_PROFILE_NAME`` (case-sensitive).
	3. ``None`` → ``Browser.from_system_chrome`` picks the first listed profile.
	"""
	env = env if env is not None else os.environ
	explicit = (env.get('CHROME_PROFILE_DIRECTORY') or '').strip()
	if explicit:
		known = _profiles_by_directory()
		if explicit not in known:
			known_list = ', '.join(sorted(known)) or '(none found)'
			raise RuntimeError(
				f'CHROME_PROFILE_DIRECTORY={explicit!r} is not in this Chrome install. '
				f'Known directories: {known_list}. Run `uv run browser-use-agent --list-profiles`.'
			)
		return explicit

	name_match = (env.get('CHROME_PROFILE_NAME') or '').strip()
	if name_match:
		for row in Browser.list_chrome_profiles():
			if row.get('name') == name_match:
				return row['directory']
		raise RuntimeError(
			f'No Chrome profile named {name_match!r}. Run `uv run browser-use-agent --list-profiles`.'
		)

	return None


def build_browser_from_env() -> Browser:
	"""Construct a ``Browser`` session from environment (see module docstring)."""
	load_application_env()

	cdp = (os.environ.get('CHROME_CDP_URL') or '').strip()
	discover = os.environ.get('CHROME_CDP_DISCOVER', '').lower() in ('1', 'true', 'yes')
	if discover:
		from browser_use.skill_cli.utils import discover_chrome_cdp_url

		cdp = discover_chrome_cdp_url()

	if cdp:
		return Browser(cdp_url=cdp)

	profile_directory = resolve_chrome_profile_directory()
	return Browser.from_system_chrome(profile_directory=profile_directory)
