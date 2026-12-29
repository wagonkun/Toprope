# Backlog

Work that hasn't been done yet, in order. Finished items move to [PROGRESS.md](PROGRESS.md).

The main goal is a strong portfolio project and learning along the way. We finish one milestone properly before starting the next, and advanced features wait in [Later](#later).

## Milestone 2: good enough to use daily

- [ ] Stop the app in the container when its terminal window is closed. Until then, `toprope --fresh` clears leftovers.
- [ ] Try the Dev Container in VS Code, and the launcher on Linux. Neither has been tested yet.
- [ ] Record a short video or GIF for the README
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
- Publish the image, so people don't have to build it themselves
- Sub-agents
- MCP support
- Web search
- More specialised use cases
- Side project, after Milestone 4: build a tiny inference engine to learn how models run
