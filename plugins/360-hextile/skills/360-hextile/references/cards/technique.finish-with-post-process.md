# technique.finish-with-post-process
kind: technique
synopsis: Finishing a 360 still: which effects are live on the render and which need their own Commit, the 33 older effects (live GET /api/post-process/hooks), which suit which styles, measured finishes, and when to leave a picture alone.

## What it does

Post Process effects run over the whole finished picture at once, after diffusion: colour, tone, grain and texture. They repaint nothing and make a **new render**, not a draft: undo is simply keeping on using the old render. `post-process-still` saves a new render. Compare it with the original before choosing which to use.

## Live first

`list_effects` is the truth for which effects are live. Today these go on the
render's stack with `edit_render_effects` (`effects` card), with no new render:
`color_lut` (as `hextile.colour/lut`), `brightness_contrast`, `levels`,
`white_balance`, `vibrance`, `hsl_adjustment`, `channel_mixer`, `split_toning`,
`aces_tonemap` (as `hextile.colour/tone_map`), `gradient_map` (picture sources
only; a depth-driven map is the older processed one). Every other effect below
needs Commit as its own step: the run below. Parameter lists below are the older processors'; for the
stack use what `list_effects` returns.

The run reads the file you give it, without live effects. For grain over a live
grade, export a PNG (it carries the stack) and use that file as the input.

## How to run a finish

`run_workflow` with builtin `post-process-still` (`edit`, `execution_mode: "whole_image"`), overrides:

```json
{"input": {"source": "file", "path": "<absolute image-file path>"},
 "post_process": {"enabled": true, "execution_mode": "whole_image",
   "hooks": [{"hook_id": "film_grain", "enabled": true, "events": ["post_render"],
              "intensity": 0.08, "size": 1.0}]}}
```

- `hooks` replaces the whole list in the template, so send every effect you want; each needs `"enabled": true` and a supported event from the hook's list.
- Effects can also be set in a pass's own `post_process` in a tile workflow. For whole-image finishes, use hooks that support `post_render`. For tile-stage effects, use each hook's supported tile event in that pass's `post_process`. Geometric effects (mirror, kaleidoscope, offset, Möbius warp, De-Pinch) have their own apply tools.
- **`GET /api/post-process/hooks` is the live source** for current effect IDs, parameter names, defaults, ranges and supported events. The list below is from `call_hextile_api {"method":"GET","path":"/api/post-process/hooks"}`; each line is `param default (min–max)`, or `param default (choices)`. Every hook also has `enabled` and `events`; parameters not listed keep their defaults.
- **24 effects support `post_render` and are listed first.** The last 9 are **tile-stage only** (`pre_tile`/`post_tile`). Use the events each hook lists (post_render for whole-image; pre_tile/post_tile per hook). Whole-image refuses tile events, so run tile-stage effects in a tile pass's own `post_process` on a template pass. All 33 are reachable; nothing needs a special tool.

### Whole-image effects (post_render)

