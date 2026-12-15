# Agent tool runner: research for Fridge-to-Recipe

- **Fetched / tested:** 2026-12-03. Every page below was fetched on that date. The SDK source was read from the `anthropic` 2.17.0 wheel on PyPI, the latest release on that date.
- **Question:** how does the Anthropic Python SDK's tool runner work, and what does one agent-search run cost? This answers ticket #3 on the agent-search map (#1). It feeds the tools ticket (#5).
- **Setting:** agent search gives Claude two tools over our *local* download of ~793 TheMealDB meals: `rank_meals(filters)`, which returns a scored shortlist of about 10 meals with have / missing / assumed-staple counts, and `get_meal(id)`. Claude picks filters, judges the shortlist, relaxes filters and retries, then returns one pick and 2 runner-ups. Python is the likely stack, not final.
- **Sources:** primary only: Anthropic's docs and the official Python SDK repo (its `tools.md` and source code). No blogs or wrappers.
- **Claude API: token counts only.** We made **no billed calls**. Token counts in section 6 come from `/v1/messages/count_tokens`, which "is free to use" [Docs: Token counting].
- **Legend:**
  - **[Docs: X]** = stated on the official page or SDK file X (table below).
  - **[Tested]** = we ran it on 2026-12-03: a free token count, or our own arithmetic on those counts.
  - **[Design]** = our own decision or estimate for this app. It is not an API fact.
  - **Unverified** = we could not confirm it from a primary source. It is listed under Open questions.

Sources used:

| Short name | URL |
| --- | --- |
| Tool runner | https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-runner |
| Handle tool calls | https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls |
| Define tools | https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools |
| Strict tool use | https://platform.claude.com/docs/en/agents-and-tools/tool-use/strict-tool-use |
| Structured outputs | https://platform.claude.com/docs/en/build-with-claude/structured-outputs |
| Message threads | https://platform.claude.com/docs/en/build-with-claude/message-threads |
| Pricing | https://platform.claude.com/docs/en/about-claude/pricing |
| Models | https://platform.claude.com/docs/en/about-claude/models/overview |
| Sonnet 5.5 | https://platform.claude.com/docs/en/models/sonnet-5-5/overview |
| What's new in Sonnet 5.5 | https://platform.claude.com/docs/en/models/sonnet-5-5/whats-new-sonnet-5-5 |
| Haiku 5.5 | https://platform.claude.com/docs/en/models/haiku-5-5/overview |
| Prompt caching | https://platform.claude.com/docs/en/build-with-claude/prompt-caching |
| Token counting | https://platform.claude.com/docs/en/build-with-claude/token-counting |
| SDK tools.md | https://github.com/anthropics/anthropic-sdk-python/blob/main/tools.md |
| SDK runner source (v2.17.0) | https://github.com/anthropics/anthropic-sdk-python/blob/v2.17.0/src/anthropic/lib/tools/_beta_runner.py |
| SDK tool source (v2.17.0) | https://github.com/anthropics/anthropic-sdk-python/blob/v2.17.0/src/anthropic/lib/tools/_beta_functions.py |
| SDK source (v2.17.0), other files | https://github.com/anthropics/anthropic-sdk-python/tree/v2.17.0/src/anthropic (`resources/beta/messages/messages.py`, `types/beta/parsed_beta_message.py`) |

---

## Summary of recommendations [Design]

1. **Use the tool runner**, `client.beta.messages.tool_runner(...)`. It is beta, but it runs the loop, the tools and the error wrapping for us (section 1).
2. **Define both tools as `@beta_tool` functions with `strict=True`.** Type hints and the docstring become the schema. Strict mode makes Claude's inputs match it exactly (section 2).
3. **Cap the loop with `max_iterations=8`.** It counts replies from Claude, not tool calls. Hitting the cap ends the loop quietly, with no error, so the app must check the last message (section 3).
4. **Errors:** an exception in a tool goes back to Claude as a tool result with `is_error: true`. Raise `ToolError` for expected problems like an unknown meal id. An empty shortlist is **not** an error: return it normally with a hint to relax filters (section 4).
5. **Final answer as JSON:** pass a Pydantic model as `output_format` to the runner. Tools still work, and the last message's `parsed_output` holds the pick (section 5).
6. **Demo model: `claude-sonnet-5-5` at `effort: "medium"`**, kept as a config value. Try Haiku 5.5 after the demo on the joint test cases (section 7).
7. **Cost per run:** about **$0.03–0.05 on Sonnet 5.5** with prompt caching (about $0.05–0.11 without), and about **$0.002–0.003 on Haiku 5.5**, for 3–6 tool calls (section 6).

