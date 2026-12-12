# Instagram visual spec (1080 x 1350)

Contents: goals, canvas and safe zones, layouts, type, color, export, alt text, render checks, fallbacks.

## Goals
The image carries one idea and is understood in about two seconds on a phone. The caption adds detail. Everything must stay consistent with the brand.

## Canvas
- 1080 x 1350 px (4:5), sRGB.
- Keep a PNG master for editing.
- **The publish file is a JPEG** (quality about 88-92), under 8 MB. Instagram's API rejects PNG. Hash the JPEG you will publish.
- Aspect ratio must stay between 4:5 and 1.91:1 for API publishing. Do not use 3:4.

## Safe zones
- The profile grid shows a 3:4 center crop (about 1013 x 1350). Keep all headline text and key elements inside the central 1013 px width (at least about 34 px from each side) so nothing is cut in the grid.
- Margin 80 px on all sides for text.
- Leave visual breathing space; one focal point.

## Layouts
1. **Headline card**: large headline (3-8 words), 84-120 px bold, centered or left-aligned; small supporting line 40-48 px; handle or brand mark 30-36 px.
2. **Tip card**: a number or label plus one short tip; large number as the focal point; small topic tag.
3. **Swap card**: two stacked blocks, "Instead of" and "Try", each with 3-6 words, clear contrast between them.
4. **Quote or key point card**: the statement is the image; only source-backed text.

Total text on the image: about 20 words at most.

## Type
- One family, two weights. Approved fonts with fallbacks.
- Minimum text size 36 px (phones shrink the image). Prefer 60 px or more for anything important.
- Line height 1.1-1.2; no widows; maximum 4 headline lines.

## Color
- Brand palette; a bold background with a high-contrast headline works well on a feed.
- Contrast 4.5:1 or better for normal text, 3:1 or better for large text. Compute it.
- Overlay (60%+ opacity) behind text on any image.
- Do not use color alone to convey meaning.

## Content rules
- Headline must agree with the hook and caption and add no unsupported claim.
- Numbers only if a source gives them.
- Abstract graphics and illustration by default; no realistic images of real people or events without supplied rights; no third-party logos.
- If realistic AI-generated imagery is used, flag for disclosure.

## Alt text
- Plain sentence, about 100-200 characters (the platform allows far more but short is better), no "image of".
- Describe the message and what is shown: "Study tip card with the headline 'Quiz yourself before you re-read' on a dark blue background."
- Include the key words on the graphic.

## Render checks (automate)
1. PNG master opens, exactly 1080 x 1350.
2. All text boxes inside margins and inside the central 1013 px.
3. No overlap or clipping; contrast computed.
4. Downscale to about 360 px wide; headline still readable.
5. Export JPEG, verify it decodes, is sRGB, under 8 MB, ratio within 4:5 to 1.91:1.
6. Record the hash of the JPEG after the final export.

## Fallbacks
Render fails -> simplest layout. Text overflows -> shorten the headline, then step the size down once (not below the minimum). Wrong size -> re-render, never upscale. If generating a background with an image model, draw all text in the renderer, not in the model. Never report an asset that was not produced.
