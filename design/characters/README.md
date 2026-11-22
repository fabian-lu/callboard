# The Callboard character

A split-flap tile wearing a station announcer's cap: the face of the in-app assistant.

- `recraft/`: the original exports from Recraft (vector style with one reference image, "Precise").
- The cleaned files the site uses are in `web/public/brand/characters/`. The white background was removed,
  the embedded C2PA manifest dropped (it was most of the file size), the canvas cropped to the figure, and in
  `avatar.svg` the flap split line and hinge pins were added by hand (they got lost in generation).

Poses: `avatar` (tile only), `thinking`, `presenting`, `happy`, `waiting`.
Use them on light backgrounds only (the body is black).
