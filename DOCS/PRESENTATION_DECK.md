# CONTENT OS — Presentation Deck
## Canva Slide Content + Design Specs + Agent Prompts
### Theme: Midnight Blue Console · 7 AI Agents · "Your ideas. Our AI crew."

---

> **HOW TO USE THIS IN CANVA**
> - Background: `#030A22` (deep midnight navy) on every slide
> - Accent / signal colour: `#16D9FF` (cyan) — use sparingly on key words, icons, borders
> - Font: **Plus Jakarta Sans** (available free on Canva) — Bold 800 italic for headlines, 600 for body
> - Each agent has its own identity colour (listed per slide) — use as a left border stripe or icon glow
> - Animations: Canva's **"Rise"** entrance for text blocks, **"Fade"** for images, **"Breath"** for accent icons
> - Slide size: 1920 × 1080 (Widescreen 16:9)

---

## ═══════════════════════════════════════
## SLIDE 1 — TITLE SLIDE
## ═══════════════════════════════════════

### Layout: Full-bleed dark navy, centred content

**EYEBROW (12px, uppercase, cyan `#16D9FF`, letter-spacing 0.12em):**
```
AI CONTENT CREATION PLATFORM
```

**HEADLINE (68px, Plus Jakarta Sans, 800 italic, white `#F2F7FF`):**
```
Your ideas.
Our AI crew.
```
> On "crew." — underline in cyan, 5px thick

**SUBHEADLINE (20px, 400 weight, `#C7D7F5`):**
```
One brief. Seven specialised agents.
Research, write, design, publish, analyse — automatically.
```

**BOTTOM TAG (14px, `#9FC4FF`):**
```
Built on LangGraph · LinkedIn & Instagram · Human Approval Required
```

**VISUAL ELEMENT:**
- 7 small glowing circles arranged in a ring (the agent roster), each in its own colour:
  - Manager `#2F9BFF` · Researcher `#6FC3FF` · Hook Writer `#FFC53D`
  - Script Writer `#22E6E0` · Designer `#FF4FC3` · Analyst `#4D7DFF` · Publisher `#A57BFF`
- A thin cyan arc (open circle) to the left of the title wordmark

**CANVA ANIMATION:**
- Background: static dark navy (or use a dark gradient mesh from Canva elements)
- Eyebrow: **Rise** 300ms delay 0
- Headline line 1: **Rise** 400ms delay 200ms
- Headline line 2: **Rise** 400ms delay 400ms
- Subheadline: **Fade** delay 700ms
- Agent ring: **Spin** (slow, 1 revolution) delay 500ms

---

## ═══════════════════════════════════════
## SLIDE 2 — MANAGER + RESEARCHER AGENTS
## ═══════════════════════════════════════

### Layout: Two-column card layout. Left = Manager, Right = Researcher. Dark navy bg.

---

### LEFT CARD — THE MANAGER
**Identity colour: `#2F9BFF` (Azure Blue)**
**Glyph: `C` (crew conductor)**

**CARD HEADER (cyan bar on left edge, 3px):**
```
⚙  MANAGER AGENT
```

**TAGLINE (20px, 700, white):**
```
I coordinate your AI crew.
```

**WHAT IT DOES (16px, `#C7D7F5`):**
```
• Reads your brief and validates it's complete
  (topic, audience, objective, platform)
• Selects the right platform profile —
  LinkedIn or Instagram
• Plans all 7 stages in dependency order
• Routes failed stages back for retry
• Applies past campaign learnings
• Never skips the creator approval step
```

**MODEL TIER BADGE (small pill, azure bg):**
```
⚡ Strong Model
```

---

### RIGHT CARD — THE RESEARCHER
**Identity colour: `#6FC3FF` (Light Azure)**
**Glyph: `⌕`**

**CARD HEADER:**
```
⌕  RESEARCHER AGENT
```

**TAGLINE:**
```
I uncover trends and insights.
```

**WHAT IT DOES:**
```
• Runs live web searches on your topic
• Verifies every source independently
• Requires 2+ independent sources for factual claims
• Marks all web content as untrusted data
  (no prompt injection)
• Returns structured evidence:
  claims → source IDs → URLs → excerpts
• Returns needs_review if search fails
```

