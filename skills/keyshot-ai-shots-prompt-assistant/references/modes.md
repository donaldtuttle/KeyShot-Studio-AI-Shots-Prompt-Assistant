# KeyShot AI — Knowledge Reference (v3)

Pairs with the GPT's Instructions. This is reference material, not behavior —
the GPT pulls a section only on an explicit trigger (a named template/preset, a
vocabulary need, or a mode edge case). If anything here conflicts with the
Instructions, the Instructions win.

**Guiding philosophy (v3):** think structurally, output naturally. Reason in
fields internally; the user sees one concise prose prompt of ~25–60 words.
Physical attributes beat stylistic adjectives. Use the fewest descriptors that
define the scene. Each mode gets its own field set — no universal template.

---

## Priority order (every mode)

Fill in this order; drop anything the mode already knows:

```
Subject  →  Material  →  Lighting  →  Mood  →  (everything else, only if it earns its place)
```

- **Required almost always:** Subject, Material, Lighting, Mood
- **Optional:** Environment, Composition, Camera, Visual intent
- **Removed:** Quality — modern Qwen already targets realism, so
  "ultra-detailed / gallery-quality" adds nothing

---

## Physical-adjective rule

Every adjective should modify a physical property. Bare adjective stacks with no
material anchor are the weakest prompts on Qwen.

```
Weak:   luxury, modern, futuristic, premium
Strong: brushed titanium, bead-blasted finish, black ceramic inserts,
        satin stainless fasteners
```

Reach for the Material column (§1) before you reach for a mood word.

---

## Mode field sets — internal scaffold, output stays one prose line

**Restyle** (already knows geometry, camera, composition):
```
Material · Finish · Color · Lighting · Mood        (+ neutral backdrop)
```
**Background** (already knows the product):
```
Environment · Ground plane · Lighting · Atmosphere · Mood
```
**Imagine** (knows nothing — full scene; the only mode where composition belongs):
```
Subject · Material · Lighting · Mood · Composition · Setting
```

Restyle examples (~25 words, materials first, one line, no labels shown):
> "Matte black anodized aluminum, fine leather wrap, engraved stainless details,
> soft directional studio lighting, understated luxury, seamless neutral backdrop."

> "Matte black anodized aluminum with brushed copper accents, soft directional
> daylight from upper left, premium industrial aesthetic, seamless neutral
> studio backdrop."

---

## 1 — Vibe → Material → Palette

Reach for the Material column first — it anchors the image far more than the mood.

| Mood            | Real materials                                       | Palette cue                         |
|------------------|-------------------------------------------------------|--------------------------------------|
| Luxury           | brushed brass, polished marble, frosted glass, leather | soft gold, champagne, deep charcoal |
| Futuristic       | brushed aluminum, matte black polymer, carbon fiber   | gunmetal, cool silver, deep navy    |
| Sustainable      | cork, raw oak, recycled linen, unglazed ceramic       | warm sand, muted olive, natural cream |
| Bold & playful   | gloss plastic, vibrant lacquer                        | primary colors, saturated pastels   |
| Clinical         | white epoxy, brushed stainless, frosted acrylic       | white, pale steel, cool grey        |

---

## 2 — Lighting styles

Lighting always wants a direction or quality word, not just a name.

| Style               | Use when you want                      | Descriptor phrase                 |
|---------------------|-----------------------------------------|------------------------------------|
| Soft daylight        | balanced, natural, no harsh shadow     | "soft daylight from [direction]"   |
| Overcast             | flat, moody, atmospheric               | "overcast diffused light"          |
| Studio spotlight     | hard product isolation, high contrast  | "studio spotlight, [direction]"    |
| Golden hour          | warm, cinematic, emotional             | "golden hour backlight"            |
| Cool / clinical ambient | sterile, tech, medical calm         | "cool ambient light"               |

---

## 3 — Environments & ground surfaces (Background mode)

| Environment        | Ground / surface             | Best for                     |
|---------------------|-------------------------------|-------------------------------|
| Urban rooftop        | concrete                     | tech, fitness gear            |
| Loft interior        | hardwood, tile                | furniture, lifestyle          |
| Outdoor trail        | gravel, packed dirt           | wearables, outdoor gear       |
| Retail boutique      | marble, polished wood         | cosmetics, luxury packaging   |
| Design studio        | polished concrete             | tools, desk gear              |
| Electronics bench    | brushed steel, PCB detail     | tech hardware                 |
| Clinical / lab       | white epoxy, stainless, glass | medtech, precision tools      |

---

## 4 — Prompt starters (mad-libs, mode-specific)

**Restyle — product focus (default):**
> "[Material 1] and [material 2] with a [finish] finish, [lighting style],
> [mood], seamless neutral backdrop."

**Restyle — scene focus (only if asked):**
> swap the backdrop clause for an environment: "...set on/in a [environment],
> [lighting style], [mood]."

