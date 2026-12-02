# Phase 4 preparation log

Each author is a fresh agent that received only its card from `experiments/phase4_irreplaceability/CARDS.md`, filled from `ASSIGNMENTS` in `build.py`. Specs are stored exactly as returned, apart from JSON whitespace.

## Development sample (after freeze v1, commit 0eaf123)

| Author | Language | Preparer model | Tool calls | Duration | Validation retries |
| --- | --- | --- | ---: | ---: | ---: |
| D01 | English | Claude Sonnet | 0 | 45 s | 0 |
| D02 | Polish | Claude Haiku | 0 | 28 s | 0 |
| D03 | English | Claude Opus | 0 | 270 s | 1 |

Generated on 2 December 2026. A pre-check outside the frozen code found no problem, but `study.py build` rejected D03: "D03: 'stack' must be a short nonempty string" (the description was about 245 characters; the limit is 200). That message alone was returned to the same agent. Its corrected reply changed only the `stack` field; every case is unchanged.

Observation, not a change to anything frozen: all three preparers independently chose Python with FastAPI on Uvicorn, so the development sample is less diverse in stack than intended. The protocol fixes language and preparer model, not stack.