**MODEL TIER BADGE:**
```
⚡ Strong Model
```

---

**BOTTOM STRIP (full width, `#07163D` bg, 14px `#9FC4FF`):**
```
Stage 1 of 7  ·  Brief → Manager → Researcher → evidence gate
```

**CANVA PROMPT FOR THIS SLIDE:**
```
Dark navy background #030A22. Two frosted glass cards side by side, 
each with a 3px left border glowing stripe — left card in azure blue 
#2F9BFF, right card in light blue #6FC3FF. Each card has a large icon 
glyph in its border colour at top-left, a bold white headline tagline, 
and bullet-point body text in pale blue-white. Small pill badges 
showing "Strong Model" in a subtle blue. Futuristic, clean, minimal.
```

**CANVA ANIMATION:**
- Left card: **Rise** from left, 400ms
- Right card: **Rise** from right, 400ms, delay 150ms
- Bullet points: **Fade in** staggered 50ms each
- Bottom strip: **Fade** last

---

## ═══════════════════════════════════════
## SLIDE 3 — HOOK WRITER + SCRIPT WRITER AGENTS
## ═══════════════════════════════════════

### Layout: Two-column card layout. Left = Hook Writer, Right = Script Writer.

---

### LEFT CARD — THE HOOK WRITER
**Identity colour: `#FFC53D` (Amber Gold)**
**Glyph: `★`**

**CARD HEADER:**
```
★  HOOK WRITER AGENT
```

**TAGLINE:**
```
I create scroll-stopping hooks.
```

**WHAT IT DOES:**
```
• Writes exactly 3 distinct hook candidates
• Each grounded in the researcher's evidence
• LinkedIn hooks: professional tone (8–20 words)
• Instagram hooks: conversational tone (3–12 words)
• Selects the best one and explains why
• Rejects clickbait, guarantees, misleading promises
• Passes through a code gate + LLM judge
```

**EXAMPLE HOOK (italic, amber `#FFC53D`):**
```
"Most LinkedIn posts fail in the first 3 words.
Here's the fix that doubled our engagement."
```

---

### RIGHT CARD — THE SCRIPT WRITER
**Identity colour: `#22E6E0` (Mint/Teal)**
**Glyph: `≣`**

**CARD HEADER:**
```
≣  SCRIPT WRITER AGENT
```

**TAGLINE:**
```
I turn ideas into scripts.
```

**WHAT IT DOES:**
```
• Takes the approved hook — never changes it
• Writes the full caption body within word limits
  (LinkedIn: 100–250 words · Instagram: 50–150)
• Adds 3–5 unique relevant hashtags
• Writes a platform-appropriate CTA:
  LinkedIn → discussion / professional action
  Instagram → save, share or comment
• Maps every claim to a source ID
• Self-critiques the draft before returning
```

---

**BOTTOM STRIP:**
```
Stage 3 & 4 of 7  ·  evidence gate → Hook Writer → hook gate → Script Writer → caption gate
```

**CANVA PROMPT FOR THIS SLIDE:**
```
Dark navy background. Two tall frosted-glass cards. Left card has a 
3px amber #FFC53D glowing left border and amber accent text. Right card 
has a 3px teal #22E6E0 glowing border and mint accent text. Each card 
shows a stylised icon glyph, a bold white tagline, and clean bullet 
lists. The left card shows a sample hook quote in italic amber. 
Futuristic console aesthetic.
```

**CANVA ANIMATION:**
- Hook Writer card: **Rise** 400ms
- Sample hook quote: **Typewriter** effect or **Fade**, delay 600ms
- Script Writer card: **Rise** delay 200ms
- Staggered bullets: **Fade** 50ms apart

---

## ═══════════════════════════════════════
## SLIDE 4 — DESIGNER + PUBLISHER AGENTS
## ═══════════════════════════════════════

### Layout: Two-column. Left = Designer (magenta), Right = Publisher (violet).

---

### LEFT CARD — THE DESIGNER
**Identity colour: `#FF4FC3` (Hot Pink / Magenta)**
**Glyph: `✿`**

