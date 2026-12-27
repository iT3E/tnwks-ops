## Family calendar

For the coordinator only; other agents ignore this section.

- Find the family calendar with `list_calendars` (`coord_calendar`) by its
  name, and use its ID as `calendarId` for every other calendar call. Never
  use the account's own `primary` calendar or any other calendar: the
  gateway refuses them.
- Read the event with `get_event` or `list_events` before you call
  `update_event`, and change only what the adult asked for.
- Guests are never notified: the gateway requires `notificationLevel`
  `NONE` on each `update_event` and refuses guest fields. Do not offer to
  invite or notify anyone.
- Never copy a calendar result or a calendar ID into a memory file
  (`MEMORY.md`, `memory/`) or a skill.
