# Vera bot

**Approach.** One grounded composer branch per trigger kind builds each message from the four contexts. With `ANTHROPIC_API_KEY` set, an LLM rewrites it; the rewrite is rejected if the numbers change or a taboo word appears. Replies are rule-based: opt-out, auto-reply, deferral, commitment, off-topic.

**Run.** `python bot.py` (Python 3.10+, no packages). Set `TEAM_NAME`, `TEAM_MEMBER`, `CONTACT_EMAIL`, `PORT`.
`python make_submission.py <expanded dataset dir>` rebuilds `submission.jsonl`.

**Tradeoffs.** Predictable and no invented facts, at the cost of less varied copy. State is in memory, so run one instance and do not restart during the test. Reply detection is keyword-based.

**Data issues handled.** Placeholder trigger payloads fall back to the merchant's own numbers. Slot weekdays are computed from the ISO date. A refill trigger on a non-pharmacy is softened. Proactive sends skip customers who have no consent scope or opted out of reminders.

**What would help most.** Real payloads for generated triggers, open appointment slots, and consent scopes mapped to trigger kinds.