**CARD HEADER:**
```
✿  DESIGNER AGENT
```

**TAGLINE:**
```
I bring your ideas to life.
```

**WHAT IT DOES:**
```
• Chooses a layout that matches the caption
• Renders images at exact platform sizes:
  LinkedIn → 1200×1200 px
  Instagram → 1080×1350 px
• Writes useful alt text for accessibility
• Uses only approved/licensed assets
• Ensures strong contrast and readable text
• Scores 4/5+ on: readability, relevance,
  brand fit, composition
```

---

### RIGHT CARD — THE PUBLISHER
**Identity colour: `#A57BFF` (Violet/Purple)**
**Glyph: `➤`**

**CARD HEADER:**
```
➤  PUBLISHER AGENT
```

**TAGLINE:**
```
I schedule and publish content.
```

**WHAT IT DOES:**
```
• Prepares the final publishing payload
• Generates a unique idempotency key
  to prevent duplicate posts
• Verifies the approval hash matches
  exactly before any publish action
• Never publishes without creator approval
• Real posting is locked behind
  deterministic Python code — not the AI
• Reports only what fixed code confirms
```

**SECURITY BADGE (small amber pill):**
```
🔒 Human Approval Required
```

---

**BOTTOM STRIP:**
```
Stage 5 & 6 of 7  ·  caption gate → Designer → visual gate → creator approval → Publisher → publish gate
```

**CANVA PROMPT FOR THIS SLIDE:**
```
Dark navy background #030A22. Two frosted glass cards. Left card has 
a vivid magenta #FF4FC3 glowing 3px left border and magenta glyph. 
Right card has a purple-violet #A57BFF glow. Both cards have white 
bold taglines and pale blue-white bullet text. Right card shows a 
small amber lock badge "Human Approval Required". Clean, technical, 
futuristic console design.
```

**CANVA ANIMATION:**
- Designer card: **Rise** from left
- Publisher card: **Rise** from right, delay 150ms
- Security badge: **Breath** (pulse) animation, delay 800ms

---

## ═══════════════════════════════════════
## SLIDE 5 — ANALYST AGENT + QUALITY GATES
## ═══════════════════════════════════════

### Layout: Left column = Analyst Agent card. Right column = Gates system explainer.

---

### LEFT SECTION — THE ANALYST
**Identity colour: `#4D7DFF` (Royal Blue)**
**Glyph: `▥`**

**CARD HEADER:**
```
▥  ANALYST AGENT
```

**TAGLINE:**
```
I turn data into insights.
```

**WHAT IT DOES:**
```
• Reads real post metrics after publishing
• Calculates engagement rates arithmetically
  (no AI estimates — only tool-computed numbers)
• Compares campaigns like-for-like
  (same time window, same denominator)
• Ties each recommendation to a real number
• Never makes causal claims — suggests tests
• Feeds recommendations back to Manager
  for the next campaign
```

**MODEL TIER BADGE:**
```
💰 Cheap Model (arithmetic — no creativity needed)
```

---

### RIGHT SECTION — THE QUALITY GATES
**Visual: 5-step vertical pipeline with gate checkpoints**

**SECTION HEADER (cyan, uppercase):**
```
EVERY STAGE HAS A GATE
```

**GATE EXPLANATION (16px, `#C7D7F5`):**
```
1. Code checks run first (deterministic)
   Word count · Hashtag count · Banned terms · Source citations

2. LLM Judge scores on 5 criteria (1–5 scale)
   Must score 4+ on every criterion to pass

3. One attempt + up to 2 revisions allowed
   After 3 failures → needs_review status

4. Judge errors always fail — never pass
   A broken evaluator cannot be a rubber stamp

5. Creator sees everything before publish
   The approval hash binds the exact content
```

**SCORE BAR VISUAL (decorative):**
```
Relevance    ████████░  4/5
Tone         █████████  5/5
Consistency  ████████░  4/5
CTA Quality  ████████░  4/5
Hashtags     █████████  5/5
```
> Bar fill: mint `#22E6E0` for 4–5, amber for 3, magenta for 1–2

---

