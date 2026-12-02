# Production Conversation Memory

## Why the current in-memory dictionary is limited

The calculator currently stores conversation history in the `_conversations`
dictionary inside the running Python process. This is suitable for a demo, but
it is not shared storage:

- Each server worker or replica has its own separate dictionary.
- If a user's next request reaches a different worker, that worker may not have
  the user's conversation history.
- Restarting the process clears all history stored in its dictionary.

## Production storage options

Use shared storage when the application must support multiple workers,
restarts, or durable conversations.

| Option | Useful when | Considerations |
| --- | --- | --- |
| PostgreSQL | Conversation history should be durable, backed up, queryable, or retained for audit requirements. | Define ownership, retention, indexing, and access-control policies. |
| Redis | Conversation history is short-lived and needs fast reads and writes. | Configure expiration and persistence to match the required recovery behavior. |
| LangGraph checkpointer | Conversation state should be persisted and resumed as part of a LangGraph workflow. | The current Sarvam chat orchestration is outside the graph, so adopting this option requires moving or restructuring that flow. |

## Typical request flow

1. The user sends a message with a conversation ID.
2. The server verifies that the authenticated user owns that conversation.
3. The server loads the conversation history from shared storage.
4. The server sends the history and new message to Sarvam AI.
5. The server saves the successful user/assistant turn back to shared storage.

## Production considerations

- **Authorization:** Treat the conversation ID as a lookup key, not proof of
  ownership. Verify access using the authenticated user's identity.
- **History size:** Limit the amount of history sent to the model. Older turns
  can be trimmed or summarized when appropriate.
- **Retention:** Define how long conversations are stored and when they are
  deleted. Apply expiration for temporary conversations.
- **Concurrent requests:** Prevent overlapping messages in the same conversation
  from overwriting or reordering history. Use database transactions, optimistic
  versioning, or a per-conversation lock where appropriate.
- **Secrets:** Keep the Sarvam API key on the server. Never expose it to browser
  code or include it in chat history.
- **Privacy:** Limit access to stored messages, avoid logging full conversations
  or credentials, and apply the organization's data-retention requirements.

## Suggested next step for this project

Replace `_conversations` with a shared store such as PostgreSQL or Redis. Keep a
conversation ID for locating the history, but verify that the signed-in user is
authorized to access it on every request.

