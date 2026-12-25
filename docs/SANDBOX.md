# The sandbox

Bots are untrusted code: an LLM writes them and nobody reads them before they
run. So each bot runs in its own Docker container, which exists for one match only.

```
arena (your machine)                      container (one per bot, per match)
  SandboxedBot  ── one JSON line ──►  stdin   harness.py ──► the bot's act()
                ◄── one JSON line ──  stdout
```

The bot's code is sent over stdin as well, so no folder of the host is shared with a container.

## What a bot could try, and what stops it

| Attack | Defence | Tested by (`bots/evil/`) |
|---|---|---|
| Never answer | 0.2 s per turn; forfeit after 10 failed turns | `infinite_loop` |
| Answer just in time, every turn | 20 s of thinking time for the whole match | (in `test_sandbox.py`) |
| Hang while loading | 3 s to load | `load_loop` |
| Fork bomb | `--pids-limit 64` | `fork_bomb` |
| Use up all memory | `--memory 128m`, no swap | `memory_hog` |
| Write to disk | `--read-only`, `--ipc none`, `--log-driver none` | `disk_writer` |
| Use the network | `--network none` | `network` |
| Steal API keys or read files | no environment variables or folders are passed in | `snooper` |
| Become root | `--user nobody`, `--cap-drop ALL`, `no-new-privileges` | `snooper` |
| Attack the Linux kernel | `seccomp=builtin` blocks risky system calls | `syscalls` |
| Send junk or fake replies | anything that isn't the expected JSON is skipped | `garbage_output` |
| Send an endless reply | cut off at 64 KB | `output_flood` |
| Never read its input, so the pipe fills up | writes have a deadline too | (in `test_sandbox.py`) |
| Outlive a crashed arena | the container kills itself after 10 minutes | not tested |

## Whose fault is it?

- **`BotError`**: a crash or a missed deadline. The bot's units stay that turn.
- **`BotDisqualifiedError`**: the bot can't continue. It forfeits, whatever the score.
- **`SandboxError`**: *our* problem, such as Docker not running. The match stops and nobody
  loses: otherwise an outage would show up as a wave of losses in the ratings.

## In a visitor's browser

On the website, bots written for visitors never reach our server. They run in the visitor's own
browser: Python compiled to WebAssembly, in a separate thread (`web/public/arena/worker.js`).

| Attack | Defence |
|---|---|
| Never answer | the page stops the thread after 6 s without a sign of life |
| Send data somewhere | the network functions are removed, and the browser blocks other websites for this file (`web/public/_headers`) |
| Read the page, cookies or saved bots | a thread has no access to the page or its storage, and scripts can't read the cookie |
| Run JavaScript from Python | the same rules forbid turning text into code |

What's left is a bot that shows its own visitor a wrong result. Nobody else ever sees it.

## Known limits

- Containers share the host's kernel, so a kernel vulnerability could still let a bot out.
  Running bots uploaded by strangers would call for a stronger layer, such as gVisor.
- Time limits use real time, so a badly overloaded machine can make a slow bot miss turns.
- A bot shares its process with `harness.py` and can break it. That only hurts the bot itself.
