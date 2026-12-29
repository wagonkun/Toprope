# Toprope

A coding agent for your terminal that runs in a container and asks before it acts.

You describe a task. A model running on your own PC reads your code, suggests changes and runs your tests. You approve every edit and every command. It's named after the climbing style where a rope from above catches you if you fall.

![Toprope asking for approval before changing one line of cart.py](docs/images/question-1.svg)

I built it from scratch in Python, without an agent framework, to learn how coding agents work.

## What it does

- **Asks first.** You see the exact change or command, and nothing happens until you press `Y`.
- **Stays in one folder.** It runs in a Docker container that can only see the project you started it in.
- **Uses your own model.** It works with LM Studio and is built for any server that speaks OpenAI's Chat Completions format.
- **Copes with small models.** It clears and summarises old messages when the context fills up, and tells the model what went wrong when it makes a mistake.
- **Keeps a record.** Every session is saved in `.toprope/sessions`, which git ignores.

## A real session

The task was "The tests fail. Find the bug, fix it and run the tests." The model was Qwen3.5 4B on a laptop with 6 GB of graphics memory.

1. It listed the files, then read `cart.py` and its tests.
2. It found that the loop skipped the first price, and asked to change `prices[1:]` to `prices`.
3. It asked to run `python -m pytest`, and both tests passed.

![The finished session, with the edit made and both tests passing](docs/images/finished.svg)

## Try it

You need [Docker](https://www.docker.com/products/docker-desktop), [uv](https://docs.astral.sh/uv/) and a model server. With [LM Studio](https://lmstudio.ai), download a model that supports tool use and start the server from the Developer tab.

```sh
git clone https://github.com/wagonkun/Toprope.git
cd Toprope
docker build -t toprope .
uv tool install .
```

Then go to any project and start it:

```sh
cd path/to/your/project
toprope
```

Each project keeps its own container, so anything installed in it is still there next time. `toprope --fresh` starts with a new one.

| Key or command | What it does |
|---|---|
| `Enter` / `Ctrl+J` | Send / start a new line |
| `Esc` | Stop the agent |
| `/model` | List the models, or switch with `/model name` |
| `/compact` | Summarise the conversation to make room |
| `/clear` | Start a new conversation |
| `Ctrl+Q` | Quit |

## Settings

Put these in `~/.config/toprope/config.toml`. All of them are optional, and these are the defaults:

```toml
base_url = "http://localhost:1234/v1"
model = "qwen3.5-4b"
thinking = true
context_window = 16384          # the most to use, less if LM Studio loaded the model with less
max_turns = 25
command_timeout_seconds = 120
```

An environment variable such as `TOPROPE_MODEL` wins over the file. An API key can only be set with `TOPROPE_API_KEY`.

## How it's built

```
src/toprope/
├── core/        the agent loop, messages, events and context handling
├── providers/   talks to models, one module per API format
├── tools/       read, list, edit and run, plus the safety checks
├── tui/         the terminal screen
└── launcher/    the small program that starts Docker
```

The core knows nothing about the screen, so a GUI and automated evals can use it later. The import rules enforce that split, and every line of `tools/` is covered by tests.

- [Learning guide](docs/GUIDE.md): the ideas and decisions behind it, in plain language
- [Contributing](CONTRIBUTING.md): how to set it up and check your work
- [Progress](docs/PROGRESS.md) and [backlog](docs/BACKLOG.md)

## What it can't do yet

- The container can use the internet, so read a command before you approve it.
- An approved command can change anything in your project folder, so keep your work in git.
- If you close the terminal window without quitting, the app keeps running in its container. `toprope --fresh` clears it.

## Licence

[MIT](LICENSE)
