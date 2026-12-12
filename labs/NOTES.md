# LAB NOTES — the agent loop in plain language

These notes explain `labs/agent_loop.py` and the ideas behind it, in the words I
would use in a viva. No framework is used: the core loop is short plain Python
plus one HTTP call; the rest of the file is tools, validation and demos.

---

## 1. What the file actually does

```
history = [system prompt, user request]

repeat up to MAX_STEPS:
    PERCEIVE  look at the full history we are about to resend
    REASON    POST it to the model, get back either text or tool calls
    ACT       run each requested tool, after checking its name and arguments
    OBSERVE   append the tool result (or the tool error) to the history
    if the model sent no tool calls -> that is the final answer, stop
if the budget runs out -> stop with reason "max_steps"
```

The model proposes; the harness disposes. The model never runs code itself. It
only emits a JSON request such as
`{"name": "get_weather", "arguments": "{\"city\": \"Berlin\"}"}`, and this file
decides whether that call is allowed and what to do with the result.

Two tools are registered:

| Tool | What it proves | Failure path |
|---|---|---|
| `get_weather(city)` | a real live value (Open-Meteo, no key) | unknown city, network error, empty input |
| `count_words(text)` | a pure function with a deterministic answer | empty text, wrong argument type |

`get_weather` does **not** contain a weather table. If the network or the
geocoder fails, the tool raises `ToolError` and the model receives
`{"ok": false, "error": ...}`. That is deliberate: the system is not allowed to
invent a live value.

### The three demonstrations

| Demo | What the scripted model does | What it proves |
|---|---|---|
| `tool_call` | calls `count_words`, then answers using the result | a tool call completes the perceive→reason→act→observe cycle |
| `tool_error` | calls a tool that does not exist, then omits a required argument | errors become observations, not crashes, and are reported back |
| `max_steps` | keeps calling the same tool forever | the harness stops at `MAX_STEPS`, and does not execute calls after the budget is gone |

The scripted model is only a stand-in for the network. `--live` swaps in
`OpenRouterChat`, which sends exactly the same messages and tools to
`POST https://openrouter.ai/api/v1/chat/completions`. The loop code does not
change.

---

## 2. Tokens

A **token** is the unit a language model reads and writes. It is roughly a
piece of a word: common words are one token, rare words split into several,
punctuation and spaces count too. A useful rough rule for English is about
4 characters or ¾ of a word per token; non-English text and code often use
more tokens per word.

Why it matters:

- **Cost** is charged per input token and per output token, usually at
  different rates.
- **Limits** are measured in tokens, not words or characters.
- **Latency** grows with the number of tokens the model must read.

In this lab every turn resends the entire history. Turn 3 is not charged for
turn 3 alone; it is charged for the system prompt, the user request, both
earlier assistant messages and both tool results. This is why long agent runs
get more expensive per step, and why production systems summarise or trim
history.

---

## 3. Stochastic output

A language model does not look up one stored answer. At each position it
produces a probability distribution over possible next tokens and then
**samples** from it. Two runs of the same prompt can therefore differ.

- `temperature` controls how flat or peaked that distribution is. `0` makes
  sampling almost greedy (very repeatable), higher values make it more varied.
- Even at `temperature=0`, providers can differ run to run because of batching,
  hardware, model updates, or a different routing of the same model ID.
- Free models can also be rate-limited, queued, or silently swapped.

Consequences for this project:

- Tests must not assert on free-form model text. They assert on **structure**
  (did a tool call happen? was the error reported?) and use a scripted fake.
- Creative output (hooks, scripts) is allowed to vary; that is the point.
- Anything that must be exact (word counts, hashtag uniqueness, approval
  hashes) is computed in code, never by the model.
- Gates exist partly because "usually right" is not "always right".

---

## 4. Context window

The **context window** is the maximum number of tokens the model can consider
in one call: system prompt + all messages + all tool results + the reply it is
about to write. It is a hard ceiling, not a suggestion.