---

## 1. What the tool runner is

- It is an SDK helper, not an API feature. It "handles the agentic loop, error wrapping, and type safety". It runs tools when Claude calls them, sends the results back and keeps the conversation [Docs: Tool runner].
- It is **beta** in the Python SDK and on every model, Sonnet 5.5 and Haiku 5.5 included [Docs: Tool runner, "Availability" and supported models].
- You call `client.beta.messages.tool_runner(...)` with the usual Messages API parameters plus `tools`. It returns an iterator. Each step yields one message from Claude [Docs: SDK tools.md, "Tool runner"].
- `runner.until_done()` skips the steps and returns the final message [Docs: Tool runner, "Iterating over the tool runner"].
- **Message threads by default.** The runner keeps its conversation in a server-side message thread, so each turn sends only the new messages. Pass `thread=False` to send the whole history every time [Docs: SDK tools.md, "Tool runner"].
  - Threads are a beta feature. They are "not ZDR eligible". The API holds a thread in memory, "never writes it to durable storage, and deletes it no more than 1 hour after its last use" [Docs: Message threads].
  - With a thread, prompt caching needs a top-level `cache_control`, or "nothing is cached" [Docs: Message threads].
- Hooks for when we need control, without writing our own loop [Docs: Tool runner, "Advanced usage"]:
  - `runner.generate_tool_call_response()` runs the tools and returns the results, so we can check them before they are sent.
  - `runner.append_messages(...)` takes over the history for that turn (for example, to add `cache_control` to a tool result).
  - `runner.set_messages_params(...)` changes request parameters such as `max_tokens` between turns.
- The manual loop is the alternative. The docs suggest it when you need "human-in-the-loop approval, custom logging, or conditional execution" [Docs: Tool runner]. Agent search needs none of these, since both tools only read local data. [Design]

## 2. Defining tools

### 2a. Decorated functions or a JSON schema

Both work. They produce the same tool definition.

- **Decorated function:** `@beta_tool` "inspects the function arguments and docstring to derive the JSON schema for you" [Docs: Tool runner]. The docstring's first line becomes the description, and the `Args:` lines become parameter descriptions [Docs: SDK tools.md].
- The generated schema already sets `"additionalProperties": false` and lists the parameters without defaults as `required` [Docs: SDK tools.md, example output].
- **Raw JSON schema or a Pydantic model:** `@beta_tool` also takes `input_schema=`, either a dict or a Pydantic model class. It then skips building the schema from the signature [Docs: SDK tool source, `beta_tool` and `BaseFunctionTool.__init__`].
- **Input is validated before our code runs.** The decorated function is called through a Pydantic validator. Bad input raises `ValueError("Invalid arguments for function ...")`, which goes back to Claude as an error (section 4) [Docs: SDK tool source, `BetaFunctionTool.call`].
- Async code uses `@beta_async_tool` and `async def` [Docs: Tool runner].
- A raw tool dict passed to the runner is sent to the API but **not run** by the runner. A call to it gets a "not found" error [Docs: SDK runner source, `_generate_tool_call_response`]. So our own tools must be decorated functions. [Design]

### 2b. Strict tool use

- `strict: true` on a tool "guarantees Claude's tool inputs match your JSON Schema" by constraining sampling. Without it, Claude "might return incompatible types (`"2"` instead of `2`) or omit required fields" [Docs: Strict tool use].
- In Python: `@beta_tool(strict=True)`. The decorator copies `strict` into the definition [Docs: SDK tool source, `to_dict`].
- Limits per request, across all strict schemas [Docs: Structured outputs, "Explicit limits"]:
  - at most 20 strict tools
  - at most 24 optional parameters
  - at most 16 parameters with union types (`anyOf`, or `Optional[...]` which becomes one).
  - Our two tools are far below this. Avoid `Optional[...]` parameters anyway: use an empty list for "no filter" instead. [Design]
