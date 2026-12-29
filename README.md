# H2 Memory Cube · 记忆魔方

**New chat. Same thread.** · **换个窗口，接着聊。**

[中文说明](README.zh-CN.md) · [Download v0.2.0](https://github.com/Nailonglaile158/h2-memory-cube/raw/main/dist/h2-memory-cube-0.2.0.zip) · [SHA-256](https://github.com/Nailonglaile158/h2-memory-cube/blob/main/dist/h2-memory-cube-0.2.0.zip.sha256) · [MIT](LICENSE)

A local memory plugin for Codex. Save the decisions you choose, revisit the exact wording, and bring just your working preferences into a new chat if you want.

> “Send the notice tonight.”<br>
> “Wait. Don’t send it until I confirm.”

A thousand records later, which instruction should a new chat see? Memory Cube keeps both versions and puts the pending decision first. An assistant can look up the original line before taking the next step.

## Try the 1,006-record demo

Download the ZIP, extract it, and open a terminal in the folder containing this README. Python 3.9+ on macOS or Linux is enough for the demo. No account, API key, model, or extra Python packages are needed.

```sh
python3 -B demo.py
```

The demo writes six synthetic records followed by 1,000 unrelated inventory entries. Each tool call starts a fresh process in the same temporary data directory. It cleans up after itself.

| Request | Expected result |
| --- | --- |
| Find “白狐” (White Fox) | Three records, including a later change from a water screen to a rock wall on East Stage. West Stage still uses fabric. |
| Check the notice | Record 005 is waiting for confirmation. Record 004 remains available as history. |
| Read preferences only | One preference, with no task details. |

The topics and alias are supplied in the fixture. This checks retrieval on those inputs. Natural language interpretation depends on the host assistant.

## Install in Codex

Use a Codex version with local plugin marketplace support. Keep the extracted directory in a stable location. From its root run the following commands, or use the same commands from a clone of this repository.

```sh
codex plugin marketplace add "$PWD"
codex plugin add h2-memory-cube@h2-local
codex plugin list -m h2-local
```

Open a fresh chat and select **记忆魔方** (Memory Cube). Restart Codex if the tools have not loaded. The bundled skill and interface are primarily in Chinese. You can ask in English.

1. **Save** — “Use Memory Cube to save these details in project Atlas. We planned to send the notice tonight. I have since put it on hold until I confirm. My style preference is to lead with the conclusion.”
2. **Resume in a new chat** — “Use Memory Cube to resume Atlas. What’s waiting on me? Quote my last instruction about the notice.”
3. **Take only the style** — “Use Memory Cube to read only the preferences from Atlas. Leave out the project details.”

Choose a distinct project name and use it again in new chats. A bare “continue” in an unbound chat cannot reliably select a project. The offline demo is temporary and does not populate your personal projects.

## How it works

| Local MCP tool | Purpose |
| --- | --- |
| `h2_index` | Append selected text and status changes with an expected revision. A stale write is rejected unless it repeats an existing batch. |
| `h2_read` | Read current summaries in resume, work, or preferences mode. Pending, withdrawn, and uncertain items come first. |
| `h2_fetch` | Retrieve source text by ID, topic, alias, or substring. Follow the latest record ID and page through longer results. |

Use a stable topic for revisions and distinct topics for different objects. The host chooses the fields and interprets the result. A waiting flag guides the assistant. The plugin has no power to send or block messages.

## Data and limits

- Records are **unencrypted local files** in `~/.local/share/h2-memory-cube/` by default. A project name refers to the same store across working directories for that OS user. Use separate names for unrelated work. Avoid secrets.
- The server uses standard Python libraries and local stdio. Text passed back to Codex enters your conversation and is subject to the host’s data handling. Only explicitly saved material can be retrieved. No background chat capture, automatic context clearing, or cross-device sync.
- The preview reads the journal locally and checks its hash chain. Each project is limited to 32 MiB of serialized data. Preferences mode filters tool output. Anyone with access to the files can read them.
- To withdraw a decision, record a new version. To erase a project, explicitly name it and confirm deletion of all versions. Uninstalling the plugin leaves the data directory in place. Deletion does not remove external backups or old chat messages.

## Source and tests

[Plugin source](plugins/h2-memory-cube/) · [Chinese guide](README.zh-CN.md) · [Original v0.1.0 experiment](https://github.com/Nailonglaile158/h2-memory-cube/blob/main/EXPERIMENT.md)

```sh
python3 -B tests/test_cube.py
```

The repository also preserves the separate v0.1.0 retrieval experiment. Its byte counts measure that experiment only. No model accuracy or cost savings are guaranteed by this preview.