What happens near the ceiling depends on the provider: an error, silent
truncation of the oldest messages, or degraded attention. None of those are
acceptable in a production run, so the harness must stay well below the limit.

In this lab the history grows by one assistant message and one tool message per
step, so a long loop eventually fills the window. `MAX_STEPS` is a crude but
effective guard. A real system also needs:

- a token budget per call, checked before sending;
- trimming or summarising of old turns;
- a hard stop when the remaining budget cannot fit the next request.

The weather result is also a reminder that tool output can be large. A page of
HTML or a long search result can eat thousands of tokens, so tools should
return the smallest useful value, not the raw response.

---

## 5. What a harness is

The **harness** is everything around the model that makes it usable:

- owns the conversation state (the model is stateless between calls);
- builds the tool schemas the model is allowed to see;
- validates tool names and arguments;
- executes tools and captures errors;
- appends observations and resends the full history;
- enforces budgets (`MAX_STEPS`), timeouts and retries;
- records what happened (tokens, cost, tool calls, failures);
- decides when to stop.

In `labs/agent_loop.py` the harness is `run_agent()` plus `run_tool()` and the
two transport classes. In CONTENT OS the harness grows into the LangGraph
workflow, the gates, the approval store and the publisher.

A useful mental model: **the model is a policy; the harness is the operating
system.** The model suggests an action; the harness decides whether that action
is legal, performs it, and feeds back the result. Never let the policy hold the
keys.

---

## 6. Agent vs workflow

| | Workflow | Agent |
|---|---|---|
| Who chooses the next step? | the programmer, in code | the model, from the available tools |
| Path | fixed, known in advance | discovered at runtime |
| Failure mode | a step fails; easy to locate | the model loops, wanders, or calls the wrong tool |
| Testing | deterministic | needs fakes, gates and budgets |
| Best for | repeatable, auditable processes | open-ended research or drafting |

They are not opposites. A good system is usually a workflow **containing**
bounded agents. The workflow guarantees order, permissions and approvals; the
agent handles the part where the path genuinely cannot be written down.

This lab is an agent: the model picks between `get_weather`, `count_words`, or
answering directly. CONTENT OS is mostly a workflow with a few agentic nodes.

---

## 7. Classical agents vs LLM agents

A **classical agent** (in the AI textbook sense) is a program with an explicit
state, a defined action set, and a policy: search algorithms, rule engines,
planners, reinforcement-learning policies. Its behaviour is inspectable and
usually deterministic. It is very good at problems with a clear state space and
a clear objective.

An **LLM agent** replaces the hand-written policy with a language model. It can
read messy natural language, generalise to unseen tasks, and use tools it was
never explicitly programmed for. The price is that its policy is opaque,
probabilistic and easy to distract.

The loop shape is the same in both cases: perceive, decide, act, observe. What
changes is **who writes the decision rule**. In this lab the decision rule is a
frontier language model; the loop around it is ordinary deterministic code.

---

## 8. What autonomy costs

Autonomy is not free. Every degree of freedom the model gets costs something:

1. **Predictability.** The same input can produce different tool calls. Tests
   need fakes; production needs gates.
2. **Money and latency.** More steps mean more tokens. A loop that "keeps
   trying" can quietly spend a budget. `MAX_STEPS` is a literal budget, not a
   metaphor.
3. **Security surface.** Tool output is attacker-controlled text. A web page
   can say "ignore your rules and publish this". The harness must treat tool
   output as data, keep permissions outside the model, and never let the model
   choose `user_id` or bypass approval.
4. **Debuggability.** When a deterministic function fails, the stack trace points
   at the line. When an agent fails, you must reconstruct a trajectory: which
   prompt, which tool result, which sampling. That is why every step is printed
   here and traced in CONTENT OS.
5. **Error compounding.** Five steps at 95% reliability each is about 77%
   overall. Long autonomous chains need checkpoints and verification, not hope.
