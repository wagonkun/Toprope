# Progress Log

What has been done, newest first. For what's next, see [BACKLOG.md](BACKLOG.md). For the ideas behind it, see [GUIDE.md](GUIDE.md).

## 2026-12-30

**Status:** Milestone 1 started. No harness code yet.

- Limited Docker to 2 GB of memory with a `.wslconfig` file in the Windows user folder, so it can run alongside LM Studio.
- Reached LM Studio from inside a container through `host.docker.internal`. The 4B model answered in 1.3 seconds.
- Renamed the project folder to `Toprope`.
- Checked that both local models (Qwen3.5 4B and 9B) can call tools through LM Studio.
- Ran one full agent loop by hand with the 4B model. It read a small file and spotted the bug in it.
- Measured rough speed: about 29 tokens per second for the 4B and 10 for the 9B (one short test each).
- Set the goal: a complete product with a TUI first and a GUI later, plus evals and fine-tuning.
- Checked that the TUI, eval and fine-tuning libraries have versions available for Python 3.13 on Windows. Nothing is installed yet.
- Decided to run the app in a Linux Docker container, with no native Windows version. Docker Desktop was installed but not running, so reaching LM Studio from a container was tested later.
- Agreed the order of work, the four first tools, and approval for edits and commands.
- Checked that LM Studio accepts three API formats: Chat Completions, Responses and Messages.
- Added `CLAUDE.md` with working rules for Claude.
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