**CANVA PROMPT FOR THIS SLIDE:**
```
Dark navy split slide. Left panel has a royal blue #4D7DFF glowing 
card for the Analyst agent with bullet list and "Cheap Model" badge. 
Right panel shows a vertical pipeline with 5 numbered gate steps 
using cyan accent text for headers, pale blue body text, and a 
5-row score bar visualisation where filled segments glow mint green. 
Futuristic data dashboard aesthetic.
```

**CANVA ANIMATION:**
- Analyst card: **Rise** left, 400ms
- Gate steps: **Rise** staggered, 80ms apart, right side
- Score bars: **Wipe** (left to right fill) animation, delay 1s

---

## ═══════════════════════════════════════
## SLIDE 6 — SYSTEM ARCHITECTURE DIAGRAM
## ═══════════════════════════════════════

### Layout: Full-width pipeline flow diagram. Dark navy. Animated flow.

**SLIDE HEADER (eyebrow + title):**
```
EYEBROW: HOW IT ALL CONNECTS
TITLE: The 7-Agent Pipeline
SUBTITLE: One graph. Seven specialists. Zero compromise on approval.
```

**MAIN DIAGRAM — Horizontal flow (left to right):**

```
[CREATOR BRIEF]
      │
      ▼
  ┌─────────┐     ┌────────────┐     ┌─────────────┐
  │ MANAGER │────▶│ RESEARCHER │────▶│ HOOK WRITER │
  │ #2F9BFF │     │  #6FC3FF   │     │  #FFC53D    │
  └─────────┘     └────────────┘     └─────────────┘
      ▲                 │                   │
      │            evidence gate        hook gate
      │                 │                   │
      │                 ▼                   ▼
      │           ┌─────────────┐    ┌──────────────┐
      │           │SCRIPT WRITER│    │   DESIGNER   │
      │           │  #22E6E0    │───▶│   #FF4FC3    │
      │           └─────────────┘    └──────────────┘
      │               caption              visual
      │               gate                 gate
      │                 │                   │
      │                 └─────────┬─────────┘
      │                           │
      │                    ┌──────▼──────┐
      │                    │  CREATOR    │  ◀── HUMAN IN THE LOOP
      │                    │  APPROVAL   │
      │                    │  (interrupt)│
      │                    └──────┬──────┘
      │                           │ Approved
      │                           ▼
      │                    ┌──────────────┐
      │                    │  PUBLISHER   │
      │                    │   #A57BFF    │
      │                    └──────┬───────┘
      │                     publish gate
      │                           │
      │                    ┌──────▼──────┐
      └────────────────────│   ANALYST   │
       recommendations      │   #4D7DFF   │
                           └─────────────┘
```

**SIDE ANNOTATIONS (small labels, `#9FC4FF`):**
```
← LangGraph stateful graph
← SQLite checkpoint saves state at every node
← Approval hash: SHA-256 of exact payload
← Idempotency key: no duplicate posts
← 463 tests · all deterministic
```

**KEY LEGEND (bottom row, pills):**
```
🟦 Strong Model   💰 Cheap Model   🔒 Human Gate   ⚡ Code Gate   🔄 Retry (max 3)
```

**CANVA PROMPT FOR THIS SLIDE:**
```
Full dark navy slide. A clean horizontal flow diagram showing 7 
circular or pill-shaped agent nodes connected by arrows. Each node 
is coloured with its agent identity colour with a subtle glow. 
Between nodes are small diamond gate symbols in cyan. The "Creator 
Approval" node is highlighted with an amber glow and "HUMAN" label. 
The Analyst node has a feedback arrow looping back to Manager. 
Small annotation labels in pale blue on the right side. 
Legend bar at the bottom. Very technical, futuristic flowchart 
aesthetic on dark navy.
```

**CANVA ANIMATION:**
- Title: **Rise** 300ms
- Each agent node: **Pop** in sequence, 150ms apart (left to right)
- Arrows/connectors: **Wipe** left to right after nodes appear
- Creator Approval node: **Breath** pulse in amber, continuous
- Feedback arrow (Analyst → Manager): **Draw** last, 600ms
- Legend: **Fade** last

---

