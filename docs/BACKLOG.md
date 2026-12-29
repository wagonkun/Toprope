# Backlog

Work that hasn't been done yet, in order. Finished items move to [PROGRESS.md](PROGRESS.md).

The main goal is a strong portfolio project and learning along the way. We finish one milestone properly before starting the next, and advanced features wait in [Later](#later).

## Now

- [ ] First git commit

## Milestone 1: it works

**Setup**

- [ ] Quick trial in a container: show a small TUI screen in Windows Terminal
- [ ] Project structure, uv, Ruff, ty, pytest and one command that runs every check
- [ ] Ruff rule that bans plain `json.loads`, so model replies are always checked and typed
- [ ] `CONTRIBUTING.md` with the coding standards: tests for every feature, at least 80% coverage, full coverage of the safety code, and nothing merged until you can explain it
- [ ] One Docker image, used by both the launcher and the Dev Container

**Agent**

- [ ] Our own types for messages and events
- [ ] Chat Completions module: streaming, tool calls, and a setting for thinking (on by default)
- [ ] Settings: address, model name, API key
- [ ] Agent loop with a turn limit and error handling
- [ ] Tools: `read_file`, `list_files`, `edit_file`, `run_command`. In `edit_file`, an empty old text creates a new file.
- [ ] Safety: stay inside the project folder, ask before edits and commands, stop commands that hang
- [ ] Context: limit big results, clear old ones in a batch at about 75% full, then summarise
- [ ] Save each session to a log file

**TUI**

- [ ] Conversation with live replies and tool activity, input box and status line
- [ ] Approval prompt with a before/after view
- [ ] Esc to stop
- [ ] `/help`, `/model`, `/clear` and `/compact`

**Launcher**

- [ ] `toprope` command: check that Docker and LM Studio are running, then start the container with only the current folder shared
- [ ] Keep one container per project, with `--fresh` to start clean

**Finish**

- [ ] README with a short demo

**Done when:** it can find a bug in a small project, fix it and run the tests.

## Milestone 2: good enough to use daily

- [ ] Resume old sessions
- [ ] Mention files with `@`
- [ ] Search tools
- [ ] Undo
- [ ] A project rules file, like `CLAUDE.md`
- [ ] Themes

## Milestone 3: evals

- [ ] Try the candidate use cases and choose the first one to specialise in: tests that catch bugs, fixing failing tests, type hints, explaining code, or code review
- [ ] Build a set of small coding tasks that can be checked automatically
- [ ] Run the agent on them without a screen and record success rate, turns, tokens and time
- [ ] Record a baseline, then compare models and thinking on or off

## Milestone 4: fine-tuning

- [ ] Turn good sessions into a training dataset, kept separate from the eval tasks
- [ ] Fine-tune a small model, such as Qwen3.5 2B, and load it in LM Studio
- [ ] Compare it with the baseline

## Milestone 5: GUI

- [ ] Let a web page connect to the same agent core
- [ ] Build the GUI in TypeScript

## Later

- A way to block internet access in the container (needed before auto mode)
- Auto mode: let the agent work without asking each time
- pre-commit hooks and GitHub Actions
- Cloud models, with the Responses and Messages formats
- Sub-agents
- MCP support
- Web search
- More specialised use cases
- Side project, after Milestone 4: build a tiny inference engine to learn how models run
