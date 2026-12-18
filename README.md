# yt-studio-orchestrator (`Ilm Decode` Media Ops Engine)

Governed A-to-Z YouTube automation orchestrator that connects three companion repositories into a policy-safe, cost-capped production pipeline for **Ilm Decode**:

| Repository | Role | Verified GitHub Actions CI |
| :--- | :--- | :--- |
| [`rag-eval-harness`](https://github.com/rm-muzammil/rag-eval-harness) | Editorial QA & citation/abstention quality gate | Run `49113969713` (`✓` 1m0s) |
| [`mcp-sandbox-server`](https://github.com/rm-muzammil/mcp-sandbox-server) | Isolated Python execution, read-only DB analytics, and HMAC `n8n` webhooks | Run `49113992557` (`✓` 46s) |
| [`agent-cra-gateway`](https://github.com/rm-muzammil/agent-cra-gateway) | Scoped HMAC tokens, PII redaction, Redis USD/token budgets, HITL approvals, SHA-256 ledger | Run `49114015146` (`✓` 55s) |

## Core Guardrails

- **Originality & YouTube Policy Gate (`src/yt_studio/compliance/originality.py`):** Blocks uncited claims, unknown chunk IDs, source 5-gram parroting (`> 0.25`), cross-video 3-gram template recycling (`> 0.35`), cliché intros, unlicensed assets, and undisclosed realistic synthetic media before any render or upload runs.
- **Air-Gapped Media Sandbox (`docker/media-sandbox.Dockerfile`, `src/yt_studio/media/`):** Renders original `matplotlib` diagrams, timed `.wav` narration, wrapped `.srt` captions, and `1920x1080` `h264`/`aac` video inside Docker with `--network none`, `--cap-drop ALL`, `--read-only`, UID `65534:65534`, `--memory 768m --memory-swap 768m`, and low-RAM `libx264` tuning (`veryfast`, `-threads 1`, `mbtree=0`).
- **Selective Comment Triage (`src/yt_studio/comments/triage.py`):** Routes comments across `hold_spam`, `escalate_sponsor`, `escalate_correction`, `backlog_idea`, `draft_reply_hitl`, and `skip_noise`. Blocks URLs/domains, engagement bait, daily reply/quota caps, low lexical diversity, and forces randomized 180–900s jitter + HITL sign-off.
- **Multi-Language Handoff (`src/yt_studio/media/localization.py`):** Outputs time-aligned companion `.srt` files (English primary + Urdu track for YouTube Studio **Languages**), private-first `metadata.json`, and a SHA-256-linked `studio_handoff.md`.

## Verified Local Artifacts (Episode `001-quantum-tunneling`)

Rendered sequentially inside `mcp-sandbox-media:latest` (captions burned in via `libass`):

```text
[STREAM]
codec_name=h264
width=1920
height=1080
[/STREAM]
[STREAM]
codec_name=aac
[/STREAM]
[FORMAT]
duration=41.600000
size=551990
[/FORMAT]