- `color_lut` (Color Grade (LUT)): lut_name 'none' (none); intensity 1.0 (0.0–1.0).
- `film_grain` (Film Grain): intensity 0.15 (0.0–1.0); size 1.0 (0.5–4.0); roughness 0.5 (0.0–1.0); color_amount 0.2 (0.0–1.0); shadow_boost 1.5 (0.0–2.0); highlight_protect 0.7 (0.0–1.0); seed 0 (0–9999).
- `chromatic_grain` (Chromatic Grain): preset 'portra_400' (portra_400|trix_400|velvia_50|hp5_plus|custom); red_size 1.0 (0.3–3.0); green_size 0.8 (0.3–3.0); blue_size 1.3 (0.3–3.0); intensity 0.12 (0.0–0.5); seed 42 (0–9999).
- `chromatic_aberration` (Chromatic Aberration): strength 1.0 (0.0–5.0); direction 'radial' (radial|horizontal|vertical); red_shift 1.0 (-2.0–2.0); blue_shift -1.0 (-2.0–2.0).
- `bloom` (Bloom): threshold 0.8 (0.3–1.0); radius 20.0 (2.0–100.0); intensity 0.5 (0.0–2.0); tint_r 1.0 (0.5–1.5); tint_g 1.0 (0.5–1.5); tint_b 1.0 (0.5–1.5).
- `halation` (Halation): threshold 0.7 (0.3–1.0); radius 15.0 (1.0–50.0); warmth 0.7 (0.0–1.0); intensity 0.3 (0.0–1.0).
- `noise_toolkit` (Noise Toolkit): noise_type 'gaussian' (gaussian|poisson|salt_pepper|uniform); intensity 0.1 (0.0–1.0); monochrome true; seed 0 (0–9999).
- `procedural_noise` (Procedural Noise): noise_type 'opensimplex2' (opensimplex2|perlin|cellular|value); frequency 0.01 (0.001–0.1); octaves 4 (1–8); lacunarity 2.0 (1.0–4.0); gain 0.5 (0.0–1.0); domain_warp 0.0 (0.0–100.0); blend_mode 'overlay' (overlay|screen|multiply|add|subtract); intensity 0.3 (0.0–1.0); seed 42 (0–9999).
- `sensor_noise` (Sensor Noise): iso_level 800 (100–12800); shot_noise 0.6 (0.0–1.0); read_noise 0.3 (0.0–1.0); color_noise 0.4 (0.0–1.0); monochrome false; seed 0 (0–9999).
- `aces_tonemap` (ACES Tonemap): curve 'aces_filmic' (aces_filmic|agx|reinhard|hable); exposure 0.0 (-3.0–3.0); intensity 1.0 (0.0–1.0).
- `split_toning` (Split Toning): shadow_hue 30 (0–360); shadow_saturation 0.3 (0.0–1.0); highlight_hue 220 (0–360); highlight_saturation 0.2 (0.0–1.0); balance 0.0 (-1.0–1.0); intensity 0.5 (0.0–1.0).
- `hsl_adjustment` (HSL Adjustment): hue_shift 0.0 (-180–180); saturation 1.0 (0.0–3.0); lightness 1.0 (0.0–3.0); intensity 1.0 (0.0–1.0).
- `brightness_contrast` (Brightness / Contrast): brightness 0.0 (-1.0–1.0); contrast 1.0 (0.0–2.0); intensity 1.0 (0.0–1.0).
- `levels` (Levels): in_black 0.0 (0.0–0.99); in_white 1.0 (0.01–1.0); gamma 1.0 (0.1–9.99); out_black 0.0 (0.0–1.0); out_white 1.0 (0.0–1.0); intensity 1.0 (0.0–1.0).
- `white_balance` (White Balance): temperature 6500 (2000–10000); tint 0 (-150–150); intensity 1.0 (0.0–1.0).
- `vibrance` (Vibrance): vibrance 0.0 (-1.0–1.0); intensity 1.0 (0.0–1.0).
- `blue_noise_dither` (Blue Noise Dither): intensity 0.5 (0.0–1.0); monochrome false.
- `reaction_diffusion` (Reaction-Diffusion): preset 'coral' (coral|maze|spots|stripes|mitosis|custom); feed_rate 0.055 (0.01–0.08); kill_rate 0.062 (0.04–0.07); iterations 500 (100–5000); scale 1.0 (0.25–2.0); blend_mode 'overlay' (overlay|screen|multiply|add); intensity 0.3 (0.0–1.0); seed 42 (0–9999).
- `turing_dither` (Turing Dither): preset 'coral' (coral|maze|spots|stripes|mitosis|custom); feed_rate 0.055 (0.01–0.08); kill_rate 0.062 (0.04–0.07); iterations 370 (100–2000); scale 1.0 (0.25–2.0); color_blend 0.0 (0.0–1.0); binary true; threshold 90 (0–255); intensity 0.1 (0.0–1.0); seed 42 (0–9999).
- `turing_texture` (Turing Texture): preset 'spots' (coral|maze|spots|stripes|mitosis|custom); feed_rate 0.035 (0.01–0.08); kill_rate 0.065 (0.04–0.07); iterations 500 (100–2000); scale 1.0 (0.25–2.0); texture_mode 'emboss' (emboss|bump|grain|overlay|displacement); light_angle 135 (0–359); blend_mode 'overlay' (overlay|soft_light|hard_light); depth 0.5 (0.0–2.0); color_blend 0.8 (0.0–1.0); seed 42 (0–9999).
- `denoise_regrain` (Denoise + Regrain): strength 1.0 (0.0–1.0); denoise_strength 10 (0–40); grain_intensity 0.1 (0.0–0.5); grain_size 1.0 (0.5–3.0); shadow_emphasis 1.3 (0.5–2.5).
- `frequency_separation` (Frequency Separation): cutoff_radius 5.0 (1.0–20.0); low_freq_adjust 0.0 (-1.0–1.0); high_freq_adjust 0.0 (-1.0–2.0); strength 1.0 (0.0–1.0).
- `channel_mixer` (Channel Mixer): preset 'custom' (custom|cross_process|infrared|sepia|cool_shift|warm_shift); rr 1.0, rg 0.0, rb 0.0, gr 0.0, gg 1.0, gb 0.0, br 0.0, bg 0.0, bb 1.0 (each -1.0–2.0); intensity 1.0 (0.0–1.0).
- `gradient_map` (Gradient Map): preset 'duotone' (duotone|fog|deep-fog|sunset-fog|haze|aerial-perspective|underwater|night|color-bands|false-color; expanded server-side); source 'luminance' (luminance|r|g|b|a); gradient {stops: t 0.0 '#0b1a2a' alpha 1.0 to t 1.0 '#e8d5b7' alpha 1.0}; curve 'linear' (linear|exponential|bands); density 2.0 (0.1–8.0); bands 4 (2–16); near 0.0, far 1.0, input_black 0.0, input_white 1.0 (each 0.0–1.0); blend_mode 'soft_light' (normal|screen|multiply|overlay|soft_light); opacity 1.0 (0.0–1.0).

