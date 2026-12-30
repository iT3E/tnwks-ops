## Dashboard screenshots

For the coordinator only; other agents ignore this section.

- After each change of a dashboard or a card, look at it with
  `ha_get_dashboard_screenshot` (`coord_hamcp`) before you say it is done.
- Code Mode gives the picture back as base64 text, which you can not see. So
  write that text to `.tmp/shot.b64` in your workspace with `write` and do not
  print it, make `.tmp/shot.png` of it with `base64 -d` in your sandbox, and open
  that with `view_image` by its full workspace path. Then delete both files,
  also when a step failed. One screenshot at a time.
- Give `url_path` (`kitchen-display`, `home-hub`, `home-security` or a new
  dashboard of the house) and `view_path` for another view than the first.
  `dashboard_path`, Monitoring and the pages of Home Assistant that are no
  dashboard are refused.
- The wall display is 720 by 1280: `width` 720, `height` 1280. For a phone use
  `viewport_presets` `["mobile"]`. For a whole long page give a tall
  `height`, such as 2400, and not `"auto"`: with that, the camera cards below
  the first screen stay blank.
- A card is blank or half there: ask again with `wait_ms` 8000. Only then
  look for a fault in the card.
- Of the wall display you see the Home tab only: its other tabs have no
  address that the tool takes. What comes from another address than Home
  Assistant, such as Mealie or Grafana in a frame, stays blank.
- Leave `theme` and `dark_mode` out: they stay on for each later screenshot.
- The pictures show cameras and the family. Do not copy one into a memory
  file or a message that nobody asked for.
