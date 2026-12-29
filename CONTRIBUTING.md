# Contributing to Toprope

Toprope is a learning project and a highlight of its author's portfolio, so clear code matters as much as clever code. Good solutions are welcome here, as long as a reader can follow them.

## Set up

You need Docker, and a model server such as LM Studio if you want to run the agent itself. The tests don't need a model.

**With VS Code:** open the folder and choose "Reopen in Container". The Dev Container installs everything.

**Without VS Code:** build the image, start a container with this folder shared, and install the libraries in it.

```sh
docker build -t toprope .
docker run -d --init --name toprope-dev --add-host host.docker.internal:host-gateway --mount "type=bind,source=${PWD},target=/workspace" -e UV_PROJECT_ENVIRONMENT=/home/toprope/dev-venv -e TOPROPE_BASE_URL=http://host.docker.internal:1234/v1 toprope
docker exec toprope-dev uv sync --all-extras
```

Then put `docker exec toprope-dev` in front of the commands below.

## Check your work

```sh
uv run scripts/check.py
```

This runs the formatter, linter, type checker, import rules and tests at the same time. It also checks whether any library we use has a known security problem, which needs the internet. Everything must pass before you commit.

While you work, these are faster:

```sh
uv run pytest tests/tools     # one folder of tests
uv run ruff format .          # fix the layout
uv run ruff check . --fix     # fix what the linter can fix itself
```

## Standards

1. **Every feature has tests**, and the test comes first. Watch it fail, then write the code.
2. **Test at the agreed seams:** the agent loop, Chat Completions, tools, TUI, launcher and settings. A seam is an entrance the rest of the program uses too. Don't test private functions: those tests break when you tidy up working code, and still pass when nothing calls the function.
3. **Fakes copy something real.** A fake model server plays back a recording from `tests/recordings`, not a reply you imagined. The exception is a reply that is broken on purpose, such as half a line of JSON, because you can't record those on demand.
4. **At least 80% of the code is covered by tests, and 100% of `src/toprope/tools`.** That folder decides what the agent may touch.
5. **No plain `json.loads`.** Text from a model can be anything, so read it with a pydantic model, which checks it and gives it types. The linter enforces this.
6. **The parts stay separate.** The core never imports the TUI, tools or providers, and the launcher imports none of them. The import rules enforce this.
7. **Docs change with the code.** Update `docs/PROGRESS.md` and `docs/BACKLOG.md` in the same piece of work.
8. **Nothing gets merged until you can explain it yourself**, including code that an AI wrote.