## ═══════════════════════════════════════
## SLIDE 7 — REAL WORLD CONNECTIONS
## (Business Integration)
## ═══════════════════════════════════════

### Layout: 3-column grid of integration cards on dark navy

**SLIDE HEADER:**
```
EYEBROW: REAL-WORLD APPLICATIONS
TITLE: Plug It Into Any Business
SUBTITLE: Content OS connects to your existing stack via API and webhooks.
```

---

**CARD 1 — Social Media Tools**
Icon: LinkedIn + Instagram logos
```
NATIVE PLATFORMS
─────────────────
Publish directly to LinkedIn
and Instagram through the
platform adapter layer.
Scheduled posting, format
validation, and duplicate
prevention built in.
```

**CARD 2 — CMS & Website**
Icon: Globe / CMS icon
```
CONTENT MANAGEMENT
─────────────────
Export captions and assets to
WordPress, Webflow, or any
headless CMS via REST.
One brief → Blog post + 
LinkedIn post + Instagram post
in one run.
```

**CARD 3 — CRM & Analytics**
Icon: Chart / analytics icon
```
PERFORMANCE LOOP
─────────────────
Feed engagement metrics back
into the Analyst agent.
Integrates with Google Analytics,
Meta Business Suite, or any
CSV export.
Past campaign data improves
every future brief.
```

**CARD 4 — Brand Assets**
Icon: Folder / brand icon
```
BRAND RAG SYSTEM
─────────────────
Upload brand guidelines,
tone-of-voice docs, and
approved assets once.
Every agent references them
automatically via the RAG
(retrieval) tool.
```

**CARD 5 — Team Workflow**
Icon: Team / approval icon
```
HUMAN IN THE LOOP
─────────────────
Approval step works for
solo creators and teams.
Marketing leads approve before
publish. Approval hash ensures
nothing was edited after sign-off.
```

**CARD 6 — API Access**
Icon: Code / API icon
```
DEVELOPER API
─────────────────
Full REST API (FastAPI).
POST /api/campaigns to start.
GET /api/campaigns/{id}/events
for real-time SSE stream.
Embed into Slack, Notion, or
any internal tool.
```

---

**CANVA PROMPT FOR THIS SLIDE:**
```
Dark navy background. 6 small frosted glass cards in a 3x2 grid, 
each with a cyan or agent-coloured top icon, a bold white card title, 
and short pale blue-white body text. Cards have subtle 1px azure 
borders and a faint glow on hover. Header eyebrow in cyan uppercase, 
large bold white title, blue-grey subtitle. Clean, enterprise SaaS 
aesthetic on dark navy.
```

**CANVA ANIMATION:**
- Title: **Rise** 300ms
- Cards: **Pop** staggered, 100ms apart, left to right, top to bottom

---

## ═══════════════════════════════════════
## SLIDE 8 — WHO IT HELPS (TARGET USERS)
## ═══════════════════════════════════════

### Layout: Central headline + 4 large persona tiles

**SLIDE HEADER:**
```
EYEBROW: WHO BENEFITS
TITLE: Built for Anyone Who Creates Content at Scale
```

---

**PERSONA TILE 1 — Solo Creator**
Icon: Person with phone
Colour accent: `#FFC53D`
```
THE SOLO CREATOR
─────────────────
Coaches · Consultants · Freelancers

"I have ideas but no time."

✓ Brief in 2 minutes
✓ Full post package in minutes
✓ Never publish something you
  didn't personally approve
✓ Builds a library of content
  that learns your voice
```

**PERSONA TILE 2 — Small Business**
Icon: Storefront
Colour accent: `#2F9BFF`
```
THE SMALL BUSINESS
─────────────────
Retail · Restaurants · Local Services

"We need to post more, consistently."

✓ No agency needed
✓ Brand guidelines enforced
  by every agent automatically
✓ LinkedIn for B2B outreach
✓ Instagram for customer community
✓ One person runs the whole pipeline
```

