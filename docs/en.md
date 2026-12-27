# Fish Recall

Fish Recall keeps separate records of user statements, assistant replies, personal notes and verified outcomes. Each combination of private session, persona and conversation ID has a separate local library. Controls and model prompts are in Chinese.

## Set up

Use AstrBot 4.30.5 or a later 4.x version. Install the repository or release ZIP through the plugin manager. Send `/sid` from a private administrator chat, select that session and its current persona, then enable the plugin. Enable saving delivered turns and, if desired, automatic retrieval. The sender ID must match the final segment of a FriendMessage session.

Send an ordinary text message and check the Recall extension page after a complete reply. A send hook must match the final model response as a single plain text component. Streaming, partial and transformed replies can be skipped. The event cannot confirm whether a recipient read a message. The default retrieval cooldown excludes the most recent two minutes.

## Optional services and privacy

All switches start off. Keyword search runs locally. Automatic injection sends selected excerpts to the current chat model. Embedding providers receive searchable excerpts and queries only when configured and enabled. Lookup, personal notes, administrator detail access and archival each require permission. Archiving hides records and retains the underlying data.

For Fish Tide, bind both plugins to the same session and persona. Enable both integrations and enter `astrbot_plugin_fish_tide` in Recall and `astrbot_plugin_fish_recall` in Tide. The optional peer dashboard uses `service.peer_panel("recall")` on a configured bridge and offers only anonymous counts via `paired_snapshot()` when sharing is enabled.

The plaintext SQLite libraries live in `data/plugin_data/astrbot_plugin_fish_recall/scopes/`. Disable the plugin before backing up or removing a library. Public bug reports should use synthetic data only.

[GNU AGPL v3](../LICENSE)
