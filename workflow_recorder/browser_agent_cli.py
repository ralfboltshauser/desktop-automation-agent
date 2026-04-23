"""CLI: run a browser-use agent with OpenAI and your Chrome profile (or CDP)."""

from __future__ import annotations

import argparse
import asyncio
import sys

from browser_use import Browser

from workflow_recorder.pipeline_runner import run_browser_agent_task


def _print_profiles() -> int:
	rows = Browser.list_chrome_profiles()
	if not rows:
		print('No Chrome profiles found (is Chrome installed?).', file=sys.stderr)
		return 1
	for row in rows:
		print(f'{row["directory"]}\t{row.get("name", "")}')
	return 0


def main() -> int:
	parser = argparse.ArgumentParser(description='browser-use with your Chrome profile and OPENAI_API_KEY.')
	parser.add_argument('task', nargs='?', help='Natural-language task for the agent')
	parser.add_argument('--list-profiles', action='store_true', help='List Chrome profile-directory names and exit')
	args = parser.parse_args()

	if args.list_profiles:
		return _print_profiles()

	if not args.task:
		parser.error('task is required unless you pass --list-profiles')

	asyncio.run(run_browser_agent_task(args.task))
	return 0


if __name__ == '__main__':
	raise SystemExit(main())
