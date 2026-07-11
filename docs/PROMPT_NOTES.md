# LLM cleanup — live tuning notes

Measured on the dev machine (Quadro P600 4GB, Ollama, 2026-07-11), model `gemma3:4b`.

## The latency lesson (important)

The cleanup prompt carries ~1,000 tokens of system prompt + few-shot examples.
Ollama caches the evaluated prompt prefix per loaded model, so:

- **Cold** (model not loaded or prefix not cached): 40–200 s for one call. Useless.
- **Warm** (prefix cached): **mean 1.6 s, max 2.8 s** per call.

Therefore `llm.warmup()` sends the FULL few-shot prefix (not a bare "hi") at daemon
start, and any timed-out `cleanup()` call triggers a background re-warm. The 4 GB GPU
fits only one Ollama model: if another app loads a different model, the first
dictation after eviction falls back to the raw transcript (by design) and re-warms.

## Test suite results (gemma3:4b, warm)

| Utterance (raw) | Output | Verdict |
|---|---|---|
| um so basically I think we should uh push the release to like next Friday | Basically, I think we should push the release to next Friday. | pass |
| can you meet at 2 actually no let's do 3 30 | Let’s do 3:30. | partial — correction applied but dropped the "can you meet" framing |
| hey Maria comma the build is fixed now exclamation point | Hey Maria, the build is fixed now! | pass |
| we need to do three things first update the docs second tag the release and third announce it | numbered 3-item list | pass |
| did you already deploy the new version to staging | Did you already deploy the new version to staging? | pass (question preserved, not answered) |
| este bueno quería decirte que o sea el servidor ya está funcionando de nuevo | El servidor ya está funcionando de nuevo. | pass (stayed Spanish) |
| send the invoice to John digo a Juan por favor | Send the invoice to Juan por favor. | pass (code-switched backtrack; fixed by adding a few-shot pair) |
| The meeting is confirmed for Monday at 10am. | unchanged | pass |
| so um yeah the tests are passing you know but like the linter is still complaining | The tests are passing, you know but like the linter is still complaining. | partial — mid-sentence fillers leaked |
| remind me to buy milk period also eggs new line and maybe bread | Remind me to buy milk. Also eggs\nand maybe bread. | pass (fixed by adding a few-shot pair) |

8/10 pass, 2 partial. Score improved from ~0/10 usable (all timeouts) purely via the
warmup fix, and 2 quality failures were fixed with targeted few-shot pairs
(code-switched "digo" correction, "new line").

## Tips for changing the prompt

- Every few-shot pair costs prompt tokens exactly once per model load (prefix cache),
  so adding examples is cheap at runtime but slows the initial warmup slightly.
- Add a few-shot pair for any repeated failure mode rather than more rules — the
  4B model imitates examples much better than it follows instructions.
- Keep `temperature` at 0.2; higher makes it paraphrase.
- Larger models (qwen2.5:7b, llama3.1:8b) are noticeably slower on this GPU and were
  not needed for pass-level quality; revisit on better hardware.
