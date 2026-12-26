# KeyShot Studio AI Shots Prompt Assistant

[![skills.sh](https://skills.sh/b/donaldtuttle/KeyShot-Studio-AI-Shots-Prompt-Assistant)](https://skills.sh/donaldtuttle/keyshot-studio-ai-shots-prompt-assistant)
[![skills.sh — Install](https://img.shields.io/badge/skills.sh-Install-222222)](#install-with-skillssh)

Turn a product brief into concise English text to paste into KeyShot AI Shots. Version 3 uses a single prose prompt by default. It works without credentials and has no live connection to your scene.

## Try it

> Restyle my speaker with a satin charcoal shell and brushed aluminum controls. Keep the lighting soft.

A sample prompt:

> Satin charcoal speaker with brushed aluminum controls, soft daylight from the upper left, neutral seamless studio backdrop, quiet industrial character.

Product Restyle keeps the backdrop neutral and offers a separate scene option. Copy only the prompt into KeyShot.

| Mode | What to ask for |
| --- | --- |
| Restyle | Explore finishes and lighting. Request a styled scene to include an environment. |
| Background | Place the existing product on a surface in a new setting. |
| Imagine | Describe a full concept, composition, texture or gobo. |
| Edit | Describe a small global change or the content of a masked region. Upscale needs no text. |

## Install with skills.sh

Run this from your agent project directory:

```sh
npx skills add https://github.com/donaldtuttle/KeyShot-Studio-AI-Shots-Prompt-Assistant/tree/main/skills/keyshot-ai-shots-prompt-assistant --skill keyshot-ai-shots-prompt-assistant
```

## Build from one source

Edit [SKILL.md](skills/keyshot-ai-shots-prompt-assistant/SKILL.md) for behavior and package metadata. The [v3 reference](skills/keyshot-ai-shots-prompt-assistant/references/modes.md) supplies presets, vocabulary and examples on demand. Earlier root-level GPT guides and CustomConfig are historical v2 materials and excluded from builds.

With Python 3.10 or later, run these commands from the repository root. On Windows you can use `py -3` in place of `python`.

```sh
python test_build.py
python build.py
python build.py --verify
```

Choose one ZIP from `dist/` per host. The standalone ZIP contains the named skill folder. The OpenAI plugin uses a root manifest for ChatGPT and Codex. For Claude Code, extract the Claude ZIP and use `claude --plugin-dir <extracted-folder>`. SHA256SUMS lists the current packages. The build runs locally and does not publish, install or update any plugin.

Tests check archive contents, metadata, instruction coverage and repeatability. They do not measure generated prompt quality or rendered images.
