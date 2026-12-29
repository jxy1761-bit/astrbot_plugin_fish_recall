# Fish Recall · 潮笺

**[v1.1.0](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall/releases/tag/v1.1.0) ships on GitHub only.** No releases are planned for January or February 2027. The DSH ports are experimental and have no long-term maintenance. Use the repository or the release ZIP with its SHA-256 checksum.

New options are off by default. Use `memory.continuity` for short follow-ups in the same conversation, `memory.followups` for separately attributed clarifications, and `memory.properties` for quantity and attribute matching. Enable both `tools.lookup` and `tools.timeline` for `fish_recall_timeline` by day and literal phrase. Timeline lookups grant no archive rights. With embeddings configured, `embedding.deep` extends manual search beyond the newest 12,000 vectors. Optional `embedding.accelerated` uses NumPy if available. For external events, link Tide 1.2.0 in both plugins and enable `tide.events` in Recall and `world.event_recall` in Tide's external mode. The default lookback is seven days. Local text search works independently. To review agreements in either mode, enable both integrations, Tide's `memory.share_plans` and Recall's `tide.plans`. Only records explicitly tied to the current conversation qualify.

[中文说明](../README.md) · [GitHub](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall) · [Latest release](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall/releases/latest) · [Issues](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall/issues)

Fish Recall helps one AstrBot persona find earlier messages in a private administrator chat. Each excerpt identifies who spoke and when. A personal note can describe a plan. An independent receipt can confirm a supported action. The plugin keeps these sources distinct.

Local keyword search works without Fish Tide, an embedding provider or an additional API key. Conversations still use your configured AstrBot chat model. The panel, tool descriptions and most language rules are in Chinese.

![Fish Recall dashboard with sample records and retrieval statistics](dashboard.png)

## One-step deployment request for an agent

Give this block to an agent with authorized access to your AstrBot instance. Identify the target instance and the features you want. For collection or retrieval, select the private session and persona through a trusted admin interface. Installation alone requires neither.

```text
Deploy Fish Recall on the AstrBot instance I have identified and authorized.
Repository https://github.com/jxy1761-bit/astrbot_plugin_fish_recall
Plugin name astrbot_plugin_fish_recall, author jxy1761-bit, AstrBot >=4.30.5 and <5.

Check the target, version, installed and failed plugins, existing settings and data first.
Reuse a healthy installation of the same version. Only upgrade this plugin if authorized, after a backup.
Preserve local edits, protected installs, other builds and orphaned data. Report conflicts before replacing anything.
Use only the GitHub repository above or a verified release ZIP for a pinned version.
Follow the README deployment procedure via the supported management API or WebUI.
Merge only the settings I authorized. With no feature request, install only. Never guess the session or persona.
Keep unrelated settings unchanged. Do not modify AstrBot core, send test messages or inspect chat content without permission.
Verify the loaded version and read back settings. Report source, enabled features, backup location, checks and gaps without identifiers, secrets or message text.
```

To enable ordinary memory, add “Use my designated private admin chat and its active persona. Enable saving delivered turns and automatic retrieval only.” A chat-only agent cannot perform management operations without authorized access.

## Install through AstrBot

Use **AstrBot 4.30.5 or a later 4.x release**. Source deployments require Python 3.12 or later. Fish Recall needs no additional runtime packages. Confirm the target platform and chat model can already handle a private conversation.

| Source | Steps |
| --- | --- |
| GitHub | Choose Install Plugin (+) → Install from URL in Installed. Enter `https://github.com/jxy1761-bit/astrbot_plugin_fish_recall`. |
| Release ZIP | Select the version on [Releases](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall/releases), download the author's `astrbot_plugin_fish_recall-<version>.zip`, verify its published SHA-256 and choose Install from File. |