- Enum values can come back with different capitals, with no error. "Compare enum values case-insensitively" [Docs: Structured outputs]. This matters for a `meal_type` enum. [Design]
- **Forced tool use is not available on Sonnet 5.5.** `tool_choice` `any` or `tool` returns a 400. Keep `auto` (the default), use `strict: true`, and say in the prompt when to call the tool [Docs: What's new in Sonnet 5.5]. Haiku 5.5 still accepts forced tool use [Docs: Pricing, tool use system prompt table].

### 2c. Sketch [Design]

```python
from typing import Literal
from anthropic import Anthropic, beta_tool
from anthropic.lib.tools import ToolError

@beta_tool(strict=True)
def rank_meals(meal_type: Literal["breakfast", "main meal", "dessert", "snack", "side"],
               max_missing: int, categories: list[str], areas: list[str],
               must_include: list[str]) -> str:
    """Score every cached meal against the fridge list and pantry staples and return the best shortlist (up to 10).

    Args:
        meal_type: The user's meal type. A hard filter.
        max_missing: Drop meals with more missing ingredients than this.
        categories: TheMealDB categories to keep. Empty means all.
        areas: TheMealDB areas to keep. Empty means all.
        must_include: Fridge-list names every meal must use. Empty means none.
    """
    ...  # deterministic scoring code; returns JSON text

@beta_tool(strict=True)
def get_meal(id: str) -> str:
    """Get one cached meal by id: ingredients with measures, and the method.

    Args:
        id: TheMealDB idMeal from a shortlist.
    """
    meal = cache.get(id)
    if meal is None:
        raise ToolError(f"No meal with id {id}. Use an id from the last shortlist.")
    ...
```

The fridge list and staples are not tool parameters. The tools read them from the run's own state (a closure or a class), so Claude cannot change them. [Design]

## 3. How the loop ends, and capping it

### 3a. When it stops

After each reply, the runner looks at `stop_reason` [Docs: SDK tools.md; SDK runner source, `_STOP_REASON_STEPS`]:

| `stop_reason` | What the runner does |
| --- | --- |
| `tool_use` | Runs the tools, sends the results, asks for the next reply. If the reply has no tool calls after all, it stops. |
| `pause_turn`, `compaction` | Sends the turn back unchanged so the server can finish it. |
| `end_turn`, `stop_sequence`, `max_tokens`, `model_context_window_exceeded`, `refusal` | Stops. This reply is the final message. Its tool calls (if any) are **not** run. |

- So the normal end is: Claude replies without calling a tool [Docs: Tool runner, "Iterating over the tool runner"].
- `break` in our loop does not end the runner: `until_done()` would resume it. `runner.close()` ends it for good [Docs: SDK tools.md].

### 3b. Capping turns

- Pass `max_iterations`. The loop runs "until Claude returns a message without a tool use, or until it reaches `max_iterations` ... if you set it" [Docs: Tool runner].
- It counts **replies** ("How many replies the loop asks for at most"). There is **no limit by default** [Docs: SDK runner source, `BetaToolRunner.__init__`].
- A reply can hold several tool calls at once (parallel calls), so replies are not the same as tool calls. A run of 6 tool calls one after another needs 7 replies. [Design] Hence `max_iterations=8`.
- **Hitting the cap raises nothing.** The loop just ends, and `until_done()` returns the last reply. That reply may be a `tool_use` turn with no final answer [Docs: SDK runner source, `_should_stop` and `_steps`].
- The handle-tool-calls page warns that after an error "Claude might then call the tool again ... so limit how many retries your loop allows" [Docs: Handle tool calls]. The cap covers this too.
- Other caps that also apply: `max_tokens` per reply (a reply cut short stops the runner with `stop_reason: "max_tokens"`), and the prompt's own rule "retry at most twice". [Design]

**What the app does when the run ends without a valid answer** [Design]: if the last message has no `parsed_output` (cap reached, `max_tokens`, or `refusal`), fall back to the top 3 of the last shortlist by score, and log it. The user still gets a pick, and the hand-off contract is unchanged.

## 4. How tool errors reach Claude

- **Any exception in a tool is caught.** The runner sends a `tool_result` with `is_error: true`. Claude can then retry or change course [Docs: Tool runner, "Debugging tool execution"].
- The result content is the exception's `repr()` (type and message), not the stack trace. The SDK logs the full exception through Python's `logging` [Docs: Tool runner; SDK tools.md, "ToolError"].
- **`ToolError`** is for errors we mean to send. Its content can be text or content blocks, it is sent as is, and it is not logged [Docs: SDK tools.md, "ToolError"; SDK tool source].
- Input that fails validation becomes a `ValueError` and goes back the same way [Docs: SDK tool source, `BetaFunctionTool.call`].
- A call to a tool the runner doesn't have gets `"Error: Tool '<name>' not found"` with `is_error: true` [Docs: SDK runner source].
- To stop on an error instead, call `runner.generate_tool_call_response()` in the loop and check each block's `is_error` [Docs: Tool runner, "Intercepting tool errors"].
- Write error text that says what to do next, not just "failed" [Docs: Handle tool calls].

**For agent search** [Design]:

- `get_meal` with an unknown id: `raise ToolError("No meal with id X. Use an id from the last shortlist.")`.
- `rank_meals` with no matches: **return** a normal result, such as `{"shortlist": [], "hint": "No meals with at most 2 missing. Try max_missing 4 or drop the area filter."}`. Nothing failed, and this is the signal for Claude to relax the filters.
- A bug in our scoring code would show up to Claude as an error and in our logs. The cap stops a retry loop.

## 5. A structured final answer together with tools

- **Yes, they combine.** "JSON outputs and strict tool use solve different problems and work together." Claude "can call tools with guaranteed-valid parameters AND return structured JSON responses" [Docs: Structured outputs, "Using both features together"].
- The format applies only to Claude's own text: "Grammars apply only to Claude's direct output, not to tool use calls, tool results, or thinking" [Docs: Structured outputs]. So tool calls are free, and the final text reply is the JSON.
- **The runner accepts both forms:** `output_format=<Pydantic model>` and `output_config={"format": ...}` [Docs: SDK source, `tool_runner` signature in `resources/beta/messages/messages.py`].
- With `output_format`, each reply is a `ParsedBetaMessage`. Its `parsed_output` is the first text block's parsed value, or `None` [Docs: SDK source, `types/beta/parsed_beta_message.py`].
- Structured outputs don't work with citations or prefill [Docs: Structured outputs]. We use neither.

Sketch [Design]:

```python
from pydantic import BaseModel

class Choice(BaseModel):
    id: str
    why: str            # one short sentence for the user

class AgentAnswer(BaseModel):
    pick: Choice
    runner_ups: list[Choice]   # 2 items; we check the count in code

runner = client.beta.messages.tool_runner(
    model="claude-sonnet-5-5",
    max_tokens=4000,
    max_iterations=8,
    output_config={"effort": "medium"},
    output_format=AgentAnswer,
    system=SYSTEM_PROMPT,
    tools=[rank_meals, get_meal],
    messages=[{"role": "user", "content": request_json}],
)
final = runner.until_done()
answer = final.parsed_output   # None -> fallback in section 3b
```

- The app still checks that every id came from a tool result, and builds the have / missing / assumed-staple breakdown with code, not from Claude's text. That keeps the map's rule that the maths is deterministic. [Design]
- Unverified: whether `output_format` and `output_config={"effort": ...}` merge cleanly in one call. The SDK source checks for a conflict between `output_format` and `output_config.format` only. Confirm in the first real run (Open question 2).

## 6. Cost of one run

### 6a. Mock run [Tested]

We built a realistic request and counted it with `count_tokens` on both models:

- **System prompt:** about 200 words of agent instructions (the steps and standing rules from the map).
- **Tools:** `rank_meals` and `get_meal` as strict JSON schemas, like section 2c.
- **User message:** a `fridge-list/1` with 12 ingredients, 10 pantry staples, meal type, people and hint.
- **Shortlist result:** 10 real TheMealDB chicken meals (from `search.php?s=chicken`), each with id, name, category, area, the three counts **and** the ingredient names in each group.
- **`get_meal` result:** one real meal with its ingredients, measures and full method.

Measured token counts (the same on Sonnet 5.5 and Haiku 5.5, which share a tokenizer):

| Part | Tokens |
| --- | --- |
| User message | 505 |
| System prompt | 368 |
| Two tool definitions, including the API's tool-use system prompt | 792 |
| **First request in total** | **1,665** |
| One 10-meal shortlist result | 1,860 |
| One `get_meal` result | 606 |
| Final answer JSON (pick + 2 runner-ups, one line each) | 92 |

The API adds a tool-use system prompt of 286 tokens on both models when `tool_choice` is `auto` [Docs: Pricing]. It is inside the 792.

Each request resends the history, so it grows. Input size of each request in a run of rank, rank, get, get, rank, get [Tested]:

| Request | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Input tokens | 1,665 | 3,682 | 5,699 | 6,363 | 7,027 | 9,044 | 9,708 |

- **3 tool calls** (rank, rank, get) = 4 requests = **17,409 input tokens**.
- **6 tool calls** = 7 requests = **43,188 input tokens**.

### 6b. Output tokens [Design]

Output can't be counted for free. Our estimate: **300 tokens per tool turn** (thinking, a short note, the tool call) and **800 for the final turn** (thinking plus the JSON). That gives 1,700 output tokens for 3 calls and 2,600 for 6. The photo scan used about 500 output tokens with thinking on Sonnet 5.5 (`fridge-photo-input.md` §8e), so this is the right size, but it is the least certain number here.

### 6c. Prices [Docs: Pricing]

| Model | Input | 5-min cache write | Cache read | Output |
| --- | --- | --- | --- | --- |
| Sonnet 5.5 | $2 / MTok | $2.50 / MTok | $0.10 / MTok | $10 / MTok |
| Haiku 5.5 (prompts up to 100,000 tokens) | $0.10 / MTok | $0.125 / MTok | $0.01 / MTok | $0.50 / MTok |

Our requests stay far under Haiku's 100,000-token step. The minimum cacheable prompt on both models is 512 tokens [Docs: Prompt caching], and our first request is already 1,665.

### 6d. Cost per run [Tested arithmetic on the counts above; output is the 6b estimate]

| Run | Sonnet 5.5, no caching | Sonnet 5.5, with caching | Haiku 5.5, no caching | Haiku 5.5, with caching |
| --- | --- | --- | --- | --- |
| 3 tool calls | $0.052 | $0.034 | $0.0026 | $0.0018 |
| 6 tool calls | $0.112 | $0.054 | $0.0056 | $0.0028 |

- "With caching" assumes each request reads the previous request's prefix from the cache and writes the new part (top-level `cache_control`, which a thread needs anyway, section 1).
- Output is about half the cached Sonnet cost ($0.017 and $0.026). If thinking runs twice our estimate, the cached Sonnet run costs about $0.05–0.08.
- Making the shortlist smaller is the biggest input lever: it is 1,860 tokens per call, mostly the ingredient names. Counts only, without names, would be much smaller, but Claude would judge with less to go on. Tools ticket to decide. [Design]
- For scale: a full scan plus agent search on Sonnet 5.5 is about $0.04 + $0.05 ≈ $0.09 per user (`fridge-photo-input.md` §4 for the scan).

## 7. Sonnet 5.5 or Haiku 5.5

| | Sonnet 5.5 | Haiku 5.5 |
| --- | --- | --- |
| Positioning | "The best combination of speed and intelligence ... agentic tool use" [Docs: Sonnet 5.5] | "High-volume, latency-sensitive work such as classification, routing, extraction, and subagent tasks" [Docs: Haiku 5.5] |
| Latency | Fast | Fastest [Docs: Models] |
| Default effort | `high` [Docs: Sonnet 5.5] | `medium` [Docs: Haiku 5.5] |
| Forced tool use | Not supported (400) [Docs: What's new in Sonnet 5.5] | Supported [Docs: Pricing] |
| Cost per run (section 6, cached) | $0.03–0.05 | $0.002–0.003 |

- For effort on Sonnet 5.5, the docs say: "For agentic coding and multistep tool use, start at `medium` for well-specified tasks and move to `high` for harder or longer ones" [Docs: What's new in Sonnet 5.5].
- **Recommendation for the demo [Design]: Sonnet 5.5 at `effort: "medium"`.**
  - The hard part of this agent is judgment: weighing a shortlist against the number of people and a scenario hint, and knowing when to relax filters. That is what Sonnet is pitched at. Haiku is pitched at routing and extraction.
  - The cost is a few cents per run, which is fine for a demo.
  - It matches the photo step's model, so there is one model to set up.
- Keep the model in config. After the demo, run the joint test cases (map: "Not yet specified") on both models. If Haiku picks as well, it is about 20 times cheaper per run.

## Open questions

1. **Real output and thinking tokens.** Section 6b is an estimate. The first real runs should log `usage` for each reply to replace it. This is the least certain part of the cost.
2. **`output_format` together with `effort`.** Confirm in the first real run that `output_format=AgentAnswer` and `output_config={"effort": "medium"}` work together in one runner call (section 5). Unverified.
3. **How rich the shortlist is.** Names in each group cost about 1,860 tokens per shortlist. Counts only would be cheaper, but Claude would judge with less. The tools ticket (#5) should decide, perhaps by testing both on the joint test cases.
4. **Message threads or `thread=False`.** The runner uses beta message threads by default. They aren't ZDR eligible but are deleted within an hour. The fridge list isn't sensitive, so the default looks fine. Team to confirm, and note it in the setup guide next to the photo privacy note.
5. **The tool runner is beta.** Its API could change. Pin the `anthropic` version in the project (we read 2.17.0).
6. **Refusals.** Sonnet 5.5 can stop with `stop_reason: "refusal"`, which ends the runner (section 3a). Recipe search is unlikely to trigger it, but the fallback in section 3b covers it. Whether to also set the API's server-side `fallbacks` parameter is a build-time choice.
7. **Sonnet vs Haiku quality.** Not tested. Needs the joint test cases from the map.
