# Rive prototype of the assistant avatar

`callboard-avatar/scene.rml` is the avatar rebuilt in Rive's text format (RML), with the motion the site now uses:

- idle: three blinks every 6 seconds, one single and one double
- `thinking = true` (a view model boolean): the eyes look up and the upper flap falls every 0.8 s, like a split-flap board

The site does not load this file. On Rive's free plan every exported `.riv` starts with a 2–3 second RIVE splash screen, so the same motion is drawn in code instead: `web/src/components/animated-avatar.tsx` and the `cb-av-*` rules in `web/src/app/globals.css`. The timings there match this prototype.

## Working on it

The Rive CLI needs a newer glibc than Ubuntu 20.04 has, so it was run in an Ubuntu 24.04 container. From this folder:

```sh
rive callboard-avatar --verify                                   # check the file
rive callboard-avatar --screenshot=idle.png --advance=2          # idle frame
rive callboard-avatar --screenshot=think.png --data=thinking=true --advance=31
rive callboard-avatar                                            # live preview window
rive callboard-avatar --publish                                  # write the .riv (needs `rive login`)
```

In the container, leave out `xvfb-run`: headless captures use the EGL device directly and hang under a virtual display.

## Rebuilding the scene

The shapes come from `web/public/brand/characters/avatar.svg`:

```sh
rive svg avatar.svg --size=500x500 --out=avatar.rml
python3 build_scene_shapes.py avatar.rml scene           # writes scene.head (artboard and shapes)
python3 build_scene_motion.py scene.tail                 # animations, state machine, view model
cat scene.head scene.tail > callboard-avatar/scene.rml
```

If Callboard moves to a paid Rive plan, `--publish` writes a `.riv` without the splash, and the web runtime (`@rive-app/react-canvas`) can replace the SVG version. Serve the runtime's `rive.wasm` from the site itself rather than its default CDN.