### Tile-stage effects (pre_tile / post_tile)

- `clahe` (Local Contrast (CLAHE)): clip_limit 2.0 (1.0–8.0); grid_size 8 (4|8|16).
- `bilateral_denoise` (Bilateral Denoise): strength 0.5 (0.0–1.0); diameter 9 (5|9|15); sigma_color 50 (10–150).
- `edge_preserve` (Edge-Preserving Smooth): mode 'fast' (fast|quality); sigma_s 60 (10–100); sigma_r 0.4 (0.0–1.0); strength 0.5 (0.0–1.0).
- `guided_filter` (Guided Filter): radius 8 (1–30); epsilon 0.01 (0.001–0.5); strength 0.5 (0.0–1.0).
- `detail_enhance` (Detail Enhance): sigma_s 10 (5–100); sigma_r 0.15 (0.01–0.5); strength 1.0 (0.0–1.0).
- `unsharp_mask` (Unsharp Mask): radius 1.0 (0.1–10.0); amount 0.5 (0.0–3.0); threshold 0 (0–50).
- `kuwahara` (Kuwahara (Painterly)): radius 5 (2–15); sharpness 8.0 (1.0–16.0); strength 0.7 (0.0–1.0).
- `stylization` (Stylization): sigma_s 60 (10–100); sigma_r 0.45 (0.01–1.0); strength 0.7 (0.0–1.0).
- `realesrgan_detail` (Real-ESRGAN Detail): blend 0.5 (0.0–1.0); scale_factor 4 (2|4); model 'realesrgan-x4plus' (realesrgan-x4plus|realesrgan-x4plus-anime|realesr-animevideov3); `enabled` defaults true on this hook.

## What the test showed

Measured with full-res difference, RGB mean shift and fine-noise std in a 500 px front crop, plus `look_at_render`:

- **F1 `gs6wg099` on Klein K3 (70s SF): overdone.** `split_toning` (shadow 190 sat 0.25, highlight 35 sat 0.2, intensity 0.4) + `halation` 0.25 + `film_grain` 0.12 size 1.5, 28 s. Luma 107 → 126, green/blue +25/+21: the combined grade lifted deep space blacks to navy and the picture lost depth, and fine noise fell (12.2 → 11.7), so the grain did not show; the trial did not separate the three effects. Try a weaker shadow tint, around 0.1 or less, or skip it and compare.
- **F2 `0cmzwste` on SD 3.5 T3 (constructivist): good.** `levels` in 0.04–0.96 + `film_grain` 0.08 size 1, 12 s. Firmer poster contrast, print grain (fine noise 3.85 → 4.63, +20%), colour unchanged (mean |d| 5.7). Suits flat graphic and print styles.
- **F3 `33502w8m` on U4 after the Spot keep (Art Nouveau pastel): barely visible.** `vibrance` -0.1 + `film_grain` 0.10 size 2 colour 0, 15 s. Mean |d| 1.4, noise 2.20 → 2.42. On F3, grain at 0.10 and size 2 was subtle. Larger grain or an intensity near 0.2 is a candidate to test. Judge grain at the same close view before and after.
- **F4 `6rra7arv` on Z2 (ukiyo-e): cooled, not warmed.** `white_balance` temperature 5800 + `film_grain` 0.10 size 2, 11 s. Meant to warm toward aged paper; it cooled instead (R -14, B +10). In this app a temperature **below 6500 shifts toward blue**; above 6500 is the direction to try for warmth.
- **S4 `za8dt2wa` (SDXL papercut) was left alone on purpose.** Its paper texture and soft shadows are the finish; grain or grading would fight them.

## When to leave a picture alone

Do not grade a picture just because it is finished, and do not finish every style the same way. A style that already carries its medium (papercut, woodblock, pastel lithograph) can be complete at the tile pass. Grade when the person asked for a look, when the picture wants print contrast or a grain the medium lacks, or when a measured effect is clearly visible in close views. Subtle grain can be hard to see in a reduced view. Judge grain at the same close view before and after, and compare the output with the input before saying it looks better.

See also `post-process` and `hextile.lora360`.
