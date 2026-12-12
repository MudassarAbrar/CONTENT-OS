# LinkedIn visual spec (1200 x 1200)

Contents: layouts, grid, type, color, render checks, alt text, failure fallbacks.

## Goals
The image supports the post; it does not repeat it. One idea, readable at about 360 px wide (the thumbnail test), consistent with the brand.

## Canvas and grid
- 1200 x 1200 px, sRGB, PNG master.
- Safe margin 96 px on all sides (8%). Nothing important outside it.
- One focal point. Left-aligned text. Generous whitespace.

## Three layouts (choose by content)
1. **Headline card**: headline (3-9 words) at 72-96 px bold; optional one-line subhead at 36-44 px; brand mark bottom-left at about 28-32 px.
2. **Key point card**: a short statement or a figure from a source (only if the source gives it) as the largest element; a small label for the topic; source name in 24-28 px at the bottom.
3. **Two-point framework**: two labeled blocks side by side or stacked, each with a 3-6 word title and a 6-12 word line. Equal weight.

Total text on the image: about 25 words at most. If the headline needs more, hand it back to the Script Writer to shorten.

## Type
- One font family, two weights. Approved fonts only, with a fallback stack.
- Headline 72-96 px, subhead 36-44 px, minimum text 24 px.
- Line height 1.1-1.25 for headlines. No more than 4 headline lines. No widows (single-word last line).
- Never stretch, outline or shadow type for effect.

## Color and contrast
- Use the brand palette. Background plus one accent.
- Contrast: 4.5:1 or better for normal text, 3:1 or better for large text (24 px bold and above). Compute it; do not guess.
- If text sits on an image or gradient, put a solid or 60%+ opaque overlay behind it.
- Do not rely on color alone to carry meaning.

## Content rules
- No claim on the image that the caption does not support.
- No statistics unless a source ID supports them; credit the source name if used.
- Graphics and abstract shapes by default. No realistic images of real people or events unless the creator supplied them with rights.
- No third-party logos or trademarks without permission.
- If any AI-generated realistic imagery is used, flag it for disclosure because platform policies may require labeling.

## Render checks (automate)
1. File opens; dimensions are exactly 1200 x 1200.
2. Text bounding boxes are inside margins; no clipping or overlap.
3. Contrast computed for each text color against its local background.
4. Downscale to 360 px and verify headline is still legible.
5. File hash recorded after the final render. Any later edit means a new hash and a new approval.

## Alt text
- Describe the message and purpose, not decoration: "Graphic with the headline 'Test yourself, don't just re-read' and two labeled study methods."
- Plain sentence, about 100-150 characters, no "image of". Include the key words that appear on the graphic.

## Failure fallbacks
Renderer fails -> retry with the simplest layout (headline card). Text overflows -> shorten headline, then reduce one size step (not below the minimum). Wrong dimensions -> re-render; never resize a small image up. Never report an asset that was not produced.