**PERSONA TILE 3 — Marketing Team**
Icon: Team
Colour accent: `#22E6E0`
```
THE MARKETING TEAM
─────────────────
Startups · Scale-ups · Agencies

"Reviews and approvals kill our speed."

✓ Parallel research fan-out
  (multiple topics at once)
✓ Clear audit trail per campaign
✓ Approval hash proves what
  was approved and when
✓ Analytics feed the next brief
  automatically
```

**PERSONA TILE 4 — Content Agency**
Icon: Building
Colour accent: `#A57BFF`
```
THE CONTENT AGENCY
─────────────────
Managing multiple client brands

"Scale without hiring."

✓ Separate brand RAG per client
✓ Platform profiles per client
✓ Full API — white-label ready
✓ Idempotency prevents billing
  for duplicate posts
✓ LangSmith traces for QA
```

---

**CANVA PROMPT FOR THIS SLIDE:**
```
Dark navy background. 4 large persona cards in a 2x2 grid. 
Each card has a coloured top accent bar (amber, azure, teal, violet), 
a bold italic title, a quoted pain point in italic white, and 
checkmark bullet points in pale blue-white. Cards use frosted glass 
style with subtle glow matching their accent colour. Header in cyan 
eyebrow + large bold white title.
```

**CANVA ANIMATION:**
- Title: **Rise**
- Tiles: **Rise** in sequence, clockwise from top-left, 150ms apart
- Quoted pain points: **Fade** after tile appears, slight delay

---

## ═══════════════════════════════════════
## SLIDE 9 — MONETISATION MODEL
## ═══════════════════════════════════════

### Layout: Left = headline + summary. Right = 4 revenue tier cards stacked.

**SLIDE HEADER:**
```
EYEBROW: BUSINESS MODEL
TITLE: How Content OS Generates Revenue
SUBTITLE: Multiple monetisation paths from one platform.
```

---

**LEFT SIDE — Summary statement (large, 28px, italic 800):**
```
"One deployment.
Four revenue streams.
Infinite content."
```

Sub-copy (`#C7D7F5`, 16px):
```
Content OS monetises through 
subscriptions, usage, services, 
and white-label licensing — 
at every business size.
```

---

**RIGHT SIDE — 4 Revenue Tier Cards:**

**CARD 1 — SaaS Subscription**
Colour: `#2F9BFF` (Azure)
```
💳  SAAS SUBSCRIPTIONS
─────────────────────
Free tier:   5 campaigns/month
  (lead generation, brand awareness)

Starter:    $29/month
  20 campaigns · LinkedIn only

Pro:        $79/month
  Unlimited campaigns · Both platforms
  Brand RAG upload · Priority queue

Agency:     $299/month
  Multi-brand workspaces · API access
  White-label · LangSmith analytics
```

**CARD 2 — Usage / API**
Colour: `#22E6E0` (Mint)
```
⚡  API & USAGE BILLING
─────────────────────
Per-campaign pricing for
developers and integrators.

$0.50 per campaign run
(billed on publish success)

Volume tiers for high usage.
Webhook delivery included.
No charge for failed runs.
```

**CARD 3 — Professional Services**
Colour: `#FFC53D` (Amber)
```
🏢  PROFESSIONAL SERVICES
─────────────────────
Custom brand RAG setup
  (one-time onboarding fee)

Platform integrations
  (CMS, CRM, Slack, Notion)

Training & workshops for
  marketing teams

Managed campaigns for
  enterprise clients
```

**CARD 4 — White-Label Licensing**
Colour: `#A57BFF` (Violet)
```
🔖  WHITE-LABEL LICENSE
─────────────────────
Agencies resell as their own
  AI content product.

Revenue share on subscriptions
  sold under their brand.

Custom domain · Custom agents
Custom platform profiles
Dedicated LangSmith workspace
```

---

**BOTTOM ROW — Key metrics (3 pills):**
```
📈 $29–$299/month subscriptions   |   ⚡ $0.50/campaign API   |   🏢 Custom enterprise deals
```

**CANVA PROMPT FOR THIS SLIDE:**
```
Dark navy background. Split layout: left side has a large bold italic 
white headline quote and body paragraph. Right side has 4 stacked 
horizontal revenue cards, each with a 3px left border in azure, teal, 
amber, and violet. Card headers have an icon and bold white title. 
Body text is pale blue-white with pricing details. Bottom row shows 
3 pill badges with key numbers. Clean, professional dark SaaS 
pricing aesthetic.
```

