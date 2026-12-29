# Progress Log

What has been done, newest first. For what's next, see [BACKLOG.md](BACKLOG.md). For the ideas behind it, see [GUIDE.md](GUIDE.md).

## 2026-12-30

**Status:** Milestone 1 is built. Toprope finds a bug in a small project, fixes it and runs the tests, using the 4B model in its container. Next is [Milestone 2](BACKLOG.md).

### Milestone 1: it works

**Setup**

- Tried a container first: a Textual demo looked right in Windows Terminal, and the 4B answered through `host.docker.internal` in 1.3 seconds.
- Limited Docker to 2 GB of memory with a `.wslconfig` file in the Windows user folder, so it can run alongside LM Studio.
- Set up uv, Ruff, ty, pytest and import-linter, with one command for every check: `uv run scripts/check.py`. Plain `json.loads` is banned.
- Built one Docker image for both the launcher and the Dev Container.
- Wrote `CONTRIBUTING.md` with the coding standards.
- Agreed on six places to test, called seams, and built everything test-first.

**Agent**

- Built the four tools with their safety checks. Every line of that folder is covered by tests.
- Found that `.GIT` opens the same folder as `.git` on a shared Windows folder, and blocked both.
- Built the Chat Completions module and tested it with replies recorded from LM Studio.
- Built the agent loop, with approvals, a turn limit, error handling and a clean stop.
- Added context handling: limit big results, clear old ones in a batch, then summarise.
- Added a log of every session, in `.toprope/sessions`.
- Added settings from a file and environment variables. The API key can only come from the environment.

**TUI and launcher**

- Built the conversation, the approval question with a before and after view, the status line, Esc, and `/help`, `/model`, `/clear` and `/compact`.
- Built the `toprope` command. It checks that everything is running, keeps one container per project and refuses to start in folders such as `C:\Windows`.

**Reviewed**

- Reviewed the whole milestone twice, once against our standards and once against the plan. Each found 12 problems. None let the agent act without approval or leave the project folder.
- Fixed them test-first. The worst were a broken tool call that made every later message fail, a cut-off summary that replaced the conversation, and two ways to crash the app.
- Found that LM Studio can quietly leave out part of a conversation that is too long. Toprope now asks it how much context the model was loaded with.
- Added a check for libraries with known security problems.
- Agreed how to handle empty replies and the size of the context.

**Tried for real**

- Ran the whole app in its real container with the real 4B model. It fixed a planted bug and ran the tests.
- Saw the 4B claim that tests passed when none had run, and once give an empty answer. Changed the harness to handle both.
- Renamed the project folder to `Toprope`, renamed the branch to `main` and pushed it to GitHub.
- Got the repository ready to be public. Git now also ignores secrets, saved sessions and personal settings.

### Planning

- Checked that both local models (Qwen3.5 4B and 9B) can call tools through LM Studio.
- Ran one full agent loop by hand with the 4B model. It read a small file and spotted the bug in it.
- Measured rough speed: about 29 tokens per second for the 4B and 10 for the 9B (one short test each).
- Set the goal: a complete product with a TUI first and a GUI later, plus evals and fine-tuning.
- Checked that the TUI, eval and fine-tuning libraries have versions available for Python 3.13 on Windows. Nothing is installed yet.
- Decided to run the app in a Linux Docker container, with no native Windows version.
- Agreed the order of work, the four first tools, and approval for edits and commands.
- Checked that LM Studio accepts three API formats: Chat Completions, Responses and Messages.
- Compared four type checkers on sample code with 17 planted mistakes. Results are in section 10 of the guide.
- Agreed on Python, a hand-written agent loop, the code quality tools, and internet access in the container.
- Ran a full streamed tool loop in three API formats on the 4B model. All worked. Turning thinking off cut the time from about 11 to 6 seconds.
- Ran the same task with LangChain to compare its loop with ours.
- Agreed on the model API format, the TUI layout and how file edits work.
- Measured what clearing old tool results costs on the 4B. Clearing makes the model re-read what follows, so it should happen rarely and in batches.
- Checked `llmfit`: no model download is needed to start.
- Named the project Toprope, and agreed how the app starts, how context is managed and which features come first.
- Agreed the final plan, including code layout, settings and licence.
- Wrote the learning guide and set up the `docs` folder with this log and the backlog.