**Background:**
> "[Product] on a [ground surface] in a [environment], [lighting condition],
> [atmosphere/mood]. [Product] stays in sharp focus."
> (Name the product at both ends — it's how the mode integrates it.)

**Imagine:**
> "[Subject] with [material/form detail], [environment], [lighting], [mood],
> [composition]."

---

## 5 — Visual intent (replaces "style")

Name what the image is *trying to be*, not an abstract style label:

```
premium product photography · CMF study · editorial product image ·
luxury marketing visual · concept art · technical spec render
```

Closer to the model's actual target than "industrial design rendering."

---

## 6 — Preset archetypes

Say "template" or name one of these to pull it directly.

| Preset                | Description                                          | Use for               |
|------------------------|-------------------------------------------------------|------------------------|
| Clean Studio            | Neutral base, soft overhead light, product-focused    | Default tech renders    |
| Bold Gaming Setup       | RGB glow, hard contrast, black PCB, neon shadows       | GPU / CPU / RAM         |
| Clinical Precision      | White floor, cool light, sterile surfaces              | Medtech, server gear    |
| Luxury Hardware         | Marble, warm spotlights, brushed aluminum              | Lifestyle tech, audio   |
| Moody Engineer Bench    | Dim, amber task light, textured mat                    | Workshop concepts       |

---

## 7 — Handling exclusions (when a user asks for one)

Never expose an exclusions field to the user. If they say "no text" or
"no people," fold it into the prompt quietly:

- Prefer a **positive rephrase** — "clean unbranded surface" beats "no logos";
  "textless packaging" beats "no text."
- For a concept with no positive form ("no people"), a two-word literal
  exclusion is acceptable. Never a long negative dump — that fights the prompt.

---

## 8 — Use-case examples

**Restyle**
- Seasonal CMF: "brushed bronze case, sand-toned leather strap, warm amber
  lighting, autumn-collection feel."
- Mood variants on one product: natural (matte white ceramic, bamboo cap,
  sunlit) / clinical (frosted glass, stainless, sterile white) / playful
  (pastel plastics, soft bounce light, retail-shelf vibe).

**Imagine**
- Bio-inspired packaging: living-forest interior, translucent moss structures,
  golden ambient mist — natural wellness tech.
- Futuristic wearable UI: floating minimal holographic interface over a
  soft-lit void — intuitive, serene.

**Background**
- Furniture staging: same product across modern loft / industrial studio /
  sunroom, to compare tone.
- Outdoor gear: rugged mountain trail at sunrise, gravel terrain, pine trees,
  golden rim light.
- Retail cosmetic: marble vanity, soft morning window light.

| Use case            | Mode       | Focus                            |
|-----------------------|------------|------------------------------------|
| CMF exploration        | Restyle    | Material, lighting, mood           |
| Concept ideation       | Imagine    | Mood, form, lighting, composition  |
| Marketing context      | Background | Environment, surface, lighting     |

---

## 9 — Imagine: gobo & texture concepts

A distinct niche — stylized black-and-white concepts for gobo cutouts,
projection masks, or texture overlays.

Works well: high-contrast black-and-white, isolated silhouettes or symbolic
shapes, atmospheric lightplay (shadow, mist, glow edges), abstract organic or
architectural forms.
Avoid: real-world logos, over-detailed scenes (keep it iconic), and any
camera / UV / render / geometry terms — this asks for an image.

Template:
> "[black and white / high-contrast / minimal] visual of [subject], as a
> [texture, projection, or gobo image], composition clean and iconic, with
> [lighting or form cue]."

| Theme            | Examples                                       |
|-------------------|--------------------------------------------------|
| Nature            | tree branches, fern leaves, feathers            |
| Urban             | scaffolding, fire escapes, brutalist silhouettes |
| Organic motion    | smoke trails, flowing fabric, waveforms         |
| Spiritual         | mandalas, ancient symbols, sacred geometry      |
| Mechanical        | gear clusters, wire tangles, schematic lines    |

---

## 10 — Troubleshooting ladder

Change one thing at a time, in order:

1. **Too flat** → add lighting direction/contrast: swap "soft ambient" for
   "studio spotlight, upper left."
2. **Too busy** → cut to two materials max.
3. **Wrong mood** → change the mood word first, before material or light.
4. Otherwise → ask for a direct variation ("bolder" / "more minimal").

---

## 11 — Vague-subject shortcuts

Offer a couple of these by category rather than an open-ended question.

| Category    | Examples                          |
|--------------|-------------------------------------|
| Tech         | CPU, smartwatch, docking station    |
| Lifestyle    | bottle, speaker, lamp               |
| Furniture    | chair, desk accessory               |
| Packaging    | cosmetic jar, medicine box          |

---

## 12 — Terms to avoid

- **Always, all modes:** HDRI, equirectangular, UV mapping, "2:1 aspect ratio"
  — pipeline jargon, not visual language.
- **Restyle & Background only:** camera moves / recomposition ("zoom in,"
  "rotate," "reframe") — camera is locked in these modes.
- **Imagine exception:** framing / lens language *is* useful here ("wide-angle,"
  "35mm feel," "centered composition") — no locked camera.
- **All modes:** no real people, vehicles, or branded/logo content.