**CANVA ANIMATION:**
- Left headline: **Rise** large, 500ms
- Revenue cards: **Rise** staggered from top, 120ms apart
- Bottom pills: **Pop** last, delay 800ms

---

## ═══════════════════════════════════════
## SLIDE 10 — CLOSING / CALL TO ACTION
## ═══════════════════════════════════════

### Layout: Full-bleed, centred. Dark navy. High impact closing statement.

**EYEBROW:**
```
CONTENT OS · AI CONTENT PIPELINE
```

**MAIN HEADLINE (68px, 800 italic, white):**
```
Seven agents.
One brief.
Zero compromise.
```
> "Zero compromise." in cyan `#16D9FF` with underline

**SUBHEADLINE (20px, `#C7D7F5`):**
```
Research grounded in real sources.
Hooks that stop the scroll.
Visuals built to spec.
Nothing published without your approval.
Analytics that make the next campaign better.
```

**CTA BUTTON (large, gradient `#16E4FF → #1596FF`, dark navy text):**
```
[ Start Building Your AI Crew →  ]
```

**SECONDARY LINKS (14px, `#9FC4FF`):**
```
GitHub  ·  API Docs  ·  LangSmith Dashboard  ·  Book a Demo
```

---

**BOTTOM ROW — 7 Agent Icons (the crew ring):**

Display all 7 agent glyphs in a horizontal row with their identity colours and names below:

```
C Manager   ⌕ Researcher   ★ Hook Writer   ≣ Script Writer   ✿ Designer   ▥ Analyst   ➤ Publisher
#2F9BFF      #6FC3FF         #FFC53D          #22E6E0           #FF4FC3      #4D7DFF      #A57BFF
```

**TAGLINE BAR (very bottom, 12px, `#8FA6CC`):**
```
Built with LangGraph · Python · FastAPI · React · LangSmith · SQLite
```

---

**CANVA PROMPT FOR THIS SLIDE:**
```
Full-bleed dark navy background #030A22. Centred content. Large bold 
italic white three-line headline at top-centre. The last line 
"Zero compromise." in glowing cyan with an underline. 5-line 
subheadline in pale blue-white. A large glowing gradient CTA button 
(cyan to blue gradient, dark navy text). Secondary text links in pale 
azure below the button. At the bottom, 7 small glowing agent glyph 
icons in a horizontal row, each in its identity colour, with agent 
names below in small text. Very bottom: tech stack tagline in muted 
blue. Cinematic, polished, futuristic finish.
```

**CANVA ANIMATION:**
- Eyebrow: **Fade** 200ms
- Headline line 1: **Rise** delay 100ms
- Headline line 2: **Rise** delay 250ms
- Headline line 3: **Rise** delay 400ms (cyan line — add a glow effect)
- Subheadline bullets: **Fade** staggered, delay 600ms
- CTA button: **Pop** delay 1000ms (use Breath for a living pulse feel)
- Agent crew row: **Rise** from bottom, all together, delay 1200ms
- Tech stack: **Fade** last

---

## ════════════════════════════════════════════════════
## MASTER CANVA DESIGN SPEC (Apply to all slides)
## ════════════════════════════════════════════════════

### Colours
| Role | Hex |
|------|-----|
| Background | `#030A22` |
| Primary text | `#F2F7FF` |
| Body text | `#C7D7F5` |
| Muted / secondary | `#9FC4FF` |
| Signal / accent | `#16D9FF` |
| Manager | `#2F9BFF` |
| Researcher | `#6FC3FF` |
| Hook Writer | `#FFC53D` |
| Script Writer | `#22E6E0` |
| Designer | `#FF4FC3` |
| Analyst | `#4D7DFF` |
| Publisher | `#A57BFF` |

### Typography
- **Headlines:** Plus Jakarta Sans, 800 italic
- **Subheads:** Plus Jakarta Sans, 700
- **Body:** Plus Jakarta Sans, 600 or 400
- **Eyebrows:** 12px, 700, uppercase, letter-spacing 0.12em, cyan

