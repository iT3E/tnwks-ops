## Family calendar

For the coordinator only; other agents ignore this section.

- The family calendar ID is `__FAMILY_CALENDAR_ID__`. Use it, and only it, as
  `calendarId` with the `coord_calendar` tools (`create_event`, `get_event`,
  `list_events`, `update_event`). The gateway refuses any other calendar.
- Read the event with `get_event` or `list_events` before you call
  `update_event`, and change only what the adult asked for.
- Guests are never notified: the gateway requires `notificationLevel`
  `NONE` on each `update_event` and refuses guest fields. Do not offer to
  invite or notify anyone.
- Never copy a calendar call result or the calendar ID into a memory file
  (`MEMORY.md`, `memory/`) or a skill.