Use one installation method. In Installed, verify the version, loading status and activation switch. Check that the configuration profile assigned to the chat permits the plugin. See [AstrBot's plugin guide](https://docs.astrbot.app/en/use/plugin.html).

## Bind a chat and choose permissions

All feature switches start off. Text settings are empty and numeric settings have defaults. An unbound installation leaves the memory library unopened. It does not import earlier AstrBot chats, diaries or other plugins' archives.

1. From a private administrator account, send `/sid` to the bot. In Plugins → Installed → Fish Recall → Configuration → 私聊绑定, select the full session ID. Its form is `platformID:FriendMessage:senderID`. The sender must be an AstrBot administrator for that session and match its final ID segment.
2. Select the persona actually used in that chat and enable the binding. The optional display name appears only in the local panel. Leave the time zone empty for host time or select a supported IANA name.
3. Choose permissions below and save. Collection stores plain text locally. Each combination of private session, persona and AstrBot conversation ID has a separate library. To see an older library, return to its original conversation and persona. Groups and background wakeups are excluded.

| Purpose | Configuration fields |
| --- | --- |
| Enable one binding | `binding.enabled`, `binding.owner_session`, `binding.persona_id` |
| Save newly delivered conversations | `memory.save_turns` |
| Include selected excerpts in relevant model requests | `memory.inject` |
| Show searchable excerpts to the local WebUI administrator | `memory.details` |
| Allow the model to search or write notes | `tools.lookup` and `tools.notes`, separately |
| Allow explicit archive requests | Both `tools.lookup` and `tools.archive` |

## Verify collection and retrieval

- In the authorized chat, try a harmless sentence such as “我给海边相册取名叫《云朵邮局》。” After the reply, check the record and fragment counts in Extensions → 潮笺. The agent must finish normally. AstrBot's send hook must contain one plain text component matching the final answer. Split, transformed or mixed-media replies can be skipped. Streaming may omit the send hook. The event cannot confirm that someone read the message.
- With automatic retrieval enabled, wait longer than the default 120-second cooldown and ask “海边相册当时叫什么？能找找我说过的原话吗？” Look for a scan and selected fragments in 最近检索. A correct answer alone could come from recent chat context. Explicit tool lookup can search immediately if the model chooses to call it.
- The panel shows statistics by default. Optional local details support searches by text or record ID and display up to 200 characters per fragment. A receipt link count does not establish how many times an action took place.

Since version 1.0.1, retrieved content and source guidance are attached temporarily to the current model request. Fish Recall leaves the system prompt unchanged. Defaults allow up to four excerpts for automatic retrieval and six for tool lookup, with a 1,450-character text budget. Scan statistics retain up to 1,000 entries for 30 days by default. Expiring statistics leaves the archive intact.

## Optional capabilities

- **Model tools** require a tool-capable model and permission in AstrBot's tool and persona settings. `fish_recall_search` looks up records and supported receipts. `fish_recall_note` records a personal account of 3–1,500 characters and deduplicates identical notes. These tools run through the model. Users can ask in ordinary language.
- **Archiving** requires explicit wording recognized by the plugin. Start with `请归档`, for example “请归档我给海边相册起旧名字的那条原话，先查清编号。” The model must search during the same turn. `fish_recall_archive` can hide up to three IDs from its latest search per call, with a default cooldown of 60 seconds. Original data stays on disk.
- **Embeddings** require both `embedding.enabled` and an AstrBot embedding provider in `embedding.provider`. The selected service receives searchable excerpts and queries. Changing providers rebuilds vectors. Keyword search remains available during provider failures.
- **Calendar** uses `calendar.enabled` with optional `calendar.birthday` and `calendar.met` dates in `YYYY-MM-DD` format. Valid past or current dates can appear on the local panel and in relevant retrieval requests.
- **Peer statistics** require a trusted authenticated bridge identified by `peer.plugin_id`. The viewing side enables `peer.enabled` to call `service.peer_panel("recall")`. The sharing side enables `peer.share` to make totals available to a local bridge through `paired_snapshot()`. Chat text, names and dates are excluded. Libraries stay separate.

## Connect Fish Tide 1.2.0

Install [Fish Tide](https://github.com/jxy1761-bit/astrbot_plugin_fish_tide) on the same instance and bind both plugins to the same administrator session, persona and current conversation. No peer bridge is required.

| Plugin | Settings group | Values |
| --- | --- | --- |
| Recall | 潮汐联动 | `tide.enabled = true` and `tide.plugin_id = "astrbot_plugin_fish_tide"` |
| Tide 1.2.0 | 潮笺联动 | `memory.recall_enabled = true` and `memory.recall_plugin = "astrbot_plugin_fish_recall"` |

**Companion mode (纯陪伴)** can provide correction signals without world receipts. Enable saving delivered turns in Recall and choose Tide's post-delivery analysis model under 情绪与约定. A challenge can suppress a disputed statement when it matches a recent saved assistant quote. The original conversation stays intact.

**External world mode (外部世界)** also requires a configured world service in Tide. Automatic or explicit searches can request matching purchase, wage and fare receipts in the current conversation. The default lookback is seven days with a three-second timeout. Ask about a receipt type, such as “最近有购入记录吗？”, or use the exact item name. Missing evidence leaves the outcome unknown.

Switching Tide modes changes Tide's own archive. Recall continues to use the same library for the same session, persona and conversation. Use separate AstrBot conversations if you want separate chat memories. Tide can display existing diary files when granted access. Recall does not scan workspaces, import diaries, write diary files or synchronize notes to disk outside its own database.

## Deployment API for authorized agents

These steps follow the [AstrBot 4.30.5 plugin routes](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.5/astrbot/dashboard/api/plugins.py). Use an authorized management session or a credential manager supplying an `X-API-Key` header with the `plugin` scope. Keep credentials out of URLs, chat and logs. Use the WebUI if the installed API differs.

In the examples below, replace `{P}` with `/api/v1/plugins`. The local `{name}` is `astrbot_plugin_fish_recall`. Require a successful HTTP response and `status: "ok"` at each step.

1. Use `GET {P}` and `GET {P}/failed`. Verify `name`, `author`, `repo`, `root_dir_name`, `version`, `activated`, `failed` and `install_source`. Resolve any existing installation before writing.
2. Check the repository, release tag, plugin name and digest against GitHub Releases.
3. Send `POST {P}/install/github` with `{"repository":"https://github.com/jxy1761-bit/astrbot_plugin_fish_recall"}` or upload a verified ZIP to `POST {P}/install/upload` in the multipart field `file`. Choose only one method.
4. Read `GET {P}/{name}/config`. Check `data.config` and `data.metadata[name].items`. Deep-merge only approved changes. Stop before overwriting missing, masked or concurrently changed settings.
5. If anything changed, send `PUT {P}/{name}/config` with the full merged settings under the JSON key `config`. Saving triggers a reload. Recheck configuration, activation and failed plugins. To reactivate a disabled installation with authorization, send `PATCH {P}/{name}/enabled` with `{"enabled":true}`.
6. For an authorized upgrade after a backup, verify the source, target version and `updates_enabled` before sending `POST {P}/{name}/update` with `{}`. Recheck the actual state after any timeout or reload error. A failed reload can leave new settings on disk.

For example, when saving and automatic retrieval are both authorized, replace these placeholders and merge the following **partial** object into the existing configuration before submitting the full result.

```json
{
  "binding": {
    "enabled": true,
    "owner_session": "<platformID>:FriendMessage:<adminID>",
    "persona_id": "<personaID>"
  },
  "memory": {
    "save_turns": true,
    "inject": true
  }
}
```

For a new installation with authorized local access, the [official CLI](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.5/astrbot/cli/commands/cmd_plug.py) also accepts a directory. Run it only in the initialized instance directory containing the `.astrbot` marker and the correct `data` folder, with no existing plugin target. Replace the placeholder with the verified extracted directory containing `metadata.yaml` and `main.py`.

```shell
astrbot plug install "<extracted-plugin-directory>"
```

Verify loading separately. Restart through the existing deployment process only if needed and authorized.

## Upgrades, backups and rollback

- Compare the installed version and source with [Releases](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall/releases). Use the single-plugin update action where supported. File installs may need a new verified ZIP. Reloading reads existing code.
- Locate the active persistent data volume, including container mounts. Disable Fish Recall and wait for writes to stop. Back up its code, configuration and full data directory, including SQLite side files. Typical relative paths are `data/plugins/astrbot_plugin_fish_recall/`, `data/config/astrbot_plugin_fish_recall_config.json` and `data/plugin_data/astrbot_plugin_fish_recall/scopes/<scope>/book.sqlite3`. Check the installed directory name when locating the code and configuration.
- Restore the intended activation state and confirm permissions and record counts. Before rollback, stop writes and separately preserve any new records. Restore the matching code and settings. If database compatibility is uncertain, test an isolated copy first. Never replace newer memories with a stale backup. Check the configuration and persistent data deletion options during removal.

## Troubleshooting and privacy

If installation fails, check the GitHub URL, version, host or container connectivity, failed plugin list and logs. For an inactive panel, verify both activation switches, administrator membership, session ID, current persona, time zone and conversation. For missing records, check the save switch, delivery format and content filters. For missing retrieval, check cooldown, tool permissions, persona capabilities and scan statistics.

The SQLite database and settings are plaintext. Restrict access to the data volume, backups and dashboard. Filters cannot identify every secret. Retrieval and tool output can reach the chat model. Disabling collection alone leaves other permissions unchanged. Disable the plugin to stop processing. Archiving or uninstalling cannot clear AstrBot chat history, backups or provider records.

Report problems with synthetic examples, versions and redacted errors. Keep databases, raw logs, private screenshots and configuration files out of public reports.

For development, install pytest and pytest-asyncio in a compatible AstrBot environment. Run `python -m pytest tests` from this repository with an isolated data directory.

[GNU AGPL v3](../LICENSE)