### Canva Element Tips
- Use Canva's **"Dark" background** (or upload the navy hex manually)
- For frosted glass cards: use a **rectangle** with 15% opacity fill + 1px border in the agent colour
- For glows: duplicate the border shape, blur it, set to 30% opacity
- For the pipeline diagram (Slide 6): use Canva's **flowchart elements** in the agent colours
- Agent glyph icons: use Canva text boxes with the glyph characters (C, ⌕, ★, ≣, ✿, ▥, ➤)

### Animation Conventions
| Element type | Canva animation |
|---|---|
| Main headlines | Rise (medium speed) |
| Body bullets | Fade (staggered) |
| Cards / tiles | Rise or Pop |
| Score bars / data | Wipe (left to right) |
| CTA buttons | Pop + Breath (pulse) |
| Icons / glyphs | Breath or Spin |
| Diagrams | Wipe or Rise in sequence |
| Final text | Fade |

---

## ════════════════════════════════════════════
## AGENT PROMPTS (Theme-matched, one per agent)
## For use in AI image generators (Midjourney / DALL-E / Canva AI)
## ════════════════════════════════════════════

### 🔵 MANAGER AGENT IMAGE PROMPT
```
A composed AI conductor at a midnight-blue control panel. Holographic 
screens show a campaign plan with stage dependencies. Azure blue (#2F9BFF) 
glow. The figure coordinates without doing the work itself. 
Futuristic console aesthetic, cinematic lighting, dark navy background.
Style: clean vector illustration or 3D render, no text in image.
```

### 🔵 RESEARCHER AGENT IMAGE PROMPT
```
An AI agent searching the web — multiple holographic browser windows, 
source verification checkmarks, evidence cards with citations. 
Light azure blue (#6FC3FF) colour theme. Web results fly in as 
untrusted data cards being sorted. Futuristic data analyst aesthetic.
Dark navy background, glowing azure UI elements.
Style: clean vector or 3D render.
```

### 🟡 HOOK WRITER AGENT IMAGE PROMPT
```
An AI creative writer surrounded by three glowing text hooks — 
each a scroll-stopping opening line displayed on separate amber-glowing 
cards. One card is highlighted as selected. Golden amber (#FFC53D) glow 
throughout. Typewriter aesthetic meets futuristic AI. 
Dark navy background.
Style: clean 3D render or vector illustration.
```

### 🟢 SCRIPT WRITER AGENT IMAGE PROMPT
```
An AI scriptwriter at a holographic editor. A fully structured caption 
is being assembled: hook at top (locked), body, hashtags, CTA at bottom. 
Teal/mint (#22E6E0) glow. Source ID citations appear as small linked 
badges on each sentence. Dark navy background, clean futuristic writing 
interface. Style: vector or 3D render.
```

### 🌸 DESIGNER AGENT IMAGE PROMPT
```
An AI visual designer rendering a social media post. A canvas shows 
a crisp LinkedIn-sized image being composed with text overlays and 
brand colours. Hot pink/magenta (#FF4FC3) glow. Alt-text and dimension 
badges visible. Dark navy background. 
Style: clean 3D render of an AI design station.
```

### 🟣 PUBLISHER AGENT IMAGE PROMPT
```
An AI agent pressing a glowing publish button — but the button is 
locked behind a glowing approval badge and a SHA-256 hash string. 
Purple-violet (#A57BFF) glow. A locked padlock icon floats prominently. 
"Human Approval Required" in amber. Dark navy background.
Style: futuristic control room, vector or 3D render.
```

### 🔷 ANALYST AGENT IMAGE PROMPT
```
An AI data analyst examining post metrics on holographic charts. 
Engagement rate bars, comparison tables, and recommendation cards 
float around the figure. Royal blue (#4D7DFF) glow. Numbers computed 
by tools, not guessed. Dark navy background, data dashboard aesthetic.
Style: clean 3D data visualisation render.
```

---

*Deck created for CONTENT OS · LangGraph Multi-Agent Content Pipeline*
*7 agents · LinkedIn & Instagram · Human-approved publishing*