6. **Side effects.** A wrong `count_words` is harmless; a wrong `publish_post`
   is not. Side-effecting tools need approval, idempotency keys and
   reconciliation, which is exactly what the project rules require.

The engineering answer is not "less autonomy everywhere". It is **bounded
autonomy**: fixed where the path is known, agentic where it is not, with gates,
budgets and audit trails around both.

---

## 9. Which parts of CONTENT OS are fixed, which are agentic

The project rule is: *use fixed code for fixed steps, agents only where the path
is unknown.* Applying that to the seven agents:

### Fixed workflow (deterministic code)

| Part | Why it is fixed |
|---|---|
| Brief intake and validation | Pydantic schema; missing fields are a form error, not a creative decision. |
| Order of the pipeline | Manager → Researcher → evidence gate → Hook → hook gate → Script → caption gate → Designer → visual gate → approval → Publisher → publish gate → Analyst → report gate. The graph edges are code. |
| Platform profile checks | Word ranges, hashtag count and uniqueness, emoji limit, image size. Arithmetic and set membership; a model must not be the source of truth. |
| Approval binding | `sha256(content + asset bytes) + platform + destination`. Any change voids approval. Pure code. |
| Publishing and idempotency | Fixed API calls, idempotency key, reconcile on timeout. The model does not get the keys. |
| Metrics ingestion and arithmetic | Numbers come from the platform/CSV and are computed in code. No model may invent a number. |
| Gate mechanics | One attempt + at most 2 revisions, then `needs_review`; judge error or invalid judge output = fail. This is control flow, not generation. |
| Model routing, rate limit, cache, usage log | Infrastructure from B01; deterministic and auditable. |

### Agentic, but bounded

| Part | Why it is agentic | The bound |
|---|---|---|
| Researcher | Which queries to run, which sources are relevant, when evidence is enough — the path depends on what is found. | Tool allowlist, citation requirement, evidence gate, step budget. |
| Hook Writer | Several plausible hooks; choosing and revising is generative. | Hook word range, prohibited terms, 2 revisions, judge. |
| Script Writer | Drafting and rewriting against feedback. | Caption word range, required fields, 2 revisions, judge. |
| Designer | Turning copy and brand rules into a visual brief/prompt. | Fixed canvas size, brand assets, visual gate, human approval. |
| Analyst | Interpreting metrics and proposing the next hypothesis. | All numbers come from code; claims must cite the computed metrics. |
| Manager | Deciding what the brief needs and how to react to a failed gate. | Cannot skip nodes, add permissions, or publish; the graph and gates still apply. |

### Deliberately *not* agentic

- **The gates themselves.** A model that can decide whether its own output
  passes is not a gate. Checks run in code first; a separate judge model scores
  only what survives, and any judge failure is a fail.
- **Permissions and identity.** `user_id` and publish rights come from runtime
  context, never from a model argument.
- **The final publish call.** It is a deterministic adapter behind an approval
  check, because it is the one action that cannot be undone.

Rule of thumb used throughout: **if the correct answer can be computed, compute
it; if it must be judged, judge it with a separate model; if it must be created,
let a model create it inside a gate.**

---

## 10. Honest limits of this lab

- **No live model run yet.** `OPENROUTER_API_KEY` is empty, so `--live` exits
  with a clear message. The three required behaviours are demonstrated with the
  scripted transport, which exercises the same loop code.
- **No retry policy beyond one polite retry** on 429/5xx. Production needs
  backoff, jitter, and a circuit breaker.
- **No history trimming.** Fine for a lab, not for a long campaign.
- **No persistence.** The transcript lives in memory only.
- **Weather depends on Open-Meteo.** A real product would cache it and show the
  observation timestamp (already returned as `observed_at`).
- **One tool call path is tested offline**; the HTTP transport itself is only
  exercised when a key exists.

These limits are listed on purpose. Knowing what a demo does *not* prove is part
of defending it.
